"""FFmpeg/FFprobe discovery and helpers."""
from __future__ import annotations

import json
import logging
import shutil
import subprocess
import threading
from collections.abc import Callable
from dataclasses import dataclass
from functools import lru_cache

log = logging.getLogger(__name__)

# Map a logical accelerator to its ffmpeg H.264 encoder name.
HWACCEL_ENCODERS: dict[str, str] = {
    "nvenc": "h264_nvenc",
    "qsv": "h264_qsv",
    "videotoolbox": "h264_videotoolbox",
    "amf": "h264_amf",
}
_CREATE_NO_WINDOW = 0x08000000  # Windows: suppress console flashes


class FFmpegError(RuntimeError):
    """Raised when an ffmpeg/ffprobe invocation fails.

    ``details`` keeps the end of ffmpeg's error output (the message itself is only its last line).
    """

    def __init__(self, message: str, details: str = "") -> None:
        super().__init__(message)
        self.details = details or message


class ExportCancelled(FFmpegError):
    """The export was stopped on purpose (e.g. the window was closed)."""


def error_from_stderr(stderr: str, default: str = "ffmpeg failed") -> FFmpegError:
    """An FFmpegError whose message is ffmpeg's last meaningful line, with the full tail as details."""
    lines = [ln.strip() for ln in (stderr or "").splitlines()
             if ln.strip() and ln.strip() != "Conversion failed!"]
    return FFmpegError(lines[-1] if lines else default, (stderr or "")[-4000:])


def progress_seconds(line: str) -> float | None:
    """Seconds done, from a ``-progress`` line such as ``out_time_ms=1234567`` (else None)."""
    if not line.startswith("out_time_ms="):
        return None
    try:
        return int(line.split("=", 1)[1]) / 1_000_000
    except ValueError:
        return None


def progress_bytes(line: str) -> int | None:
    """Bytes written, from a ``-progress`` line such as ``total_size=1234567`` (else None)."""
    key, _, value = line.partition("=")
    return int(value) if key == "total_size" and value.isdigit() else None


# What ffmpeg says when an encoder (or the hardware behind it) can't be opened.
_ENCODER_OPEN_FAILURES = (
    "error while opening encoder", "could not open encoder", "unknown encoder", "encoder not found",
    "no capable devices found", "no nvenc capable devices", "openencodesessionex failed",
    "cannot load nvcuda", "cannot load libcuda", "driver does not support", "device creation failed",
    "failed to create", "unsupported device", "error creating a mfx session", "no device available",
    "cannot create", "failed to initialise", "failed to initialize",
)


def encoder_failed(text: str, encoders: tuple[str, ...] = ()) -> bool:
    """True if ffmpeg's error output says one of ``encoders`` (or any encoder) could not be opened."""
    low = (text or "").lower()
    if not any(s in low for s in _ENCODER_OPEN_FAILURES):
        return False
    return not encoders or any(e and e.lower() in low for e in encoders)


@dataclass(slots=True)
class FFTools:
    ffmpeg: str
    ffprobe: str


def _resolve(explicit: str, name: str) -> str:
    if explicit:
        return explicit
    found = shutil.which(name) or shutil.which(name + ".exe")
    if not found:
        raise FFmpegError(f"Could not locate '{name}'. Install FFmpeg or set its path in config.")
    return found


def resolve_tools(ffmpeg_path: str = "", ffprobe_path: str = "") -> FFTools:
    return FFTools(ffmpeg=_resolve(ffmpeg_path, "ffmpeg"),
                   ffprobe=_resolve(ffprobe_path, "ffprobe"))


def _no_window_kwargs() -> dict:
    import sys
    if sys.platform == "win32":
        return {"creationflags": _CREATE_NO_WINDOW}
    return {}


# ffmpeg/ffprobe processes started by run() / run_capture() / run_streaming() that are still running
_running: set[subprocess.Popen] = set()
_stopped: set[subprocess.Popen] = set()
_lock = threading.Lock()
_CANCEL_CHECK_S = 0.05


def run_capture(cmd: list[str], *, input: bytes | None = None, **kwargs) -> subprocess.CompletedProcess:
    """Like ``subprocess.run(cmd, capture_output=True, ...)``, but the process can be ended with
    :func:`stop_running` (raises :class:`FFmpegError` then)."""
    opts = {**_no_window_kwargs(), **kwargs}          # a caller's own creationflags win
    stdin = subprocess.DEVNULL if input is None else subprocess.PIPE
    proc = subprocess.Popen(cmd, stdin=stdin, stdout=subprocess.PIPE, stderr=subprocess.PIPE, **opts)
    with _lock:
        _running.add(proc)
    try:
        out, err = proc.communicate(input)
    finally:
        with _lock:
            _running.discard(proc)
            stopped = proc in _stopped
            _stopped.discard(proc)
    if stopped:
        raise FFmpegError("stopped")
    return subprocess.CompletedProcess(cmd, proc.returncode, out, err)


