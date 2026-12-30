"""Finds the dub's speed, offset and cuts by comparing its sound with the video's, whatever the languages are.

The voices differ, but the music and the effects are usually the same. What is compared is not how they sound, only
when the level changes in each of ``BANDS`` bands: that stays the same in an old, dull or noisy dub.

1. Every ``STEP_S`` seconds a piece of the video is looked up in the whole dub, at each speed a dub can have.
2. As in ``scene_match``, these places form straight lines: dub = tempo * video + start.
3. Near the lines the offset is measured again every second, to about 2 ms. Where it changes there is a cut.
"""
from __future__ import annotations

import logging
from collections.abc import Callable

import numpy as np

from synchron.core.audio_processor import decode_samples
from synchron.core.scene_match import (Difference, Line, NoMatch, SceneMatch, _best_path, _join, _peaks,
                                       fit_lines, known_tempos, main_tempo)

log = logging.getLogger(__name__)

RATE = 8000                   # samples per second
HZ = 200                      # levels per second
BANDS = 16
_FFT = 512
_COARSE = 4                   # so many levels become one to look up a place in the whole dub
STEP_S = 4.0                  # distance between the places looked up
WINDOW_S = 15.0               # how much video is looked up at each place
_CLEAR = 20.0                 # a peak this much over the noise is certain; below 0.35 of it a place isn't found
_BLOCK = 1 << 14
_NEAR_S = 0.5                 # how far from its line the offset is measured
_NEAR_WINDOW_S = 8
_NEAR_CLEAR = 8.0
MIN_JUMP_S = 0.04             # a smaller change of the offset is left alone: one picture
_SAME_FIT_S = 0.3             # a cut fits as well as the best one if it loses no more than so many seconds of sound
_QUIETEST = 20                # % of these places that are quiet enough: the end of a sound that fades isn't
_MIN_PLACES = 4               # seconds in a row with the same offset


