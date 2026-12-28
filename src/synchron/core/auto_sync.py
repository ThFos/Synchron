"""Uses the sound (``sound_match``) and, where it isn't enough, the pictures (``scene_match``).

The sound is more exact, but some parts have no shared music or effects, and an old dub may have hardly any. The
pictures cost more time, so they are read only when such a part needs them.
"""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace

from synchron.core.scene_match import Difference, NoMatch, SceneMatch

_SILENT_S = 120.0             # a part without clear sound may be this long if the offset is the same after it,
_SILENT_JUMP_S = 15.0         # and this long if it isn't: then the place of the cut isn't certain
_AROUND_S = 8.0               # a cut may be this far outside its part: so long is what is compared at each second
MIN_SOUND = 0.3               # with less of the film clear, only the pictures count
_SAME_S = 0.15                # how far apart the two may find the offset after a part


def _cuts_in(match: SceneMatch, a: float, b: float) -> list[Difference]:
    return [d for d in match.differences if a - _AROUND_S <= d.video_s <= b + _AROUND_S]


def unsure_parts(sound: SceneMatch, seconds: float) -> list[tuple[float, float]]:
    """The parts of the video, ``seconds`` long, where the sound isn't enough."""
    edges = [0.0, *sound.heard, max(seconds, sound.heard[-1])]
    out = []
    for a, b in zip(edges, edges[1:]):
        cuts = _cuts_in(sound, a, b)
        silent = b - a - sum(max(0.0, d.gap_s) for d in cuts)   # the dub can't be heard in what only the video has
        if silent > (_SILENT_JUMP_S if cuts else _SILENT_S):
            out.append((a, b))
    return out


def combine(sound: SceneMatch | None, scenes: SceneMatch | None, seconds: float) -> SceneMatch:
    """The sound's result, with the differences that the pictures show in its unsure parts. One of them may be None."""
    if scenes is None:
        if sound is None:
            raise NoMatch("neither the sound nor the pictures match")
        return replace(sound, by_scenes=0.0)
    parts = unsure_parts(sound, seconds) if sound else [(0.0, seconds)]
    share = sum(b - a for a, b in parts) / max(1.0, seconds)
    if share > 1 - MIN_SOUND:
        return replace(scenes, by_scenes=1.0)
    if abs(scenes.tempo - sound.tempo) * seconds > 1.0:         # they don't agree: the one that found more
        return replace(scenes, by_scenes=1.0) if share > 0.5 else replace(sound, by_scenes=0.0)
    cuts, offset, used = list(sound.differences), sound.offset_ms / 1000, 0.0
    for a, b in parts:
        seen, heard = _cuts_in(scenes, a, b), [d for d in _cuts_in(sound, a, b) if d in cuts]
        total = sum(d.gap_s for d in seen)
        if a == 0:                                              # the sound knows only the offset after it
            offset -= total
        elif b < seconds:
            missing = sum(d.gap_s for d in heard) - total
            if abs(missing) > _SAME_S:
                continue                                        # the pictures missed something: keep the sound's
            if seen:                                            # the sound knows the exact sum
                most = max(seen, key=lambda d: abs(d.gap_s))
                seen = [replace(d, gap_s=d.gap_s + missing) if d is most else d for d in seen]
            else:
                seen = heard
        cuts = [d for d in cuts if d not in heard] + seen
        used += b - a
    cuts.sort(key=lambda d: d.video_s)
    out, now = [], offset
    for d in cuts:
        dub_s = sound.tempo * (d.video_s - now)
        now += d.gap_s
        if dub_s > 0:
            out.append(Difference(d.video_s, dub_s, d.gap_s))
        else:                                                   # before the dub begins: only a later start
            offset = now
    return replace(sound, offset_ms=offset * 1000, differences=out,
                   other_speed=[ln for ln in scenes.other_speed if any(ln.first < b and ln.last > a for a, b in parts)],
                   by_scenes=used / max(1.0, seconds))


def compare_both(sound: Callable[[], SceneMatch] | None, scenes: Callable[[], SceneMatch] | None, video_s: float,
                 dub_s: float) -> SceneMatch:
    """``sound`` and ``scenes`` do the two comparisons; None if the files have no sound or no pictures for it."""
    def result(compare: Callable[[], SceneMatch] | None) -> SceneMatch | None:
        try:
            return compare() if compare else None
        except NoMatch:
            return None
    heard = result(sound)
    seconds = min(video_s, dub_s / heard.tempo + heard.offset_ms / 1000) if heard else video_s
    enough = heard and not unsure_parts(heard, seconds)
    return combine(heard, None if enough else result(scenes), seconds)
