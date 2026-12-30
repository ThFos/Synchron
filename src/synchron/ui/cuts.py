"""Cuts in the dub: position maths, preview audio and black-screen detection."""
from __future__ import annotations

import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from PySide6.QtCore import QThread, Signal

from synchron.core.cuts import active_cuts, place_parts
from synchron.core.ffmpeg_utils import _no_window_kwargs, progress_seconds, run_streaming
from synchron.core.sync_engine import audio_filter
from synchron.models import AudioPlan


# ---------------------------------------------------------------- position maths
def video_pos_of_src(cuts: list[dict], src: float, offset_ms: float, tempo: float) -> float:
    """Video time (s) where the dub plays its file's second ``src``."""
    part = next(p for p in reversed(place_parts(cuts, tempo)) if p.src <= src or p.index == 0)
    return offset_ms / 1000.0 + (part.start + src - part.src) / tempo


def src_at_video(cuts: list[dict], video_s: float, offset_ms: float, tempo: float) -> float:
    """Dub-file time (s) that is heard at video time ``video_s``; in a silence, where the dub goes on after it."""
    at = (video_s - offset_ms / 1000.0) * tempo         # position in the cut dub
    heard = [p for p in place_parts(cuts, tempo) if p.heard]
    part = next((p for p in heard if at < p.stop), heard[-1])
    return max(0.0, part.src + max(at - part.start, part.hidden if part.index else at - part.start))


def faded(level: np.ndarray, per_s: float, src: float, longest: float) -> float:
    """The dub's second, at most ``longest`` after ``src``, where the sound at ``src`` has faded: the quietest place
    before another sound begins. ``src`` if it doesn't fade. ``level``: the dub's peaks, ``per_s`` in a second."""
    some = max(1, round(per_s / 10))
    first = int(src * per_s)
    near = level[first:first + int(longest * per_s) + some]
    if len(near) <= some:
        return src
    near = np.convolve(near, np.full(some, 1 / some), "valid")
    louder = np.flatnonzero(near > 2 * np.minimum.accumulate(near))
    quietest = int(near[:louder[0] if len(louder) else None].argmin())
    return src + (quietest + some / 2) / per_s if near[quietest] < near[0] / 2 else src


def quietest(level: np.ndarray, per_s: float, start: float, end: float) -> tuple[float, bool]:
    """The dub's quietest second from ``start`` to ``end``, near the first silence, and if it is a silence: a tenth of
    the sound around it. ``level``, ``per_s``: as in :func:`faded`."""
    some, first = max(1, round(per_s / 10)), int(start * per_s)
    near = level[first:int(end * per_s) + some]
    if len(near) <= some:
        return start, False
    near = np.convolve(near, np.full(some, 1 / some), "valid")
    around = level[max(0, first - int(5 * per_s)):int((end + 5) * per_s)].mean()
    silent = np.flatnonzero(near <= around / 10)
    at = int(silent[0]) if len(silent) else 0
    at += int(near[at:at + int(per_s) if len(silent) else None].argmin())
    return start + (at + some / 2) / per_s, len(silent) > 0


_SAME_BLACK_S = 2.0         # how far from its place a black screen of the dub may be
_MIN_BLACK_GAP_S = 0.1      # each end of a black screen is found to about one picture


def black_cuts(blacks: list[tuple[float, float]], dub_blacks: list[tuple[float, float]], cuts: list[dict],
               offset_ms: float, tempo: float, heard: tuple[np.ndarray, float] | None = None
               ) -> list[tuple[tuple[float, float], dict, bool]]:
    """[(black screen of the video, cut for it, if it is worth it)]. If the dub has it too (``dub_blacks``, in the dub's seconds), the gap
    is only the difference: 0, only a cut, if they are as long; that isn't worth it where the
    sound goes on. ``heard``: the dub's peaks and how many in a second."""
    out, earlier = [], [c["src"] for c in cuts if c["src"]]
    for a, b in sorted(blacks):         # in video order: each gap shifts what follows
        src, gap, room = src_at_video(cuts, a, offset_ms, tempo), b - a, b - a
        there = min(dub_blacks, key=lambda x: abs(x[0] - src), default=(math.inf, math.inf))
        in_both, good = abs(there[0] - src) <= _SAME_BLACK_S, True
        if in_both:
            src, long = there[0], (there[1] - there[0]) / tempo
            gap = gap - long if abs(gap - long) >= _MIN_BLACK_GAP_S else 0.0
            room = min(long, long + gap)
        if any(-0.2 < c - src < max(0.2, room) for c in earlier):
            continue
        if heard and in_both:
            src, silent = quietest(*heard, src, src + room * tempo + (0 if gap else 1.5))    # no gap: also just after
            good = silent or gap != 0
        elif heard:                     # the end of a sound is heard in the black, not after it
            src = faded(*heard, src, min(1.5, room))
        cut = {"src": round(src, 4), "gap_ms": round(gap * 1000)}
        cuts = sorted([*cuts, cut], key=lambda c: c["src"])
        out.append(((a, b), cut, good))
    return out


