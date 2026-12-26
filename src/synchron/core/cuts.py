"""Cuts split the dub into parts that can be moved on their own.

A cut is ``{"src": seconds in the dub file, "gap_ms": milliseconds of video time}``: a new part starts at ``src``,
and it and everything after it play ``gap_ms`` later (or earlier) than right after the part before. With
``"muted": True`` the part is silent and the others stay where they are; the first part, which starts at no cut,
is silenced by one at 0.

Where a part reaches over the next one, the earlier part is heard and the beginning of the later one is not.
The export, the preview and the waveform all take the parts from :func:`place_parts`.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

MIN_HEARD = 0.05        # s: at least this much of a part stays heard when it or another one is moved


@dataclass(frozen=True, slots=True)
class Part:
    """A piece of the dub between two cuts. Times are seconds of the dub file, before any change of speed."""
    index: int          # 0: before the first cut
    src: float          # its beginning and end in the file; the end is infinite if the duration isn't known
    end: float
    start: float        # where its beginning is in the cut dub
    gap: float          # how far it is from the end of the part before; less than 0: it starts earlier
    hidden: float       # how much of its beginning is under an earlier part
    muted: bool

    @property
    def length(self) -> float:
        return self.end - self.src

    @property
    def stop(self) -> float:
        return self.start + self.length

    @property
    def heard(self) -> bool:
        return not self.muted and self.length - self.hidden > 1e-4


def clean_cuts(cuts, dub_duration: float | None = None) -> list[dict]:
    """Sorted, without those outside the dub, and one for each point."""
    out: list[dict] = []
    for c in sorted(cuts or [], key=lambda c: float(c["src"])):
        src, gap, muted = float(c["src"]), float(c.get("gap_ms", 0.0)), bool(c.get("muted"))
        if dub_duration and src >= dub_duration:
            continue
        if src <= 0.0:
            if muted and not out:
                out.append(_cut(0.0, 0.0, True))
        elif out and out[-1]["src"] > 0 and src - out[-1]["src"] < 1e-3:
            out[-1] = _cut(out[-1]["src"], out[-1]["gap_ms"] + gap, muted or bool(out[-1].get("muted")))
        else:
            out.append(_cut(src, gap, muted))
    return out


def _cut(src: float, gap_ms: float, muted: bool) -> dict:
    return {"src": src, "gap_ms": gap_ms} | ({"muted": True} if muted else {})


def active_cuts(cuts) -> list[dict]:
    """The cuts, or nothing if they don't change what is heard."""
    cuts = clean_cuts(cuts)
    return cuts if any(abs(c["gap_ms"]) >= 0.5 or c.get("muted") for c in cuts) else []


def place_parts(cuts, tempo: float, duration: float | None = None) -> list[Part]:
    """Every part of the dub, in its file's order. A part goes at most completely under the ones before it: what
    comes after it doesn't move any earlier then."""
    cuts = clean_cuts(cuts, duration)
    if not cuts or cuts[0]["src"] > 0:
        cuts.insert(0, _cut(0.0, 0.0, False))
    ends = [c["src"] for c in cuts[1:]] + [duration or math.inf]
    parts: list[Part] = []
    shift = heard_to = 0.0
    for i, (c, end) in enumerate(zip(cuts, ends)):
        src, muted = c["src"], bool(c.get("muted"))
        gap = c["gap_ms"] / 1000.0 * tempo          # video time -> dub-file seconds (the speed is applied later)
        if i and not muted:
            gap = max(gap, heard_to - (src + shift) - (end - src))
        shift += gap
        start = src + shift
        hidden = 0.0 if muted else min(max(heard_to - start, 0.0), end - src)
        parts.append(Part(i, src, end, start, gap, hidden, muted))
        if not muted:
            heard_to = max(heard_to, start + end - src)
    return parts


def clipped_cuts(cuts, tempo: float, dub_duration: float | None = None) -> list[int]:
    """The parts whose gap removes more than there is: up to the next cut, or to the end of the dub."""
    asked = {c["src"]: c["gap_ms"] / 1000.0 * tempo for c in clean_cuts(cuts, dub_duration)}
    return [p.index for p in place_parts(cuts, tempo, dub_duration)[1:] if p.gap > asked[p.src] + 1e-6]


# ---------------------------------------------------------------- what is heard
def cut_segments(cuts, tempo: float) -> list[tuple[float, float | None, float]]:
    """[(start_src, end_src_or_None, pad_after)] for the cut dub, in dub-file seconds. A first piece without
    length is only the silence before the dub (its first part is muted)."""
    segs: list[list] = []
    at = 0.0
    for p in place_parts(cuts, tempo):
        if not p.heard:
            continue
        pad = p.start + p.hidden - at
        if segs:
            segs[-1][2] += max(pad, 0.0)
        elif pad > 1e-6:
            segs.append([0.0, 0.0, pad])
        segs.append([p.src + p.hidden, None if math.isinf(p.end) else p.end, 0.0])
        at = p.stop
    return [tuple(s) for s in segs]