def levels(samples: np.ndarray) -> np.ndarray:
    """(n, BANDS) loudness; row k is the sound around k / HZ seconds."""
    hop, window = RATE // HZ, np.hanning(_FFT).astype(np.float32)
    x = np.pad(samples.astype(np.float32), _FFT // 2)
    edges = np.geomspace(60, 3900, BANDS + 1) * _FFT / RATE
    bins = np.maximum(np.diff(np.ceil(edges).astype(int)), 1)
    first = np.ceil(edges[:-1]).astype(int)
    pieces = np.lib.stride_tricks.sliding_window_view(x, _FFT)[::hop]
    out = np.empty((len(pieces), BANDS), np.float32)
    for i in range(0, len(pieces), 4000):
        power = np.abs(np.fft.rfft(pieces[i:i + 4000] * window)) ** 2
        for b in range(BANDS):
            out[i:i + 4000, b] = power[:, first[b]:first[b] + bins[b]].mean(axis=1)
    return np.log(out + 0.3 * np.percentile(out, 20, axis=0) + 1e-3)


def _changes(level: np.ndarray) -> np.ndarray:
    """How the level changes at each moment. The root keeps one loud effect from deciding alone."""
    d = np.zeros_like(level)
    d[2:-2] = level[4:] + level[3:-1] - level[:-4] - level[1:-3]
    return np.sign(d) * np.sqrt(np.abs(d))


def _read_at(rows: np.ndarray, at: np.ndarray) -> np.ndarray:
    """``rows`` at the places ``at``, which lie between them; 0 outside."""
    i = np.clip(at.astype(int), 0, len(rows) - 2)
    f = (at - i).astype(np.float32)[:, None]
    return np.where(((at >= 0) & (at <= len(rows) - 1))[:, None], rows[i] * (1 - f) + rows[i + 1] * f, 0)


class _Dub:
    """The dub at one speed, ready for looking up many places."""

    def __init__(self, changes: np.ndarray, tempo: float, window: int):
        d = _read_at(changes, np.arange(int(len(changes) / tempo)) * tempo)
        self._hop, self._n = _BLOCK - window, len(d) - window
        blocks = [d[i:i + _BLOCK].T for i in range(0, max(1, self._n), self._hop)]
        self._spectra = np.stack([np.fft.rfft(b, _BLOCK) for b in blocks]).astype(np.complex64)
        self._size = _window_size(d, window)[:self._n]

    def score(self, piece: np.ndarray) -> np.ndarray:
        """How well ``piece`` fits at each place, 1 = certain."""
        spectrum = np.conj(np.fft.rfft(piece.T, _BLOCK)).astype(np.complex64)
        fit = np.fft.irfft(np.einsum("ijk,jk->ik", self._spectra, spectrum), _BLOCK)[:, :self._hop].ravel()[:self._n]
        fit = fit / self._size
        return fit / (1.4826 * np.median(np.abs(fit)) * _CLEAR + 1e-9)


def _window_size(changes: np.ndarray, window: int) -> np.ndarray:
    total = np.concatenate([[0], np.cumsum((changes ** 2).sum(axis=1), dtype=np.float64)])
    return np.sqrt(total[window:] - total[:-window] + 1e-3 * window)


def _find_places(video: np.ndarray, dub: np.ndarray, on_progress: Callable[[float], None],
                 cancelled: Callable[[], bool]) -> tuple[np.ndarray, int]:
    """([(video second, dub second)], places looked up)"""
    hz = HZ // _COARSE
    v, d = (_changes(x[:len(x) // _COARSE * _COARSE].reshape(-1, _COARSE, BANDS).mean(axis=1)) for x in (video, dub))
    window = int(WINDOW_S * hz)
    starts = np.arange(0, len(v) - window, int(STEP_S * hz))
    if len(starts) < 2 or len(d) < 2 * window:
        return np.empty((0, 2)), 0
    some = starts[::max(1, len(starts) // 30)]
    fits, best = [], None
    for tempo in known_tempos():
        if cancelled():
            return np.empty((0, 2)), 0
        there = _Dub(d, tempo, window)
        fits.append(np.mean([min(1.0, there.score(v[s:s + window]).max()) for s in some]))
        if fits[-1] == max(fits):
            best, speed = there, tempo
        on_progress(len(fits) / len(known_tempos()) * 0.5)
    options = []
    for s in starts:
        if cancelled():
            return np.empty((0, 2)), 0
        found = _peaks(best.score(v[s:s + window]), fps=hz)
        options.append([(at * speed, min(1.0, score)) for at, score in found])
        on_progress(0.5 + len(options) / len(starts) * 0.5)
    middle = WINDOW_S / 2
    path = _best_path(starts / hz, options)
    return np.array([(t + middle, at + middle * speed) for t, at in path]).reshape(-1, 2), len(starts)


def _speed(places: np.ndarray, apart: int, about: float) -> float:
    """The speed between most places that are ``apart`` in the list: cuts don't change it. The standard one, unless the
    dub would drift away from it. ``about``: a speed close to it, so that the pairs with a cut between them don't count:
    in a short film they can be most of them."""
    d = places[apart:, :2] - places[:-apart, :2]
    slopes = d[:, 1] / d[:, 0]
    slopes = slopes[np.abs(slopes - about) < 0.002]
    speed = float(np.median(slopes)) if len(slopes) else about
    near = min(known_tempos(), key=lambda t: abs(t - speed))
    return near if abs(near - speed) * np.ptp(places[:, 0]) < MIN_JUMP_S else speed


def _measure(video: np.ndarray, dub: np.ndarray, line: Line) -> np.ndarray:
    """[(video second, dub second, how clear)] every second along ``line`` and a little past its ends."""
    reach, window = int(_NEAR_S * HZ), _NEAR_WINDOW_S * HZ
    k = np.arange(max(0, int((line.first - 30) * HZ)), min(len(video), int((line.last + 30) * HZ)))
    v = video[k]
    d = _read_at(dub, line.dub_at(np.arange(k[0] - reach, k[-1] + reach + 1) / HZ) * HZ)
    at = np.arange(0, len(k) - window, HZ)
    fit = np.empty((2 * reach + 1, len(at)))
    for shift in range(2 * reach + 1):
        total = np.concatenate([[0], np.cumsum(np.einsum("ij,ij->i", v, d[shift:shift + len(k)]), dtype=np.float64)])
        fit[shift] = total[at + window] - total[at]
    size = _window_size(d, window)
    fit /= np.stack([size[at + shift] for shift in range(2 * reach + 1)])
    best = fit.argmax(axis=0)
    noise = 1.4826 * np.median(np.abs(fit - np.median(fit, axis=0)), axis=0) + 1e-9
    i, col = np.clip(best, 1, 2 * reach - 1), np.arange(len(at))
    a, b, c = fit[i - 1, col], fit[i, col], fit[i + 1, col]
    between = np.clip(0.5 * (a - c) / np.minimum(a - 2 * b + c, -1e-9), -0.5, 0.5)
    seconds = (k[0] + at + window / 2) / HZ
    return np.stack([seconds, line.dub_at(seconds + (i + between - reach) / HZ), fit[best, col] / noise], axis=1)


def _pieces(places: np.ndarray, tempo: float) -> list[Line]:
    """Split the measured places where their offset changes."""
    out: list[list[np.ndarray]] = []
    for p in np.stack([places[:, 0], places[:, 1] - tempo * places[:, 0]], axis=1):
        if out and abs(np.median([q[1] for q in out[-1][-9:]]) - p[1]) < MIN_JUMP_S * tempo:
            out[-1].append(p)
        else:
            out.append([p])
    joined: list[np.ndarray] = []
    for piece in (np.array(p) for p in out if len(p) >= _MIN_PLACES):
        if joined and abs(np.median(joined[-1][:, 1]) - np.median(piece[:, 1])) < MIN_JUMP_S * tempo:
            joined[-1] = np.concatenate([joined[-1], piece])
        else:
            joined.append(piece)
    return [Line(p[0, 0], p[-1, 0], tempo, float(np.median(p[:, 1]))) for p in joined]


def _find_cut(video: np.ndarray, dub: np.ndarray, loud: np.ndarray, a: Line, b: Line) -> Difference:
    """Where the dub leaves line ``a`` for ``b``: the place after which ``b`` fits better. In a silence many places fit
    as well: the quietest of the dub near the first quiet one (``loud``: its level), so that no sound is cut in two."""
    gap = (a.start - b.start) / b.tempo                  # + the video has more, - the dub has more
    extra = max(0, round(gap * HZ))
    k = np.arange(max(0, int((a.last - _NEAR_WINDOW_S) * HZ)), min(len(video), int((b.first + _NEAR_WINDOW_S) * HZ)))
    before, after = (np.concatenate([[0], np.cumsum(np.einsum(
        "ij,ij->i", video[k], _read_at(dub, line.dub_at(k / HZ) * HZ)))]) for line in (a, b))
    cut = np.arange(max(1, len(k) + 1 - extra))
    total = before[cut] + after[-1] - after[np.minimum(cut + extra, len(k))]
    best = int(total.argmax())
    cut = cut[total >= total[best] - abs(total[best]) * _SAME_FIT_S * HZ / len(k)]       # below 0 if nothing fits
    left, right = a.dub_at((k[0] + cut) / HZ), b.dub_at((k[0] + cut + extra) / HZ)      # the dub's two ends there
    level = np.maximum(*(loud[np.clip((end * HZ).astype(int), 0, len(loud) - 1)] for end in (left, right)))
    quiet = cut[level <= np.percentile(level, _QUIETEST)]
    near = np.abs(cut - quiet[np.abs(quiet - best).argmin()]) <= HZ          # 1 s
    v = (k[0] + int(cut[near][level[near].argmin()])) / HZ
    return Difference(v, a.dub_at(v), gap)


def match_levels(video: np.ndarray, dub: np.ndarray, on_progress: Callable[[float], None] = lambda f: None,
                 cancelled: Callable[[], bool] = lambda: False) -> SceneMatch:
    """Compare the ``levels`` of the two."""
    found, looked_up = _find_places(video, dub, on_progress, cancelled)
    if len(found) < max(8, 0.15 * looked_up):
        raise NoMatch("the two don't share the same music and effects")
    tempo = _speed(found, min(15, len(found) // 2), main_tempo(found))
    rough = _join(fit_lines(found, [tempo]))
    v, d = _changes(video), _changes(dub)
    clear: dict[float, np.ndarray] = {}
    for line in rough:
        for p in _measure(v, d, line):
            if p[2] > _NEAR_CLEAR and (p[0] not in clear or p[2] > clear[p[0]][2]):
                clear[p[0]] = p
    places = np.array([clear[t] for t in sorted(clear)]).reshape(-1, 3)
    if len(places) >= 2 * _MIN_PLACES:
        tempo = _speed(places, min(60, len(places) // 2), tempo)
    lines = _pieces(places, tempo)
    if not lines:
        raise NoMatch("the two don't share the same music and effects")
    power = np.exp(dub)
    power = (power - power.min(axis=0)).sum(axis=1)     # without what ``levels`` adds: a very quiet sound counts too
    loud = np.convolve(power, np.full(HZ // 10, 10 / HZ), "same")
    cuts = [_find_cut(v, d, loud, a, b) for a, b in zip(lines, lines[1:])]
    result = SceneMatch(tempo, -lines[0].start / tempo * 1000.0, [c for c in cuts if c.dub_s > 0],
                        matched=len(found) / looked_up, heard=places[:, 0].tolist())
    log.info("Sound: tempo %.5f, offset %.0f ms, %d difference(s), %.0f%% found", tempo, result.offset_ms,
             len(result.differences), result.matched * 100)
    return result


def compare_sound(ffmpeg: str, video_path: str, dub_path: str, video_s: float, dub_s: float,
                  video_track: int | None, dub_track: int, video_start: float = 0.0,
                  on_progress: Callable[[float], None] = lambda f: None,
                  cancelled: Callable[[], bool] = lambda: False) -> SceneMatch:
    """Read both sounds and compare them; ``on_progress`` gets 0..1. ``video_start``: ``codecs.lost_start``."""
    total = 2 * max(1.0, video_s + dub_s)                # reading is about half of the work

    def read(path: str, before: float, **kw) -> np.ndarray:
        return levels(decode_samples(ffmpeg, path, RATE, cancelled=cancelled,
                                     on_seconds=lambda s: on_progress(min(0.5, (before + s) / total)), **kw))
    video = read(video_path, 0.0, track=video_track, on_video_time=True, start=video_start)
    dub = read(dub_path, video_s, track=dub_track)       # its time starts at its first sample, as in the export
    return match_levels(video, dub, lambda f: on_progress(0.5 + f / 2), cancelled)
