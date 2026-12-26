"""Sharp waveform drawing for the waveform canvas.

A simple painter would draw one pre-computed peak per pixel (aliasing when zoomed out, big steps when
zoomed in). Here the audio is kept at full waveform resolution in a small pyramid of levels; every
paint takes the real maximum per pixel from the best level and draws a smooth, antialiased shape.
At very high zoom the actual signal is drawn as a line.
"""
from __future__ import annotations

from collections.abc import Callable

import numpy as np
from PySide6.QtCore import QPointF, QRectF, QThread, Qt, Signal
from PySide6.QtGui import QBrush, QColor, QPainter, QPen, QPolygonF

from synchron.core.audio_processor import decode_samples, first_sound

L1, L2 = 32, 512          # samples per bin of the two envelope levels


class HD:
    """Waveform data: signed samples (``raw * scale``: -1..1) + abs-max envelopes."""

    def __init__(self, samples: np.ndarray, rate: int):
        self.rate = rate
        self.raw = samples
        self.dur = len(self.raw) / rate if rate else 0.0
        self.l1 = _blockmax(samples, L1)
        # normalise like the original (loudest point = full height)
        self.scale = np.float32(1 / self.l1.max()) if len(self.l1) and self.l1.max() > 0 else np.float32(1)
        self.l1 *= self.scale
        self.l2 = _blockmax(self.l1, L2 // L1)

    def first_sound(self) -> float | None:
        """Where the sound starts (seconds), None if there is only silence."""
        return first_sound(self.l1, self.rate / L1)

    def api_peaks(self, n: int) -> np.ndarray:
        """Peaks in the shape the original widgets expect (abs max, 0..1, n bins)."""
        if len(self.l1) == 0:
            return np.zeros(1, dtype=np.float32)
        n = max(1, min(n, len(self.l1)))
        edges = np.linspace(0, len(self.l1), n + 1).astype(np.int64)
        return np.maximum.reduceat(self.l1, edges[:-1]).astype(np.float32)


def _blockmax(a: np.ndarray, k: int) -> np.ndarray:
    """Max of |a| for every ``k`` values, without a copy of ``a``."""
    whole = len(a) - len(a) % k
    blocks = a[:whole].reshape(-1, k)
    top = np.maximum(blocks.max(axis=1).astype(np.float32), -blocks.min(axis=1).astype(np.float32))
    return np.append(top, np.abs(a[whole:].astype(np.float32)).max()) if whole < len(a) else top


def decode(ffmpeg: str, path: str, rate: int, on_video_time: bool = False, track: int | None = None,
           start: float = 0.0, cancelled: Callable[[], bool] = lambda: False) -> HD:
    return HD(decode_samples(ffmpeg, path, rate, on_video_time, track, cancelled, start), rate)


class HDWorker(QThread):
    done = Signal(object)
    failed = Signal(str)

    def __init__(self, ffmpeg: str, path: str, rate: int, on_video_time: bool = False,
                 track: int | None = None, start: float = 0.0):
        super().__init__()
        self.args = (ffmpeg, path, rate, on_video_time, track, start)
        self._stopped = False

    def stop(self) -> None:
        """Its result isn't needed any more."""
        self._stopped = True

    def run(self) -> None:
        try:
            self.done.emit(decode(*self.args, cancelled=lambda: self._stopped))
        except Exception as exc:
            if not self._stopped:
                self.failed.emit(str(exc))


def _envelope(levels, rate: float, idx0: np.ndarray, idx1: np.ndarray) -> np.ndarray:
    """Max of |signal| for each pixel, sample-index ranges [idx0, idx1)."""
    raw, l1, l2, scale = levels
    spp = float(np.median(idx1 - idx0)) if len(idx0) else 1.0
    if spp >= 2 * L2:
        arr, k = l2, L2
    elif spp >= 2 * L1:
        arr, k = l1, L1
    else:
        # close zoom: only the visible stretch of the signal (not the whole file on every repaint)
        if len(idx0) == 0 or len(raw) == 0:
            return np.zeros(len(idx0), dtype=np.float32)
        lo = int(np.clip(idx0.min(), 0, len(raw) - 1))
        hi = int(np.clip(idx1.max(), lo + 1, len(raw)))
        arr, k = np.abs(raw[lo:hi] * scale), 1
        idx0, idx1 = idx0 - lo, idx1 - lo
    n = len(arr)
    if n == 0:
        return np.zeros(len(idx0), dtype=np.float32)
    a0 = np.clip(idx0 // k, 0, n - 1).astype(np.int64)
    a1 = np.clip(np.maximum(-(-idx1 // k), a0 + 1), 1, n).astype(np.int64)
    lo, hi = int(a0.min()), int(a1.max())
    a0, a1 = a0 - lo, a1 - lo
    arr2 = np.append(arr[lo:hi], np.float32(0))        # only what is drawn, not the whole file
    pairs = np.empty(2 * len(a0), dtype=np.int64)
    pairs[0::2], pairs[1::2] = a0, a1
    return np.maximum.reduceat(arr2, pairs)[0::2]   # max over exactly [a0, a1) per pixel


def paint_lane(canvas, p: QPainter, peaks, dur, w, mid, lane_h, color: QColor, *, offset_s, tempo, span=None):
    """``span``: draw only these pixels (first, last + 1) of the width."""
    hd = None
    store = getattr(canvas, "_hd", {})
    if peaks is getattr(canvas, "_video_peaks", None):
        hd = store.get("video")
    elif peaks is getattr(canvas, "_dub_peaks", None):
        hd = store.get("dub")
    if hd is not None:
        raw, l1, l2, scale, rate, total = hd.raw, hd.l1, hd.l2, hd.scale, hd.rate, len(hd.raw)
    else:  # no full-resolution data: use the given peaks, but without aliasing
        if peaks is None or len(peaks) == 0 or not dur:
            return
        raw = l1 = l2 = np.asarray(peaks, dtype=np.float32)
        scale, rate, total = np.float32(1), len(peaks) / dur, len(peaks)
    if w <= 1 or total == 0:
        return
    amp_h = lane_h / 2.0 * 0.9
    gain = canvas.gain["video" if peaks is canvas._video_peaks else "dub"]
    x0, x1 = span or (0, w)
    if x1 <= x0:
        return
    x = np.arange(x0, x1 + 1, dtype=np.float64)
    vs, vl = canvas.view_start(), canvas.visible_len()
    t = vs + x / w * vl                                   # timeline seconds at each pixel edge
    s = (t - offset_s) * tempo * rate                     # sample index in this lane
    idx = np.floor(s).astype(np.int64)
    i0, i1 = idx[:-1], idx[1:]
    inside = (i1 > 0) & (i0 < total)
    if not inside.any():
        return
    p.save()
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    spp = (s[-1] - s[0]) / (x1 - x0)
    xs = np.nonzero(inside)[0]
    if hd is not None and spp < 2.0:
        # very high zoom: draw the actual signal
        lo, hi = max(0, int(np.floor(s[0])) - 1), min(total, int(np.ceil(s[-1])) + 2)
        if hi - lo < 2:
            p.restore()
            return
        p.setClipRect(QRectF(x0, mid - amp_h, x1 - x0, 2 * amp_h), Qt.ClipOperation.IntersectClip)
        amp_h *= gain
        si = np.arange(lo, hi)
        px = (si / (tempo * rate) + offset_s - vs) / vl * w
        py = mid - raw[lo:hi] * scale * amp_h
        pen = QPen(color, 1.4)
        p.setPen(pen)
        p.drawPolyline(QPolygonF([QPointF(a, b) for a, b in zip(px.tolist(), py.tolist())]))
        p.restore()
        return
    levels = (raw, l1, l2, scale) if hd is not None else (raw, raw, raw, scale)
    if hd is None:
        env = _envelope(levels, rate, np.clip(i0[xs], 0, total - 1), np.clip(i1[xs], 1, total))
        if spp < 1.0:  # zoomed past the data: interpolate smoothly instead of steps
            centre = np.clip((s[:-1][xs] + s[1:][xs]) / 2, 0, total - 1)
            env = np.interp(centre, np.arange(total), raw)
    else:
        env = _envelope(levels, rate, np.clip(i0[xs], 0, total - 1), np.clip(i1[xs], 1, total))
    env = np.minimum(env * gain, 1.0)
    top = mid - env * amp_h
    bot = mid + env * amp_h
    xc = xs + x0 + 0.5
    pts = [QPointF(a, b) for a, b in zip(xc.tolist(), top.tolist())]
    pts += [QPointF(a, b) for a, b in zip(xc[::-1].tolist(), bot[::-1].tolist())]
    fill = QColor(color)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QBrush(fill))
    p.drawPolygon(QPolygonF(pts))
    p.setPen(QPen(QColor(fill.red(), fill.green(), fill.blue(), 255), 0.8))
    p.drawLine(QPointF(float(xc[0]), mid), QPointF(float(xc[-1]), mid))
    p.restore()