# ---------------------------------------------------------------- preview audio
def needs_preview_file(cuts: list[dict], tempo: float, player_handles_speed: bool) -> bool:
    """Whether the preview needs a rendered audio file. Without cuts the player plays the dub itself when
    it plays the speed the way the export will (pitch compensation from the Qt backend, or a pitch that is
    meant to change with the speed)."""
    if active_cuts(cuts):
        return True
    return abs(tempo - 1.0) > 1e-6 and not player_handles_speed


def player_offset_ms(offset_ms: float, latency_ms: float, delay_s: float, tempo: float,
                     from_preview_file: bool) -> float:
    """Offset for the preview player.

    Sound heard ``latency_ms`` late: start the dub that much earlier (preview only, never the export).
    A dub whose sound starts ``delay_s`` later inside its file (e.g. a video) is played that much late by
    the player, while the export starts it at its first sample; a preview file already starts there.
    """
    off = offset_ms - latency_ms
    if delay_s and not from_preview_file:
        off -= delay_s * 1000.0 / (tempo or 1.0)
    return off


@dataclass(frozen=True)
class PreviewPlan:
    """How the preview plays the dub (used by ``MainWindow._render_preview``)."""
    render: bool        # make a preview WAV: cuts, or a speed the player can't play right by itself
    bake_speed: bool    # the WAV holds the speed (pitch kept); False: the player plays the speed itself


def preview_plan(cuts: list[dict], tempo: float, keep_pitch: bool, player_handles_speed: bool) -> PreviewPlan:
    """Pitch kept: the speed goes into the preview WAV (atempo). Pitch changing with the speed: the WAV
    has only the cuts and the player plays it faster / slower, so the pitch follows, as in the export."""
    render = needs_preview_file(cuts, tempo, player_handles_speed)
    return PreviewPlan(render, render and keep_pitch)


def make_preview(ffmpeg: str, src: str, cuts: list[dict], tempo: float, out: str,
                 bake_speed: bool = True, track: int = 0, cancelled: Callable[[], bool] = lambda: False) -> str:
    """Audio-only WAV for the preview with cuts AND speed already applied (pitch preserved).

    The player then plays plain PCM at normal rate: exact seeking and no video decoding of a dub that
    is a video file. ``bake_speed`` False: only the cuts are applied and the player plays the file
    faster / slower itself (when the pitch is meant to change with the speed).
    Ends early, raising FFmpegError, when ``cancelled()`` turns true.
    """
    fc = audio_filter(AudioPlan(tempo, 0.0, True), apply_tempo=bake_speed, input_label=f"0:a:{track}",
                      output_label="p", cuts=cuts)
    run_streaming([ffmpeg, "-y", "-hide_banner", "-v", "error", "-i", src, "-filter_complex", fc, "-map", "[p]",
                   "-vn", "-sn", "-dn", "-ac", "2", "-ar", "48000", "-c:a", "pcm_s16le", out],
                  lambda _: None, cancelled)
    return out


class CutPreviewWorker(QThread):
    """Renders the preview WAV (cuts + speed) in the background."""
    done = Signal(str, int, float)
    failed = Signal(str)

    def __init__(self, ffmpeg: str, src: str, cuts: list[dict], tempo: float, out: str, token: int,
                 bake_speed: bool = True, track: int = 0):
        super().__init__()
        self.args = (ffmpeg, src, [dict(c) for c in cuts], tempo, out, bake_speed, track)
        self.token = token
        self.baked_tempo = float(tempo) if bake_speed else 1.0   # the speed inside the file; the player plays the rest
        self._stopped = False

    def stop(self) -> None:
        """Its result isn't needed any more."""
        self._stopped = True

    def run(self) -> None:
        try:
            make_preview(*self.args, cancelled=lambda: self._stopped)
            if not self._stopped:
                self.done.emit(self.args[4], self.token, self.baked_tempo)
        except Exception as exc:
            if not self._stopped:
                self.failed.emit(str(exc))
        if self._stopped:                       # also when it was ready just before
            Path(self.args[4]).unlink(missing_ok=True)