def run_streaming(cmd: list[str], on_data: Callable[[bytes], None],
                  cancelled: Callable[[], bool] = lambda: False) -> None:
    """Run ffmpeg and hand over its output while it works. Ends early, raising :class:`FFmpegError`, when
    ``cancelled()`` turns true (it is called from another thread) or on :func:`stop_running`."""
    log.debug("exec: %s", " ".join(cmd))
    proc = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                            **_no_window_kwargs())
    with _lock:
        _running.add(proc)
    err: list[bytes] = []
    reader = threading.Thread(target=lambda: err.append(proc.stderr.read()), daemon=True)
    reader.start()
    ended, killed = threading.Event(), threading.Event()

    def watch() -> None:            # ffmpeg can work for seconds, with 1 GB for 4K, before its first output
        while not ended.wait(_CANCEL_CHECK_S):
            if cancelled():
                killed.set()
                proc.kill()
                return
    threading.Thread(target=watch, daemon=True).start()
    chunk, stopped = b"", False
    try:
        while chunk := proc.stdout.read1(1 << 16):
            if cancelled():
                stopped = True
                break
            on_data(chunk)
    finally:
        ended.set()
        if proc.poll() is None and (stopped or chunk):   # cancelled, or on_data failed
            proc.kill()
        proc.wait()
        # before the join: this ends an ffmpeg that a launcher (Chocolatey's) started, which kill() doesn't reach
        proc.stdout.close()
        reader.join(timeout=5)
        with _lock:
            _running.discard(proc)
            stopped = stopped or killed.is_set() or proc in _stopped
            _stopped.discard(proc)
    if stopped:
        raise FFmpegError("stopped")
    if proc.returncode != 0:
        raise error_from_stderr(b"".join(err).decode("utf-8", "replace"))


def stop_running() -> None:
    """End EVERY ffmpeg/ffprobe started by run() / run_capture() / run_streaming() anywhere in the app
    (waveforms, previews, probes, pictures). Only for closing the app (see ``gui.workers.stop_jobs``): their jobs
    then raise FFmpegError.
    The export has its own processes and its own cancel()."""
    with _lock:
        procs = list(_running)
        _stopped.update(procs)
    for p in procs:
        try:
            p.kill()
        except OSError:
            pass


def run(cmd: list[str], check: bool = True) -> subprocess.CompletedProcess[str]:
    log.debug("exec: %s", " ".join(cmd))
    proc = run_capture(cmd, text=True, encoding="utf-8", errors="replace")
    if check and proc.returncode != 0:
        log.error("ffmpeg failed (%d): %s", proc.returncode, proc.stderr[-2000:])
        raise error_from_stderr(proc.stderr)
    return proc


def ffprobe_json(ffprobe: str, path: str, entries: str) -> dict:
    """What ffprobe says about ``path`` (``entries``: its -show_entries). FFmpegError if it can't be read."""
    try:
        proc = run([ffprobe, "-v", "error", "-show_entries", entries, "-of", "json", path])
        return json.loads(proc.stdout or "{}")
    except (OSError, ValueError) as exc:        # ffprobe could not start, or its answer is not JSON
        raise FFmpegError(f"ffprobe: {exc}") from exc


@lru_cache(maxsize=4)
def available_encoders(ffmpeg: str) -> frozenset[str]:
    """Return the set of HW-accel logical names whose encoder is available."""
    try:
        out = run([ffmpeg, "-hide_banner", "-encoders"], check=False).stdout
    except Exception as exc:  # pragma: no cover - defensive
        log.warning("Encoder probe failed: %s", exc)
        return frozenset()
    found = {name for name, enc in HWACCEL_ENCODERS.items() if enc in out}
    log.info("Available HW encoders: %s", sorted(found) or "none")
    return frozenset(found)


@lru_cache(maxsize=4)
def has_filter(ffmpeg: str, name: str) -> bool:
    """False if this ffmpeg was built without the filter."""
    return f" {name} " in run([ffmpeg, "-hide_banner", "-filters"], check=False).stdout


def hwaccel_choices(ffmpeg: str, preference: str) -> list[str]:
    """What to encode the video with, in this order until one can be opened: that this FFmpeg knows an encoder doesn't
    mean that the computer has the graphics card for it. "none", the processor, is always the last."""
    wanted = HWACCEL_ENCODERS if preference == "auto" else (preference,)
    avail = available_encoders(ffmpeg) if preference != "none" else ()
    return [name for name in wanted if name in avail] + ["none"]


def pick_hwaccel(ffmpeg: str, preference: str) -> str | None:
    """The encoder of the first of the ``hwaccel_choices`` (None: the processor)."""
    return HWACCEL_ENCODERS.get(hwaccel_choices(ffmpeg, preference)[0])


def atempo_chain(tempo: float) -> list[str]:
    """Decompose an arbitrary tempo into chained atempo filters (each in [0.5, 2.0])."""
    if tempo <= 0:
        raise ValueError("tempo must be positive")
    factors: list[float] = []
    t = tempo
    while t > 2.0:
        factors.append(2.0)
        t /= 2.0
    while t < 0.5:
        factors.append(0.5)
        t /= 0.5
    factors.append(t)
    return [f"atempo={f:.6f}" for f in factors]
