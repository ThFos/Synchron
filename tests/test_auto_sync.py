"""Automatic sync: the sound, and the pictures where it isn't enough."""
from __future__ import annotations

import pytest

from synchron.core.auto_sync import combine, compare_both, unsure_parts
from synchron.core.scene_match import Difference, NoMatch, SceneMatch


def heard(*parts: tuple[int, int]) -> list[float]:
    return [float(s) for a, b in parts for s in range(a, b)]


def match(offset_s: float, cuts=(), parts=(), tempo: float = 1.0) -> SceneMatch:
    """``cuts``: (video second, gap)"""
    return SceneMatch(tempo, offset_s * 1000, [Difference(v, 1.0, gap) for v, gap in cuts], heard=heard(*parts))


def found(m: SceneMatch) -> list[tuple[float, float]]:
    return [(d.video_s, pytest.approx(d.gap_s)) for d in m.differences]


def test_only_long_silent_parts_are_unsure():
    sound = match(1, [(330, 2.0), (605, 0.2)], [(0, 200), (300, 320), (350, 600), (610, 900)])
    assert unsure_parts(sound, 1000) == [(319, 350)]            # 100 s without a jump are fine
    assert unsure_parts(sound, 1100) == [(319, 350), (899, 1100)]


def test_a_long_scene_that_only_the_video_has_is_not_silent():
    for cut in (399, 400, 405):
        assert not unsure_parts(match(1, [(cut, 300.0)], [(0, 402), (699, 1000)]), 1000)


def test_the_scenes_are_not_read_without_need():
    sound = match(1, [(300, 2.0)], [(0, 1000)])
    m = compare_both(lambda: sound, lambda: pytest.fail("not needed"), 1000, 1000)
    assert m.by_scenes == 0 and m.differences == sound.differences


def test_a_silent_part_gets_the_scenes_cuts_and_the_sounds_offset():
    # both sides of 400-600 are heard; the pictures are 0.03 s off everywhere
    sound = match(1, [(500, 3.0)], [(0, 400), (600, 1000)])
    scenes = match(1.03, [(200, 0.2), (430, 5.02), (570, -2.0)])
    m = combine(sound, scenes, 1000)
    assert found(m) == [(430, 5.0), (570, -2.0)] and m.offset_ms == 1000
    assert [d.dub_s for d in m.differences] == pytest.approx([429, 564])
    assert m.by_scenes == pytest.approx(0.2, abs=0.01)


def test_the_scenes_dont_overrule_what_was_heard_after_the_part():
    sound = match(1, [(500, 3.0)], [(0, 400), (600, 1000)])
    m = combine(sound, match(1, [(430, 5.0)]), 1000)
    assert found(m) == [(500, 3.0)] and m.by_scenes == 0


def test_a_silent_beginning_and_end():
    sound = match(4, [], [(200, 700)])
    m = combine(sound, match(1, [(90, 3.0), (800, -10.0)]), 1000)
    assert m.offset_ms == pytest.approx(1000) and found(m) == [(90, 3.0), (800, -10.0)]
    # a scene before the dub begins is no cut, only a later start
    m = combine(sound, match(1, [(0.5, 3.0)]), 1000)
    assert m.offset_ms == pytest.approx(4000) and not m.differences


@pytest.mark.parametrize("sound", [None, match(9, [], [(0, 200)])])
def test_with_hardly_any_sound_only_the_scenes_count(sound):
    scenes = match(1, [(300, 2.0)])
    m = combine(sound, scenes, 1000)
    assert m.by_scenes == 1 and m.offset_ms == 1000 and m.differences == scenes.differences


def test_without_pictures_the_sound_is_used_alone():
    def nothing() -> SceneMatch:
        raise NoMatch
    sound = match(1, [], [(0, 200)])
    assert compare_both(lambda: sound, None, 1000, 1000).by_scenes == 0
    assert compare_both(lambda: sound, nothing, 1000, 1000).by_scenes == 0
    with pytest.raises(NoMatch):
        compare_both(nothing, nothing, 1000, 1000)