# preview files live in a private folder of this session: <temp>/synchron_preview_<pid>_xxxx
_PREVIEW_PREFIX = "synchron_preview_"
_preview_dir: str | None = None


def preview_path(token: int) -> str:
    global _preview_dir
    if not _preview_dir or not os.path.isdir(_preview_dir):
        _preview_dir = tempfile.mkdtemp(prefix=f"{_PREVIEW_PREFIX}{os.getpid()}_")
    return os.path.join(_preview_dir, f"dub_{token}.wav")


def cleanup_previews(keep: str | None = None) -> None:
    """Delete this session's old preview files, and the folders of sessions that are no longer running
    (e.g. after a crash)."""
    if _preview_dir and os.path.isdir(_preview_dir):
        for f in os.listdir(_preview_dir):
            p = os.path.join(_preview_dir, f)
            if p != keep:
                try:
                    os.remove(p)
                except OSError:
                    pass  # still in use by the player (Windows); removed next time
    base = tempfile.gettempdir()
    try:
        names = os.listdir(base)
    except OSError:
        return
    for name in names:
        if not name.startswith(_PREVIEW_PREFIX):
            continue
        try:
            pid = int(name[len(_PREVIEW_PREFIX):].split("_", 1)[0])
        except ValueError:
            continue
        if pid != os.getpid() and not _pid_running(pid):
            shutil.rmtree(os.path.join(base, name), ignore_errors=True)


def _pid_running(pid: int) -> bool:
    if pid <= 0:
        return False
    if sys.platform == "win32":
        import ctypes
        kernel32 = ctypes.windll.kernel32
        handle = kernel32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
        if not handle:
            return False
        try:
            code = ctypes.c_ulong()
            kernel32.GetExitCodeProcess(handle, ctypes.byref(code))
            return code.value == 259  # STILL_ACTIVE
        finally:
            kernel32.CloseHandle(handle)
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


# ---------------------------------------------------------------- black screens
class BlackDetectWorker(QThread):
    """Finds black screens in the video with FFmpeg's blackdetect filter."""
    progress = Signal(float)
    done = Signal(list)
    failed = Signal(str)

    RE = re.compile(r"black_start:\s*([\d.]+)\s+black_end:\s*([\d.]+)\s+black_duration:\s*([\d.]+)")

    def __init__(self, ffmpeg: str, video: str, duration: float, min_len: float = 0.5,
                 start: float = 0.0):
        super().__init__()
        self.ffmpeg, self.video, self.duration, self.min_len = ffmpeg, video, duration, min_len
        self.start_s = start                    # see ``codecs.lost_start``
        self._proc = None
        self._cancelled = False

    def run(self) -> None:
        cmd = [self.ffmpeg, "-hide_banner", "-nostats", "-itsoffset", f"{self.start_s:.6f}", "-i", self.video,
               "-an", "-sn", "-dn", "-vf", f"scale=320:-2,blackdetect=d={self.min_len}:pic_th=0.97:pix_th=0.10",
               "-progress", "pipe:1", "-f", "null", "-"]
        found = []
        try:
            self._proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                                          encoding="utf-8", errors="replace", **_no_window_kwargs())
            if self._cancelled:             # stop() came before there was a process to end
                self._proc.kill()
            err_lines: list[str] = []
            t = threading.Thread(target=lambda: err_lines.extend(self._proc.stderr), daemon=True)
            t.start()
            for line in self._proc.stdout:
                secs = progress_seconds(line.strip())
                if secs is not None and self.duration > 0:
                    self.progress.emit(min(1.0, secs / self.duration))
            self._proc.wait()
            t.join(timeout=5)
            if self._cancelled:
                return                                  # stopped on purpose: no result, no error
            for line in err_lines:
                m = self.RE.search(line)
                if m:
                    found.append((float(m.group(1)), float(m.group(2))))
            if self._proc.returncode not in (0, None) and not found:
                raise RuntimeError("".join(err_lines)[-500:])
            self.done.emit(found)
        except Exception as exc:
            if not self._cancelled:
                self.failed.emit(str(exc))

    def stop(self) -> None:
        self._cancelled = True
        if self._proc and self._proc.poll() is None:
            self._proc.kill()
