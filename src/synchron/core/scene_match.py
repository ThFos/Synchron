"""Finds where the video and a dub that is itself a video differ, by comparing their pictures.

TV recordings and streaming versions of the same episode often differ: another speed (25 fps), scenes that
only one of them has, an intro that was not sped up. Sound can't show this when the languages differ, but the
pictures are the same.

1. Both videos become tiny grey pictures, ``FPS`` per second, without their black bars.
2. Every ``STEP_S`` seconds a few seconds of the video are looked up in the whole dub (``find_anchors``).
3. The anchors form straight lines, dub = speed * video + start (``fit_lines``). A jump between two lines of
   the same speed is a scene that only one of the two has; its exact place is found picture by picture.
4. The anchors are measured again with all their pictures (``_sharpen``). That shows small jumps, down to
   ``MIN_STEP_S``, and a speed that is slightly off the standard one.

"tempo" means the same as in ``sync_engine``: seconds of dub played per second of video.
"""
from __future__ import annotations

import logging
import re
import sys
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from functools import lru_cache

import numpy as np

from synchron.core.ffmpeg_utils import FFmpegError, run, run_streaming
from synchron.models import STANDARD_FPS

log = logging.getLogger(__name__)

FPS = 10                      # pictures per second that are compared
_W, _H = 32, 24               # size they are decoded at
_FW, _FH = 12, 9              # size they are compared at
STEP_S = 4.0                  # distance between the places looked up
WINDOW_S = 8.0                # how much video is looked up at each place
MIN_SCORE = 0.35              # similarity (0..1) below which a place counts as not found
MIN_DIFF_S = 0.3              # shorter differences can't be told from inaccuracy,
MIN_STEP_S = 0.06             # or than this with sharpened anchors
TOLERANCE_S = 0.2             # how far from its line an anchor may be
MIN_ANCHORS = 4               # a line needs this many
STEP_ANCHORS = 5              # and each side of a small step this many
MAX_SPEED_DIFF = 0.08         # 25 / 23.976 is 4%
READERS = ("auto", "cpu", "gpu")
_TRY_S = 10                   # how much video is read to see which one is faster
_TRY_FROM_S = 300.0           # not worth it for shorter videos
_AT_ONCE = 5000               # pictures: as floats they take 4 times the memory
_PLACES_AT_ONCE = 8


class NoMatch(RuntimeError):
    """The two videos don't show the same pictures."""


@dataclass(slots=True)
class Line:
    """A stretch where the dub follows the video: dub second = tempo * video second + start."""

    first: float              # video seconds
    last: float
    tempo: float
    start: float

    def dub_at(self, video_s):
        return self.tempo * video_s + self.start


@dataclass(slots=True)
class Difference:
    """A scene that only one of the two has. ``gap_s`` is in video time: + only in the video, - only in the dub."""

    video_s: float
    dub_s: float
    gap_s: float


@dataclass(slots=True)
class SceneMatch:
    tempo: float
    offset_ms: float
    differences: list[Difference] = field(default_factory=list)
    other_speed: list[Line] = field(default_factory=list)   # parts one speed can't correct
    matched: float = 0.0                                     # share of the looked up places that were found

    def cuts(self) -> list[dict[str, float]]:
        """The differences as ``SyncSettings.cuts``."""
        return [{"src": round(d.dub_s, 4), "gap_ms": float(round(d.gap_s * 1000))} for d in self.differences]


# ---------------------------------------------------------------- pictures
def read_pictures(ffmpeg: str, path: str, on_seconds: Callable[[float], None] = lambda s: None,
                  cancelled: Callable[[], bool] = lambda: False, gpu: bool = False,
                  start: float = 0.0) -> np.ndarray:
    """(n, _H, _W) grey pictures; picture k is what the file shows at k / FPS seconds. ``start``: see
    ``codecs.lost_start``."""
    size = _W * _H
    data = bytearray()

    def add(chunk: bytes) -> None:
        data.extend(chunk)
        on_seconds(len(data) / size / FPS)

    run_streaming(_command(ffmpeg, path, gpu, ("-itsoffset", f"{start:.6f}")), add, cancelled)
    n = len(data) // size
    return np.frombuffer(data, np.uint8, n * size).reshape(n, _H, _W)


