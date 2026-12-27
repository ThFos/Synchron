"""Audio analysis (waveform peaks) and pitch-preserving time-stretch."""
from __future__ import annotations

import logging
from collections.abc import Callable

import numpy as np

from synchron.core.ffmpeg_utils import FFmpegError, FFTools, run_streaming

log = logging.getLogger(__name__)


def decode_mono(ffmpeg: str, audio_path: str, sample_rate: int = 8000, on_video_time: bool = False,
                track: int | None = None) -> np.ndarray:
    """:func:`decode_samples` as float samples (-1..1)."""
    return decode_samples(ffmpeg, audio_path, sample_rate, on_video_time, track).astype(np.float32) / 32768.0


def decode_samples(ffmpeg: str, audio_path: str, sample_rate: int = 8000, on_video_time: bool = False,
                   track: int | None = None, cancelled: Callable[[], bool] = lambda: False,
                   start: float = 0.0, on_seconds: Callable[[float], None] = lambda s: None) -> np.ndarray:
    """Decode audio track ``track`` of ``audio_path`` (None: the one FFmpeg prefers) to mono 16-bit samples.

    ``on_video_time``: silence is added where the file has no sound (a track that starts later than the picture),
    so that the samples follow the video's time. Without it the first sample is time 0, as for the dub.
    ``start``: see ``codecs.lost_start``.
    Ends early, raising FFmpegError, when ``cancelled()`` turns true.
    """
    cmd = [
        ffmpeg, "-v", "error", "-itsoffset", f"{start:.6f}", "-i", audio_path, "-vn", "-sn", "-dn",
        *(["-map", f"0:a:{track}"] if track is not None else []),
        *(["-af", "aresample=async=1:first_pts=0"] if on_video_time else []),
        "-ac", "1", "-ar", str(sample_rate), "-f", "s16le", "-",
    ]
    log.debug("Decoding waveform: %s", audio_path)
    pcm = bytearray()                  # not run_capture(): its small pieces take as much memory again

    def add(chunk: bytes) -> None:
        pcm.extend(chunk)
        on_seconds(len(pcm) / 2 / sample_rate)

    try:
        run_streaming(cmd, add, cancelled)
    except FFmpegError as exc:
        if not pcm or str(exc) == "stopped":    # else a damaged file: what could be read
            raise
    return np.frombuffer(pcm, dtype=np.int16, count=len(pcm) // 2)


def first_sound(envelope: np.ndarray, rate: float) -> float | None:
    """Where the sound starts (seconds), however quiet: over -60 dB of the loudest point. None: only silence.

    ``envelope`` is the maximum of |signal| per block, ``rate`` the blocks per second. A lone click doesn't
    count: three blocks of the next 0.1 s must have sound.
    """
    if len(envelope) == 0 or not envelope.max() > 0:
        return None
    loud = envelope > envelope.max() * 0.001
    window = max(3, round(rate * 0.1))
    total = np.concatenate([[0], np.cumsum(loud)])
    ends = np.minimum(np.arange(len(loud)) + window, len(loud))
    starts = np.nonzero(loud & (total[ends] - total[:-1] >= 3))[0]
    return float(starts[0] / rate) if len(starts) else None


def extract_peaks(tools: FFTools, audio_path: str, *, sample_rate: int = 8000,
                  num_peaks: int = 4000) -> tuple[np.ndarray, float]:
    """Decode ``audio_path`` to mono PCM and return (peaks[-1..1], duration_s).

    ``peaks`` has length ``num_peaks``; each value is the max absolute amplitude
    over its time bin — suitable for a compact waveform overview.
    """
    samples = decode_mono(tools.ffmpeg, audio_path, sample_rate)
    if samples.size == 0:
        return np.zeros(num_peaks, dtype=np.float32), 0.0

    duration = samples.size / sample_rate
    n = min(num_peaks, samples.size)
    # Bin samples and take per-bin peak magnitude (vectorised).
    edges = np.linspace(0, samples.size, n + 1).astype(np.int64)
    peaks = np.maximum.reduceat(np.abs(samples), edges[:-1]).astype(np.float32)
    if peaks.size < num_peaks:
        peaks = np.pad(peaks, (0, num_peaks - peaks.size))
    return peaks, duration


# --- time-stretch ---------------------------------------------------------

def rubberband_available() -> bool:
    try:
        import pyrubberband  # noqa: F401
        import soundfile  # noqa: F401
        return True
    except Exception:
        return False


def stretch_rubberband(src: str, dst: str, tempo: float) -> None:
    import pyrubberband as prb
    import soundfile as sf

    data, sr = sf.read(src, always_2d=True)
    # rubberband 'rate' > 1 => faster/shorter, matching our tempo definition.
    stretched = prb.time_stretch(data, sr, tempo)
    sf.write(dst, stretched, sr, subtype="FLOAT")   # 32-bit float: a 24-bit dub loses nothing
    log.info("Rubberband stretch tempo=%.6f -> %s", tempo, dst)