def cut_filter(cuts, tempo: float, input_label: str = "0:a") -> str:
    segs = cut_segments(cuts, tempo)
    silence = segs.pop(0)[2] if segs[0][1] == 0.0 else 0.0
    n = len(segs)
    parts = [f"[{input_label}]asplit={n}" + "".join(f"[c{i}]" for i in range(n))] if n > 1 else []
    labels = []
    for i, (a, b, pad) in enumerate(segs):
        src = f"[c{i}]" if n > 1 else f"[{input_label}]"
        trim = f"atrim=start={a:.6f}" + (f":end={b:.6f}" if b is not None else "")
        chain = f"{src}{trim},asetpts=PTS-STARTPTS"
        if silence and i == 0:
            chain += f",adelay={silence * 1000:.3f}:all=1,asetpts=N/SR/TB"      # adelay leaves the time unset
        if pad > 0:
            chain += f",apad=pad_dur={pad:.6f}"
        chain += f"[s{i}]"
        parts.append(chain)
        labels.append(f"[s{i}]")
    parts.append("".join(labels) + f"concat=n={n}:v=0:a=1[out]")
    return ";".join(parts)


# ---------------------------------------------------------------- changing the parts
def _to_cuts(parts: list[Part], gaps_ms: list[float], muted: list[bool]) -> list[dict]:
    first = [_cut(0.0, 0.0, True)] if muted[0] else []
    return first + [_cut(p.src, g, m) for p, g, m in zip(parts[1:], gaps_ms[1:], muted[1:])]


def _state(cuts, tempo: float, duration: float | None) -> tuple[list[Part], list[float], list[bool]]:
    parts = place_parts(cuts, tempo, duration)
    # 3 decimals: a gap that was typed or dragged stays the same number
    return parts, [round(p.gap / tempo * 1000.0, 3) for p in parts], [p.muted for p in parts]


def move_part(cuts, offset_ms: float, index: int, delta_ms: float, tempo: float, duration: float | None,
              with_rest: bool = False, snap_ms: float = 0.0) -> tuple[list[dict], float]:
    """Move a part by ``delta_ms`` of video time; returns the new (cuts, offset). ``with_rest``: also everything
    after it. The order of the parts stays, and a bit of each stays heard. Within ``snap_ms`` of the end of the
    part before or the beginning of the next one, it goes exactly there.

    The first part moves with the offset, which the other parts then make up for."""
    parts, gaps, muted = _state(cuts, tempo, duration)
    me = parts[index]
    if me.muted:
        return clean_cuts(cuts, duration), offset_ms
    before = max((p for p in parts[:index] if p.heard), key=lambda p: p.stop, default=None)
    after = None if with_rest else next((p for p in parts[index + 1:] if p.heard), None)
    delta, low, high, touch = delta_ms / 1000.0 * tempo, -math.inf, math.inf, []
    if before:
        low = max(before.start, before.stop + MIN_HEARD - me.length) - me.start
        touch.append(before.stop - me.start)
    elif index:
        low = -me.start                             # only silent parts before it: not before the dub's beginning
    if after:
        high = min(after.start, after.stop - MIN_HEARD - me.length) - me.start
        touch.append(after.start - me.stop)
    near = min(touch, key=lambda t: abs(t - delta), default=None)
    if near is not None and abs(near - delta) <= snap_ms / 1000.0 * tempo:
        delta = near
    delta = max(min(low, 0.0), min(max(high, 0.0), delta))
    ms = float(round(delta / tempo * 1000.0))
    if index:
        gaps[index] += ms
    else:
        offset_ms += ms
    if not with_rest and index + 1 < len(parts):
        gaps[index + 1] -= ms
    return _to_cuts(parts, gaps, muted), offset_ms


def mute_part(cuts, index: int, mute: bool, tempo: float, duration: float | None) -> list[dict] | None:
    """Silence a part, or bring it back; the others stay where they are. None if that can't be: it is the only
    one heard, or another part has been moved so that nothing of one of them would be left."""
    parts, gaps, muted = _state(cuts, tempo, duration)
    muted[index] = mute
    new = _to_cuts(parts, gaps, muted)
    placed = place_parts(new, tempo, duration)
    same = all(abs(a.start - b.start) < 2e-3 and (b.heard or b.muted or not a.heard) for a, b in zip(parts, placed))
    return new if same and any(p.heard for p in placed) and (mute or placed[index].heard) else None


def set_gap(cuts, index: int, gap_ms: float, tempo: float, duration: float | None) -> list[dict]:
    """Another gap before a part; everything after it moves too."""
    parts, _gaps, muted = _state(cuts, tempo, duration)
    asked = [0.0] + [c["gap_ms"] for c in clean_cuts(cuts, duration) if c["src"] > 0]
    asked[index] = float(gap_ms)
    return _to_cuts(parts, asked, muted)


def join_part(cuts, index: int, duration: float | None = None) -> list[dict]:
    """Without the cut where part ``index`` (from 1) starts: it is one again with the part before."""
    cuts = clean_cuts(cuts, duration)
    del cuts[index - (0 if cuts[0]["src"] == 0.0 else 1)]
    return cuts