def _command(ffmpeg: str, path: str, gpu: bool = False, part: tuple[str, ...] = ()) -> list[str]:
    way, fetch = _gpu_way(ffmpeg, path) if gpu else ([], "")
    # the loop filter only smooths details that are far too small to see here: 20% faster without it
    return [ffmpeg, "-hide_banner", "-v", "error", *way,
            "-skip_loop_filter", "all", *part, "-i", path, "-map", "0:V:0", "-an", "-sn", "-dn",
            "-vf", f"fps={FPS}:start_time=0,{fetch}scale={_W}:{_H}:flags=area,format=gray", "-f", "rawvideo", "-"]


@lru_cache(maxsize=4)
def _gpu_way(ffmpeg: str, path: str) -> tuple[list[str], str]:
    """(options, filter) to read on the graphics card. Copying the pictures from it takes longest, so on Windows only
    those that are compared are copied: twice as fast in 4K."""
    if sys.platform != "win32":
        return ["-hwaccel", "auto"], ""
    about = run([ffmpeg, "-hide_banner", "-i", path], check=False).stderr
    layout = "p010" if re.search(r"Video: .*\byuv420p10", about) else "nv12"        # as the card keeps 10 and 8 bit
    return ["-hwaccel", "d3d11va", "-hwaccel_output_format", "d3d11"], f"hwdownload,format={layout},"


def gpu_is_faster(ffmpeg: str, path: str, duration: float, cancelled: Callable[[], bool] = lambda: False) -> bool:
    """Read a little from the middle of the video both ways. Which one is faster depends on the computer and on the
    codec: an Apple M4 reads HEVC faster on the graphics card, but H.264 7 times slower."""
    if duration < _TRY_FROM_S:
        return False
    part = ("-ss", f"{duration / 2:.0f}", "-t", str(_TRY_S))
    took = []
    try:
        for gpu in (False, False, True):            # the first time only brings the file into memory
            start = time.monotonic()
            run_streaming(_command(ffmpeg, path, gpu, part), lambda chunk: None, cancelled)
            took.append(time.monotonic() - start)
    except FFmpegError as exc:
        if cancelled() or str(exc) == "stopped":
            raise
        return False                                # the graphics card can't read it
    log.info("Reading %d s takes %.1f s on the processor, %.1f s on the graphics card", _TRY_S, *took[1:])
    return took[2] < took[1]


