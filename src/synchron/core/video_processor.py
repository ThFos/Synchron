"""Media probing and the export pipeline (audio replacement / mux)."""
from __future__ import annotations

import logging
import shutil
import subprocess
import tempfile
import threading
from collections.abc import Callable
from pathlib import Path

from synchron import APP_NAME
from synchron.core import codecs, sync_engine
from synchron.core.audio_processor import rubberband_available, stretch_rubberband
from synchron.core.ffmpeg_utils import (
    ExportCancelled, FFTools, _no_window_kwargs, error_from_stderr, ffprobe_json,
    pick_hwaccel, progress_bytes, progress_seconds,
)
from synchron.models import ExportSettings, MediaInfo, SyncProfile

log = logging.getLogger(__name__)

ProgressCb = Callable[[float], None]  # 0.0..1.0


def _frac(value: str) -> float:
    if "/" in value:
        num, den = value.split("/", 1)
        den_f = float(den)
        return float(num) / den_f if den_f else 0.0
    return float(value or 0)


def _video_fps(stream: dict) -> float:
    """The rate the frames are timed for. The average is lower when frames are missing (23.884 for a 23.976 film),
    which would make the dub drift; but the nominal rate can also be a field rate or the file's clock, so it
    counts only when it is close to the average."""
    average, nominal = _frac(stream.get("avg_frame_rate") or "0"), _frac(stream.get("r_frame_rate") or "0")
    return nominal if not average or abs(nominal / average - 1) < 0.02 else average


def probe(tools: FFTools, path: str) -> MediaInfo:
    """Return :class:`MediaInfo` for a media file via ffprobe (FFmpegError if it can't be read)."""
    data = ffprobe_json(tools.ffprobe, path, "stream=codec_type,codec_name,width,height,avg_frame_rate,r_frame_rate,"
                                             "color_transfer,sample_rate,channels:format=duration")
    info = MediaInfo(path=path)
    info.duration = float(data.get("format", {}).get("duration", 0.0) or 0.0)
    for st in data.get("streams", []):
        if st.get("codec_type") == "video" and not info.has_video:
            info.has_video = True
            info.video_codec = st.get("codec_name", "")
            info.hdr = st.get("color_transfer") in ("smpte2084", "arib-std-b67")        # HDR10 / Dolby Vision, HLG
            info.width = int(st.get("width", 0) or 0)
            info.height = int(st.get("height", 0) or 0)
            info.fps = _video_fps(st) or info.fps
        elif st.get("codec_type") == "audio" and not info.has_audio:
            info.has_audio = True
            info.sample_rate = int(st.get("sample_rate", 0) or 0)
            info.channels = int(st.get("channels", 0) or 0)
    log.info("Probed %s: %.2fs %dx%d @%.3ffps audio=%s",
             Path(path).name, info.duration, info.width, info.height, info.fps, info.has_audio)
    return info


