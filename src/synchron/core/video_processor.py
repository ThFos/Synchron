"""Media probing and the export pipeline (audio replacement / mux)."""
from __future__ import annotations

import logging
import os
import shutil
import subprocess
import tempfile
import threading
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from itertools import pairwise
from pathlib import Path

from synchron import APP_NAME
from synchron.core import codecs, sync_engine
from synchron.core.audio_processor import rubberband_available, stretch_rubberband
from synchron.core.cuts import active_cuts
from synchron.core.ffmpeg_utils import (
    ExportCancelled, FFTools, _no_window_kwargs, error_from_stderr, ffprobe_json,
    has_filter, pick_hwaccel, progress_bytes, progress_seconds,
)
from synchron.core.hdr import HDR_CURVES, HDR_FILTER
from synchron.models import AudioPlan, ExportSettings, MediaInfo, SyncProfile

log = logging.getLogger(__name__)
_EVEN_SIZE = "crop=trunc(iw/2)*2:trunc(ih/2)*2"         # the encoders and zscale refuse odd ones

ProgressCb = Callable[[float], None]  # 0.0..1.0


def free_name(path: str | Path) -> Path:
    """``path``, or "name (2).ext" etc. if it exists."""
    first, n = Path(path), 2
    p = first
    while p.exists():
        p, n = first.with_stem(f"{first.stem} ({n})"), n + 1
    return p


@contextmanager
def when_complete(output: str | Path, replace: bool = True) -> Iterator[str]:
    """The name to write to: the file is called ``output`` only when it is complete, and one that fails or is stopped
    leaves nothing. If ``output`` exists it is replaced, or else the new file gets a free name."""
    target = Path(output)
    new = target.with_name(f"synchron-{os.getpid()}-{threading.get_ident()}.part{target.suffix}")
    try:
        yield str(new)
        os.replace(new, target if replace else free_name(target))
    except BaseException:
        new.unlink(missing_ok=True)
        raise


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
    data = ffprobe_json(tools.ffprobe, path, "stream=codec_type,width,height,avg_frame_rate,r_frame_rate,"
                                             "color_transfer,sample_rate,channels:stream_disposition=attached_pic:"
                                             "format=duration")
    info = MediaInfo(path=path)
    info.duration = float(data.get("format", {}).get("duration", 0.0) or 0.0)
    for st in data.get("streams", []):
        if st.get("codec_type") == "video" and not info.has_video and not codecs.is_cover(st):
            info.has_video = True
            info.hdr = st.get("color_transfer") in HDR_CURVES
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


def replaces_source(profile: SyncProfile, output: str) -> bool:
    """An export with this name would destroy the video or the dub that it is made from."""
    for source in (profile.video_path, profile.audio_path):
        try:
            if Path(output).samefile(source):
                return True
        except OSError:             # not there (yet)
            pass
    return False