def _picture_area(pictures: np.ndarray) -> tuple[slice, slice]:
    """Rows and columns inside the black bars (4:3 inside 16:9, or letterbox)."""
    bright = np.percentile(pictures[::7], 98, axis=0) if len(pictures) else np.zeros((_H, _W))
    out = []
    for level, size in ((bright.max(axis=1), _H), (bright.max(axis=0), _W)):
        used = np.nonzero(level > 40)[0]
        a, b = (int(used[0]), int(used[-1]) + 1) if len(used) else (0, size)
        out.append(slice(a, b) if b - a >= size // 2 else slice(0, size))
    return out[0], out[1]


def features(pictures: np.ndarray) -> np.ndarray:
    """One row per picture; the dot product of two rows is their similarity (about 1 = the same picture).

    Brightness and contrast don't count. Black or flat pictures come out near 0: they look like any other.
    """
    rows, cols = _picture_area(pictures)
    parts = [_features(pictures[i:i + _AT_ONCE, rows, cols]) for i in range(0, max(1, len(pictures)), _AT_ONCE)]
    return np.concatenate(parts)


def _features(pictures: np.ndarray) -> np.ndarray:
    x = pictures.astype(np.float32)
    # leave out the edges: overscan, channel logos and slightly different crops
    x = _resample(_resample(x, 1, _FH), 2, _FW).reshape(len(x), _FH * _FW)
    x -= x.mean(axis=1, keepdims=True)
    return x / (np.linalg.norm(x, axis=1, keepdims=True) + 15.0)


def _resample(x: np.ndarray, axis: int, n: int, edge: float = 0.08) -> np.ndarray:
    size = x.shape[axis]
    at = np.linspace(edge * size, (1 - edge) * size - 1, n)
    i = np.minimum(at.astype(int), size - 2)
    f = (at - i).astype(np.float32).reshape([-1 if a == axis else 1 for a in range(x.ndim)])
    return np.take(x, i, axis) * (1 - f) + np.take(x, i + 1, axis) * f


# ---------------------------------------------------------------- anchors
def find_anchors(video: np.ndarray, dub: np.ndarray, on_progress: Callable[[float], None] = lambda f: None,
                 cancelled: Callable[[], bool] = lambda: False) -> tuple[np.ndarray, int]:
    """([(video second, dub second)], places looked up): where the dub shows what the video shows."""
    every = 4                                            # pictures of the window that are compared
    picks = np.arange(0, int(WINDOW_S * FPS), every)
    span = int(picks[-1]) + 1
    n = len(dub) - span + 1
    starts = np.arange(0, len(video) - span + 1, int(STEP_S * FPS))
    if n < 1 or not len(starts):
        return np.empty((0, 2)), 0
    options = []                                         # per place: [(dub second, score)]
    for i in range(0, len(starts), _PLACES_AT_ONCE):
        if cancelled():
            return np.empty((0, 2)), 0
        block = starts[i:i + _PLACES_AT_ONCE]
        # neighbouring places share pictures: each is compared with the dub once
        sim = video[block[0]:block[-1] + span:every] @ dub.T
        for s in block:
            first = (s - block[0]) // every
            score = np.zeros(n, np.float32)
            for j, p in enumerate(picks):
                score += sim[first + j, p:p + n]
            options.append(_peaks(score / len(picks)))
        on_progress(len(options) / len(starts))
    middle = (span - 1) / 2 / FPS                        # with another speed only the middle fits exactly
    path = _best_path(starts / FPS, options)
    return np.array([(v + middle, d + middle) for v, d in path]).reshape(-1, 2), len(starts)


def _peaks(score: np.ndarray, count: int = 4) -> list[tuple[float, float]]:
    score = score.copy()
    out = []
    for _ in range(count):
        i = int(score.argmax())
        top = float(score[i])
        if top < MIN_SCORE:
            break
        shift = 0.0
        if 0 < i < len(score) - 1:                       # the peak lies between two pictures
            a, b = float(score[i - 1]), float(score[i + 1])
            bend = a - 2 * top + b
            if a > -1 and b > -1 and bend < -1e-6:
                shift = max(-0.5, min(0.5, 0.5 * (a - b) / bend))
        out.append(((i + shift) / FPS, top))
        score[max(0, i - FPS):i + FPS + 1] = -2.0
    return out


def _sharpen(video: np.ndarray, dub: np.ndarray, anchors: np.ndarray, tempo: float) -> np.ndarray:
    """Measure each anchor again with all the pictures around it, at the right speed: 5 times more exact."""
    out = anchors.copy()
    around = np.arange(-int(WINDOW_S * FPS / 2), int(WINDOW_S * FPS / 2) + 1)
    reach = 3                                            # pictures an anchor may move
    for a in out:
        k = int(a[0] * FPS) + around
        exact = (a[1] + tempo * (k / FPS - a[0])) * FPS
        at = np.round(exact).astype(int)
        ok = (k >= 0) & (k < len(video)) & (at >= reach) & (at < len(dub) - reach)
        if ok.sum() < len(k) // 2:
            continue
        k, at, exact = k[ok], at[ok], exact[ok]
        score = [float(np.einsum("ij,ij->i", video[k], dub[at + s]).mean()) for s in range(-reach, reach + 1)]
        i = int(np.argmax(score))
        if 0 < i < 2 * reach:
            before, top, after = score[i - 1:i + 2]
            # changes of scene make the peak pointed, not round
            shift = 0.5 * (after - before) / max(1e-6, top - min(before, after))
            a[1] += (i - reach + shift + float((at - exact).mean())) / FPS
    return out


def _best_path(times: np.ndarray, options: list[list[tuple[float, float]]]) -> list[tuple[float, float]]:
    """One option per place, so that the dub moves forward with as few jumps as possible. A picture that
    also appears elsewhere (opening titles, a repeated scene) is resolved by its neighbours."""
    jump, back = 0.5, 40                                 # price of a jump; places looked back at
    nodes: list[list[tuple[float, float, int, int]]] = []   # (dub second, total, previous place, option)
    for i, opts in enumerate(options):
        row = []
        for d, score in opts:
            best, pi, pj = 0.0, -1, -1
            for q in range(max(0, i - back), i):
                dv = times[i] - times[q]
                for j, (d0, total, _, _) in enumerate(nodes[q]):
                    if d <= d0:
                        continue
                    smooth = abs((d - d0) - dv) <= MAX_SPEED_DIFF * dv + 0.15
                    t = total - (0.0 if smooth else jump)
                    if t > best:
                        best, pi, pj = t, q, j
            row.append((d, best + score, pi, pj))
        nodes.append(row)
    ends = [(node[1], i, j) for i, row in enumerate(nodes) for j, node in enumerate(row)]
    if not ends:
        return []
    _, i, j = max(ends)
    path = []
    while i >= 0:
        d, _, pi, pj = nodes[i][j]
        path.append((float(times[i]), d))
        i, j = pi, pj
    return path[::-1]


# ---------------------------------------------------------------- lines
def known_tempos() -> list[float]:
    """1 first, then every speed that comes from playing one standard frame rate as another."""
    ratios = {round(a / b, 6) for a in STANDARD_FPS for b in STANDARD_FPS}
    return sorted((r for r in ratios if abs(r - 1) <= MAX_SPEED_DIFF), key=lambda r: abs(r - 1))


def main_tempo(anchors: np.ndarray) -> float:
    """The speed most of the dub has; the exact standard one if it is that."""
    slopes = []
    for apart in (8, 15, 30):
        if len(anchors) > apart:
            d = anchors[apart:] - anchors[:-apart]
            slopes.append(d[:, 1] / d[:, 0])
    if not slopes:
        return 1.0
    s = np.concatenate(slopes)
    s = s[np.abs(s - 1) <= MAX_SPEED_DIFF]
    if not len(s):
        return 1.0
    grid = np.arange(1 - MAX_SPEED_DIFF, 1 + MAX_SPEED_DIFF, 0.0005)
    votes = (np.abs(s[None, :] - grid[:, None]) < 0.002).sum(axis=1)
    rough = float(grid[votes == votes.max()].mean())
    # measure it on all the stretches without a jump together: 23.976 and 24 are only 0.1% apart
    longest = 0.0
    for tolerance in (0.35, TOLERANCE_S):
        x, y = [], []
        for ln in fit_lines(anchors, [rough], tolerance):
            part = anchors[(anchors[:, 0] >= ln.first) & (anchors[:, 0] <= ln.last)]
            part = part[np.abs(part[:, 1] - rough * part[:, 0] - ln.start) <= tolerance]
            if len(part) >= 8:
                x.append(part[:, 0] - part[:, 0].mean())
                y.append(part[:, 1] - part[:, 1].mean())
        if x:
            xs, ys = np.concatenate(x), np.concatenate(y)
            rough = float((xs * ys).sum() / (xs * xs).sum())
            longest = max(float(np.ptp(part)) for part in x)
    log.debug("Measured tempo %.5f", rough)
    if abs(rough - 1) * longest < 0.06:                  # too short to tell from no change at all
        return 1.0
    near = min(known_tempos(), key=lambda t: abs(t - rough))
    return near if abs(near - rough) < 0.0015 else rough


def _exact_tempo(anchors: np.ndarray, tempo: float) -> float:
    """The speed that sharpened anchors show: the standard one, unless they would drift away from it."""
    apart = max(10, len(anchors) // 10)                  # few of the pairs have a jump between them
    d = anchors[apart:] - anchors[:-apart]
    s = d[:, 1] / d[:, 0]
    s = s[np.abs(s - tempo) < 0.002]
    if len(s) < max(10, len(anchors) // 3):
        return tempo
    exact = float(np.median(s))
    near = min(known_tempos(), key=lambda t: abs(t - exact))
    return near if abs(near - exact) * np.ptp(anchors[:, 0]) < 0.15 else exact


def fit_lines(anchors: np.ndarray, tempos: list[float], tolerance: float = TOLERANCE_S) -> list[Line]:
    """Split the anchors into straight lines, each with one of ``tempos`` (earlier ones are preferred)."""
    out: list[Line] = []
    i = 0
    while i + MIN_ANCHORS <= len(anchors):
        best, best_len, best_last = None, 0, 0
        for tempo in tempos:
            rest = anchors[i:, 1] - tempo * anchors[i:, 0]
            start = float(np.median(rest[:MIN_ANCHORS]))
            kept, last, missed = [], -1, 0
            for j, r in enumerate(rest):
                if abs(r - start) <= tolerance:
                    kept.append(r)
                    last, missed = j, 0
                    start = float(np.median(kept[-60:]))
                else:
                    missed += 1
                    if missed > 2:
                        break
            if len(kept) >= MIN_ANCHORS and len(kept) > best_len + (3 if best else 0):
                best = Line(float(anchors[i, 0]), float(anchors[i + last, 0]), tempo, float(np.median(kept)))
                best_len, best_last = len(kept), last
        if best is None:
            i += 1
        else:
            out.append(best)
            i += best_last + 1
    return out


def _join(lines: list[Line]) -> list[Line]:
    """Neighbours on the same line (split by a few wrong anchors) become one."""
    out: list[Line] = []
    for ln in lines:
        p = out[-1] if out else None
        if p and p.tempo == ln.tempo and abs(p.start - ln.start) < MIN_DIFF_S * ln.tempo:
            wp, wl = p.last - p.first + 1, ln.last - ln.first + 1
            out[-1] = Line(p.first, ln.last, p.tempo, (p.start * wp + ln.start * wl) / (wp + wl))
        else:
            out.append(ln)
    return out


def _split(line: Line, anchors: np.ndarray) -> list[Line]:
    """Divide the line where the dub moves by a little and stays there: too little to see at one anchor."""
    n = len(anchors)
    if not n:
        return [line]
    rest = anchors[:, 1] - line.tempo * anchors[:, 0]
    whole = [Line(line.first, line.last, line.tempo, float(rest.mean()))]
    if n < 2 * STEP_ANCHORS:
        return whole
    k = np.arange(STEP_ANCHORS, n - STEP_ANCHORS + 1)       # anchors before the step
    before = np.cumsum(rest)[k - 1] / k
    after = (rest.sum() - before * k) / (n - k)
    sure = np.abs(after - before) * np.sqrt(k * (n - k) / n)
    best = int(sure.argmax())
    i, size = int(k[best]), abs(after[best] - before[best])
    noise = np.sqrt(np.mean(np.r_[rest[:i] - before[best], rest[i:] - after[best]] ** 2))
    if size < MIN_STEP_S * line.tempo or sure[best] < 7 * noise:
        return whole
    return (_split(Line(line.first, float(anchors[i - 1, 0]), line.tempo, 0.0), anchors[:i])
            + _split(Line(float(anchors[i, 0]), line.last, line.tempo, 0.0), anchors[i:]))


def _split_all(lines: list[Line], anchors: np.ndarray, other: list[Line]) -> list[Line]:
    for ln in other:                                     # the anchors of another speed are on none of the lines
        anchors = anchors[(anchors[:, 0] < ln.first) | (anchors[:, 0] > ln.last)]
    out = []
    for ln in lines:
        near = np.abs(anchors[:, 1] - ln.dub_at(anchors[:, 0])) < MIN_DIFF_S
        out += _split(ln, anchors[near & (anchors[:, 0] >= ln.first) & (anchors[:, 0] <= ln.last)])
    return out


# ---------------------------------------------------------------- the exact place of a jump
def _similar(video: np.ndarray, dub: np.ndarray, line: Line, dub_delay: float, k: np.ndarray) -> np.ndarray:
    """How well each video picture ``k`` fits the dub on ``line`` (the best of 3 neighbouring pictures)."""
    at = np.round((line.dub_at(k / FPS) + dub_delay) * FPS).astype(int)
    out = np.full(len(k), -1.0, np.float32)
    for shift in (-1, 0, 1):
        i = at + shift
        ok = (i >= 0) & (i < len(dub))
        out[ok] = np.maximum(out[ok], np.einsum("ij,ij->i", video[k[ok]], dub[i[ok]]))
    return np.where(out < -0.99, 0.0, out)


def _find_jump(video: np.ndarray, dub: np.ndarray, a: Line, b: Line, dub_delay: float) -> Difference:
    gap = (a.start - b.start) / b.tempo                  # + the video has more, - the dub has more
    extra = max(0, int(round(gap * FPS)))
    k0 = max(0, int((a.last - WINDOW_S) * FPS))
    k1 = min(len(video), int((b.first + WINDOW_S) * FPS) + 1)
    k = np.arange(k0, max(k1, k0 + 1))
    k = k[k < len(video)]
    before = np.concatenate([[0], np.cumsum(_similar(video, dub, a, dub_delay, k))])
    after = np.concatenate([[0], np.cumsum(_similar(video, dub, b, dub_delay, k))])
    cut = np.arange(max(1, len(k) + 1 - extra))
    # line a up to the cut, then (after the video's extra scene) line b to the end
    total = before[cut] + after[-1] - after[np.minimum(cut + extra, len(k))]
    v = (k0 + int(total.argmax())) / FPS
    return Difference(v, a.dub_at(v), gap)


# ---------------------------------------------------------------- everything together
def match_features(video: np.ndarray, dub: np.ndarray, dub_delay: float = 0.0,
                   on_progress: Callable[[float], None] = lambda f: None,
                   cancelled: Callable[[], bool] = lambda: False) -> SceneMatch:
    """Compare the ``features`` of the two. ``dub_delay``: seconds the dub's sound starts after its file does;
    the dub's time starts at its first sample, as in the export."""
    anchors, places = find_anchors(video, dub, on_progress, cancelled)
    if len(anchors) < max(MIN_ANCHORS, 0.15 * places):
        raise NoMatch("the two videos don't show the same pictures")
    tempo = main_tempo(anchors)
    anchors = _sharpen(video, dub, anchors, tempo)
    tempo = _exact_tempo(anchors, tempo)
    anchors[:, 1] -= dub_delay
    lines = _join(fit_lines(anchors, [tempo] + [t for t in known_tempos() if abs(t - tempo) > 0.005]))
    main = [ln for ln in lines if ln.tempo == tempo]
    if not main:
        raise NoMatch("the two videos don't show the same pictures")
    other = [ln for ln in lines if ln.tempo != tempo]
    # a part with another speed can only be right at one point: its middle
    flat = _join([ln if ln.tempo == tempo else _at_tempo(ln, tempo) for ln in lines])
    flat = _split_all(flat, anchors, other)
    diffs = [_find_jump(video, dub, a, b, dub_delay) for a, b in zip(flat, flat[1:])]
    diffs = [d for d in diffs if d.dub_s > 0]
    result = SceneMatch(tempo, -flat[0].start / tempo * 1000.0, diffs, other, len(anchors) / max(1, places))
    log.info("Scenes: tempo %.5f, offset %.0f ms, %d difference(s), %d part(s) with another speed, %.0f%% found",
             tempo, result.offset_ms, len(diffs), len(other), result.matched * 100)
    return result


def _at_tempo(line: Line, tempo: float) -> Line:
    middle = (line.first + line.last) / 2
    return Line(line.first, line.last, tempo, line.dub_at(middle) - tempo * middle)


def fps_pair(tempo: float, video_fps: float) -> tuple[float, float] | None:
    """(video fps, dub fps) whose correction is ``tempo``, with the video's own fps if possible.

    None when it is no standard conversion (or no change at all): then it is a plain speed.
    """
    if abs(tempo - 1) < 1e-4:
        return None
    pairs = [(v, d) for v in sorted(STANDARD_FPS, key=lambda v: abs(v - video_fps))
             for d in STANDARD_FPS if abs(v / d - tempo) < 1e-4]
    return pairs[0] if pairs else None


def compare_scenes(ffmpeg: str, video_path: str, dub_path: str, video_s: float, dub_s: float,
                   dub_delay: float = 0.0, on_progress: Callable[[float], None] = lambda f: None,
                   cancelled: Callable[[], bool] = lambda: False, reader: str = "auto",
                   on_reader: Callable[[str], None] = lambda name: None,
                   starts: tuple[float, float] = (0.0, 0.0)) -> SceneMatch:
    """Read both videos and compare them; ``on_progress`` gets 0..1. ``reader``: one of ``READERS``; ``on_reader`` gets
    the one that reads now ("auto": it is being chosen). ``starts``: ``codecs.lost_start`` of each."""
    total = max(1.0, video_s + dub_s)
    reading = 0.9                                        # share of the time spent on reading

    def read(path: str, seconds: float, before: float, start: float) -> np.ndarray:
        def pictures(gpu: bool) -> np.ndarray:
            on_reader("gpu" if gpu else "cpu")
            return features(read_pictures(ffmpeg, path, lambda s: on_progress(min(1.0, (before + s) / total) * reading),
                                          cancelled, gpu, start))
        on_reader(reader)
        if reader == "cpu" or reader == "auto" and not gpu_is_faster(ffmpeg, path, seconds, cancelled):
            return pictures(False)
        try:
            return pictures(True)
        except FFmpegError as exc:
            if cancelled() or str(exc) == "stopped":
                raise
            log.info("Reading on the processor instead: %s", exc)
            return pictures(False)
    v = read(video_path, video_s, 0.0, starts[0])
    d = read(dub_path, dub_s, video_s, starts[1])
    return match_features(v, d, dub_delay, lambda f: on_progress(reading + f * (1 - reading)), cancelled)