class Exporter:
    """Builds and runs the FFmpeg export command for a :class:`SyncProfile`."""

    def __init__(self, tools: FFTools, stretch_backend: str = "auto") -> None:
        self._tools = tools
        self._backend = stretch_backend
        self._proc: subprocess.Popen | None = None   # the ffmpeg run in progress (for cancel())
        self._cancelled = False
        self._job: dict = {}                         # per-export state used by ``codecs``
        self.last_notes: dict = {}                   # what the last export had to do differently

    # -- command construction ------------------------------------------------
    def _video_args(self, ex: ExportSettings) -> list[str]:
        if not ex.transcode_video:
            return ["-c:v", "copy"]
        enc = pick_hwaccel(self._tools.ffmpeg, ex.hwaccel)
        if enc:
            log.info("Transcoding video with %s", enc)
            return ["-c:v", enc, "-cq", ex.video_quality, "-b:v", "0"]
        log.info("Transcoding video with libx264 (software)")
        return ["-c:v", "libx264", "-crf", ex.video_quality, "-preset", "medium"]

    def build_command(self, profile: SyncProfile, output: str,
                      prepared_audio: str | None) -> list[str]:
        """The full export command: audio codec choice, copy / encode, kept tracks (see ``codecs``)."""
        return codecs.build_command(self, profile, output, prepared_audio)

    def _build_base_command(self, profile: SyncProfile, output: str,
                            prepared_audio: str | None, audio=None, originals=None,
                            subtitle_args: list[str] | None = None) -> list[str]:
        """The ffmpeg command. Without ``audio`` it encodes the dub with ``export.audio_codec``.

        ``audio`` (``codecs.AudioOut``): copy the dub (shifted by ``shift_ms``) or encode it with
        ``encoder`` + ``args``. ``originals`` (``codecs.TrackOut`` list): the original audio tracks to
        keep. ``subtitle_args``: mapping / codec options for the video's subtitles.
        """
        ex = profile.export
        plan = sync_engine.build_plan(profile.sync)
        audio_input = prepared_audio or profile.audio_path
        track = 0 if prepared_audio else profile.audio_track
        dub = f"1:a:{track}"
        apply_tempo = prepared_audio is None  # pre-stretched audio already has tempo baked in
        copy_dub = audio is not None and audio.copy
        audio_only = codecs.is_audio_only(ex.container)
        if audio_only:
            originals, subtitle_args = [], []
        video = [] if audio_only else ["-map", "0:v:0"]

        # +genpts: MPEG-PS / some AVI files have packets without timestamps
        cmd = [self._tools.ffmpeg, "-y", "-hide_banner", "-v", "error",
               "-fflags", "+genpts", "-i", profile.video_path]
        if copy_dub:
            cmd += _shift_args(audio.shift_ms)
        cmd += ["-i", audio_input]

        if copy_dub:
            cmd += [*video, "-map", dub]
        else:
            rate = 0
            if apply_tempo and plan.needs_stretch and not plan.preserve_pitch:
                rate = (codecs.probe_audio(audio_input, self._tools.ffprobe, track) or {}).get("rate") or 0
                if not rate:
                    log.warning("Sample rate of the dub unknown: the speed change keeps the pitch")
            afilter = sync_engine.audio_filter(plan, apply_tempo=apply_tempo, input_label=dub, sample_rate=rate)
            if audio is not None and audio.reset_pts:
                # the dub's time starts at its first sample, like the waveform and the preview
                # (WMA, MP3 in AVI, audio delayed inside a video would otherwise add 25-500 ms)
                afilter = afilter.replace(f"[{dub}]", f"[{dub}]{sync_engine.FIRST_SAMPLE},", 1)
            cmd += ["-filter_complex", afilter]
            # Stream mapping: dubbed track first (default), optional original second.
            cmd += [*video, "-map", "[a]"]
        if originals is not None:
            for t in originals:
                cmd += ["-map", f"0:a:{t.index}?"]
        elif ex.keep_original_audio:
            cmd += ["-map", "0:a:0?"]

        if audio_only:      # ffmpeg would also copy the film's title, tags and chapters
            cmd += ["-map_metadata", "-1", "-map_chapters", "-1"]
        else:
            cmd += self._video_args(ex)
        if audio is None:
            cmd += ["-c:a:0", ex.audio_codec, "-b:a:0", ex.audio_bitrate or "192k"]
        elif copy_dub:
            cmd += ["-c:a:0", "copy"]
        else:
            cmd += ["-c:a:0", audio.encoder, *audio.args]
        cmd += ["-metadata:s:a:0", "title=Dubbed", "-metadata:s:a:0", f"language={ex.dub_language or 'und'}",
                "-disposition:a:0", "default"]
        if originals is not None:
            for n, t in enumerate(originals, start=1):
                cmd += [f"-c:a:{n}", *t.codec_args, f"-metadata:s:a:{n}", f"title={t.title}",
                        f"-disposition:a:{n}", "0"]
        elif ex.keep_original_audio:
            cmd += ["-c:a:1", "copy", "-metadata:s:a:1", "title=Original",
                    "-disposition:a:1", "0"]
        cmd += subtitle_args or []
        if not codecs.is_mp4(ex.container):
            # no ffmpeg tags in the MKV; the dub says Synchron, its DURATION counts as a statistic (as in mkvmerge)
            cmd += ["-fflags", "+bitexact", "-metadata:s", "encoder=", "-metadata:s:a:0", f"encoder={APP_NAME}",
                    "-metadata:s:a:0", "_STATISTICS_TAGS=DURATION"]
            if ex.transcode_video and not audio_only:
                cmd += ["-metadata:s:v:0", f"encoder={APP_NAME}"]

        if ex.container == "mp4":
            cmd += ["-movflags", "+faststart"]
        elif ex.container == "wav":
            cmd += ["-rf64", "auto"]                # a plain WAV stops at 4 GB
        cmd += ["-progress", "pipe:1", "-nostats", output]
        return cmd

    def export(self, profile: SyncProfile, output: str,
               progress_cb: ProgressCb | None = None,
               total_duration: float = 0.0) -> str:
        """Export with cuts, encoder fallbacks and CPU fallback for video (see ``codecs``)."""
        self._cancelled = False
        return codecs.export(self, profile, output, progress_cb, total_duration)

    def cancel(self) -> None:
        """Stop the export in progress (from another thread); export() then raises ExportCancelled."""
        self._cancelled = True
        proc = self._proc
        if proc is not None and proc.poll() is None:
            proc.kill()

    def _check_cancelled(self) -> None:
        if self._cancelled:
            raise ExportCancelled("Export cancelled")

    def _export_base(self, profile: SyncProfile, output: str,
                     progress_cb: ProgressCb | None = None,
                     total_duration: float = 0.0) -> str:
        prepared: str | None = None
        tmpdir: str | None = None
        plan = sync_engine.build_plan(profile.sync)

        # Rubberband (when installed) renders the speed change beforehand. Without it, atempo does it
        # inside the export itself: no extra WAV (that would be 16-bit, large and could not be stopped).
        if plan.needs_stretch and profile.sync.preserve_pitch and self._use_rubberband():
            tmpdir = tempfile.mkdtemp(prefix="synchron_")
            prepared = str(Path(tmpdir) / "stretched.wav")
            try:
                stretch_rubberband(profile.audio_path, prepared, plan.tempo)
            except Exception as exc:
                log.warning("Rubberband stretch failed (%s); using inline atempo.", exc)
                prepared = None
        try:
            self._check_cancelled()
            cmd = self.build_command(profile, output, prepared)
            self._run_with_progress(cmd, progress_cb, total_duration)
        finally:
            if tmpdir:
                shutil.rmtree(tmpdir, ignore_errors=True)
        log.info("Export complete: %s", output)
        return output

    def _use_rubberband(self) -> bool:
        return self._backend == "rubberband" or (self._backend == "auto" and rubberband_available())

    # -- execution -----------------------------------------------------------
    def _run(self, cmd: list[str]) -> None:
        """Run a preparation step (cuts, channel layout) so that cancel() can stop it."""
        self._check_cancelled()
        log.debug("exec: %s", " ".join(cmd))
        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                                encoding="utf-8", errors="replace", **_no_window_kwargs())
        self._proc = proc
        try:
            _out, err = proc.communicate()
        finally:
            self._proc = None
        self._check_cancelled()
        if proc.returncode != 0:
            raise error_from_stderr(err)

    def _run_with_progress(self, cmd: list[str], cb: ProgressCb | None,
                           total: float, size: int = 0) -> None:
        """``size``: about how many bytes it writes. With subtitles or a cover in the output it is needed instead of
        ``total``: ffmpeg's time stands still until the next subtitle, and never starts with a cover."""
        self._check_cancelled()
        proc = subprocess.Popen(
            cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            text=True, encoding="utf-8", errors="replace", **_no_window_kwargs(),
        )
        self._proc = proc
        if self._cancelled:                # cancel() came while ffmpeg was starting and didn't see it
            proc.kill()
        assert proc.stdout is not None and proc.stderr is not None
        err_lines: list[str] = []
        drain = threading.Thread(target=lambda: err_lines.extend(proc.stderr), daemon=True)
        drain.start()                      # read stderr meanwhile so a full pipe can't block ffmpeg
        try:
            for line in proc.stdout:
                if size:
                    done, whole = progress_bytes(line.strip()), size
                else:
                    done, whole = progress_seconds(line.strip()), total
                if cb and whole > 0 and done is not None:
                    cb(min(done / whole, 0.999))
            proc.wait()
            drain.join(timeout=5)
        finally:
            self._proc = None
        self._check_cancelled()
        if proc.returncode != 0:
            raise error_from_stderr("".join(err_lines), "export failed")
        if cb:
            cb(1.0)


def _shift_args(offset_ms: float) -> list[str]:
    """Input options that delay (+) or advance (-) a stream-copied dub."""
    s = offset_ms / 1000.0
    if abs(s) < 0.0005:
        return []
    return ["-itsoffset", f"{s:.3f}"] if s > 0 else ["-ss", f"{-s:.3f}"]