class Exporter:
    """Builds and runs the FFmpeg export command for a :class:`SyncProfile`."""

    def __init__(self, tools: FFTools, stretch_backend: str = "auto") -> None:
        self._tools = tools
        self._backend = stretch_backend
        self._proc: subprocess.Popen | None = None   # the ffmpeg run in progress (for cancel())
        self._cancelled = False
        self._override: str | None = None            # ``codecs``: the codec to use instead of one that refused
        self.last_notes: dict = {}                   # what the last export had to do differently

    # -- command construction ------------------------------------------------
    def _video_args(self, ex: ExportSettings, video_path: str) -> list[str]:
        video = codecs.probe_video(video_path, self._tools.ffprobe)
        keep_hdr = ex.transcode_video and video["hdr"] and not ex.hdr_to_sdr
        hevc = keep_hdr or not ex.transcode_video and video["vcodec"] == "hevc"
        # Apple's players only open HEVC in an MP4 under this name; ffmpeg writes hev1
        name = ["-tag:v", "hvc1"] if hevc and codecs.is_mp4(ex.container) else []
        if not ex.transcode_video:
            return ["-c:v", "copy", *name]
        enc = pick_hwaccel(self._tools.ffmpeg, ex.hwaccel)
        if keep_hdr:                # setparams: some files name only the brightness curve
            picture = ["-vf", f"{_EVEN_SIZE},setparams=color_primaries=bt2020:colorspace=bt2020nc,"
                              "format=yuv420p10|p010", *name]
            if enc:
                enc = codecs.hevc_encoder(enc)
                log.info("Transcoding HDR video with %s", enc)
                return [*picture, "-c:v", enc, "-profile:v", "main10", *_quality_args(enc, ex.video_quality)]
            log.info("Transcoding HDR video with libx265 (software)")
            return [*picture, "-c:v", "libx265", "-crf", ex.video_quality, "-preset", "medium",
                    "-x265-params", "log-level=error"]
        picture = ["-vf", f"{_EVEN_SIZE},{self._picture_filter(video_path)}"]
        if enc:
            log.info("Transcoding video with %s", enc)
            return [*picture, "-c:v", enc, *_quality_args(enc, ex.video_quality)]
        log.info("Transcoding video with libx264 (software)")
        return [*picture, "-c:v", "libx264", "-crf", ex.video_quality, "-preset", "medium"]

    def _picture_filter(self, video_path: str) -> str:
        """8 bit and the colours of a normal screen: few players show 10-bit or HDR H.264, and few graphics cards
        make it."""
        eight_bit = "format=yuv420p|nv12"               # the encoder takes the one it knows
        if not codecs.probe_video(video_path, self._tools.ffprobe)["hdr"]:
            return eight_bit
        if not has_filter(self._tools.ffmpeg, "zscale"):
            log.warning("This FFmpeg has no zscale: the HDR colours stay as they are")
            return eight_bit
        return f"{HDR_FILTER}sidedata=delete,{eight_bit}"       # sidedata: the notes for HDR screens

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
        apply_tempo = prepared_audio is None  # pre-stretched audio already has the cuts and the tempo baked in
        copy_dub = audio is not None and audio.copy
        audio_only = codecs.is_audio_only(ex.container)
        if audio_only:
            originals, subtitle_args = [], []
        video = [] if audio_only else ["-map", "0:V:0"]        # V: not a cover

        # +genpts: MPEG-PS / some AVI files have packets without timestamps
        cmd = [self._tools.ffmpeg, "-y", "-hide_banner", "-v", "error",
               "-fflags", "+genpts", "-i", profile.video_path]
        if copy_dub:
            cmd += _shift_args(audio.shift_ms)
        else:
            cmd += codecs.FULL_LEVEL
        cmd += ["-i", audio_input]

        if copy_dub:
            cmd += [*video, "-map", dub]
        else:
            rate = 0
            if apply_tempo and plan.needs_stretch and not plan.preserve_pitch:
                rate = (codecs.probe_audio(audio_input, self._tools.ffprobe, track) or {}).get("rate") or 0
                if not rate:
                    log.warning("Sample rate of the dub unknown: the speed change keeps the pitch")
            cmd += ["-filter_complex", sync_engine.audio_filter(
                plan, apply_tempo=apply_tempo, input_label=dub, sample_rate=rate,
                cuts=None if prepared_audio else profile.sync.cuts, layout=audio.layout if audio else "")]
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
            cmd += self._video_args(ex, profile.video_path)
        if not codecs.is_mp4(ex.container):     # no ffmpeg tags in the MKV; before the tags of each track
            cmd += ["-fflags", "+bitexact", "-metadata:s", "encoder="]
        if audio is None:
            cmd += ["-c:a:0", ex.audio_codec, "-b:a:0", ex.audio_bitrate or "192k"]
        elif copy_dub:
            cmd += ["-c:a:0", "copy"]
            if audio.shift_ms < 0:
                cmd += ["-copypriorss:a:0", "0"]        # without what is now before the beginning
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
            # the dub says Synchron, its DURATION counts as a statistic (as in mkvmerge)
            cmd += ["-metadata:s:a:0", f"encoder={APP_NAME}", "-metadata:s:a:0", "_STATISTICS_TAGS=DURATION"]
            if ex.transcode_video and not audio_only:
                cmd += ["-metadata:s:v:0", f"encoder={APP_NAME}"]

        if ex.container == "mp4":
            cmd += ["-movflags", "+faststart"]
        elif ex.container == "wav":
            cmd += ["-rf64", "auto"]                # a plain WAV stops at 4 GB
        used = [m[2:].rstrip("?").lower() for option, m in pairwise(cmd) if option == "-map" and m.startswith("0:")]
        i = cmd.index("-i")
        cmd[i:i] = _shift_args(codecs.lost_start(profile.video_path, self._tools.ffprobe, *used) * 1000)
        cmd += ["-progress", "pipe:1", "-nostats", output]
        return cmd

    def export(self, profile: SyncProfile, output: str,
               progress_cb: ProgressCb | None = None,
               total_duration: float = 0.0) -> str:
        """Export with cuts, encoder fallbacks and CPU fallback for video (see ``codecs``).

        It gets its name only when it is complete: one that fails or is stopped leaves nothing, and doesn't cost the
        file that it would replace."""
        self._cancelled = False
        if replaces_source(profile, output):        # ffmpeg can't notice: it writes to another name
            raise ValueError("The export can't replace the video or the dub that it is made from.")
        target = Path(output)
        if target.exists():                 # read-only or in use: say so now, not after the export
            target.open("ab").close()
            os.replace(target, target)      # Windows: fails when another program has it open
        with when_complete(target) as new:
            codecs.export(self, profile, new, progress_cb, total_duration)
        return output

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
        plan = sync_engine.build_plan(profile.sync)
        prepared: str | None = None
        tmpdir: str | None = None
        try:
            # Rubberband (when installed) renders the speed change beforehand. Without it, atempo does it
            # inside the export itself: no extra WAV (that would be 16-bit, large and could not be stopped).
            if plan.needs_stretch and profile.sync.preserve_pitch and self._use_rubberband():
                tmpdir = tempfile.mkdtemp(prefix="synchron_")
                prepared = self._stretched(profile, plan, Path(tmpdir))
            self._check_cancelled()
            cmd = self.build_command(profile, output, prepared)
            size = 0
            if "-c:s" in cmd and not profile.export.transcode_video:
                size = Path(profile.video_path).stat().st_size     # the picture is copied: about as large as the video
            self._run_with_progress(cmd, progress_cb, total_duration, size)
        finally:
            if tmpdir:
                shutil.rmtree(tmpdir, ignore_errors=True)
        log.info("Export complete: %s", output)
        return output

    def _stretched(self, profile: SyncProfile, plan: AudioPlan, folder: Path) -> str | None:
        """The dub with its cuts and its speed, from Rubberband; None if that fails."""
        src, track, out = profile.audio_path, profile.audio_track, str(folder / "stretched.wav")
        info = codecs.probe_audio(src, self._tools.ffprobe, track) or {}
        cuts, layout = active_cuts(profile.sync.cuts), codecs.missing_layout(info)
        try:
            if cuts or layout or info.get("delay"):         # it reads a file as it is
                dub_filter = sync_engine.audio_filter(AudioPlan(plan.tempo, 0.0, True), apply_tempo=False,
                                                      input_label=f"0:a:{track}", cuts=cuts, layout=layout)
                src = str(folder / "dub.wav")
                self._run(codecs.dub_wav_cmd(self._tools.ffmpeg, profile.audio_path, dub_filter, src))
            stretch_rubberband(src, out, plan.tempo)
        except ExportCancelled:
            raise
        except Exception as exc:
            log.warning("Rubberband stretch failed (%s); using inline atempo.", exc)
            return None
        return out

    def _use_rubberband(self) -> bool:
        return self._backend == "rubberband" or (self._backend == "auto" and rubberband_available())

    # -- execution -----------------------------------------------------------
    def _run(self, cmd: list[str]) -> None:
        """Run a preparation step so that cancel() can stop it."""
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


def _quality_args(encoder: str, crf: str) -> list[str]:
    """The quality (as x264's CRF: 0-51, lower is better) in the options of a hardware encoder."""
    q = int(float(crf))
    if encoder.endswith("_videotoolbox"):
        return ["-q:v", str(round(100 - 1.75 * q))]         # 1-100, higher is better
    if encoder.endswith("_qsv"):
        return ["-global_quality", str(max(q, 1))]
    if encoder.endswith("_amf"):
        b_frames = ["-qp_b", str(q)] if encoder == "h264_amf" else []           # its HEVC has none
        return ["-rc", "cqp", "-qp_i", str(q), "-qp_p", str(q), *b_frames]
    return ["-cq", str(q), "-b:v", "0"]


def _shift_args(offset_ms: float) -> list[str]:
    """Input options that make a file start later (+) or earlier (-)."""
    return ["-itsoffset", f"{offset_ms / 1000:.3f}"] if abs(offset_ms) >= 0.5 else []
