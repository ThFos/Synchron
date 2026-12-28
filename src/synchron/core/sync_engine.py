"""Pure synchronization math: offsets, FPS conversion, filter generation."""
from __future__ import annotations

import logging

from synchron.core.cuts import active_cuts, cut_filter
from synchron.core.ffmpeg_utils import atempo_chain
from synchron.models import AudioPlan, SyncSettings

log = logging.getLogger(__name__)

# The dub's time starts at its first sample (export and preview alike): a dub whose sound starts later
# inside its file (WMA, MP3 in AVI, a video used as the dub) would otherwise be 25-500 ms late.
FIRST_SAMPLE = "asetpts=N/SR/TB"


def frames_to_ms(frames: float, fps: float) -> float:
    if fps <= 0:
        raise ValueError("fps must be positive")
    return frames * 1000.0 / fps


def ms_to_frames(ms: float, fps: float) -> float:
    return ms * fps / 1000.0


def fps_tempo(audio_fps: float, video_fps: float) -> float:
    """Tempo multiplier so audio authored at ``audio_fps`` matches ``video_fps``.

    Event at frame N is at N/audio_fps in the dub but N/video_fps in the video,
    so audio time must be scaled by audio_fps/video_fps; playback tempo is the
    inverse of that duration scaling => video_fps / audio_fps.
    """
    if audio_fps <= 0 or video_fps <= 0:
        raise ValueError("fps must be positive")
    return video_fps / audio_fps


def guess_dub_fps(video_fps: float, video_sec: float, dub_sec: float, rates: tuple[float, ...]) -> float | None:
    """The fps the dub was made for, from the two lengths: a 25 fps dub of a 23.976 fps film is 4% shorter.

    ``video_fps`` when the lengths are the same; None when they fit no rate or are too short to tell.
    Rates less than 1% apart (23.976 and 24) can't be told apart: the video's own is taken.
    """
    if video_fps <= 0 or min(video_sec, dub_sec) <= 60:
        return None
    ratio = dub_sec / video_sec
    others = [r for r in rates if abs(video_fps / r - 1) > 0.01]
    best = min([video_fps, *others], key=lambda r: abs(ratio - video_fps / r))
    return best if abs(ratio - video_fps / best) < 0.004 else None


def build_plan(s: SyncSettings) -> AudioPlan:
    """Resolve user settings into an executable :class:`AudioPlan`."""
    tempo = 1.0
    if s.enable_fps_conversion:
        tempo *= fps_tempo(s.audio_fps, s.video_fps)
    if s.enable_time_stretch:
        tempo *= s.stretch_factor
    plan = AudioPlan(tempo=tempo, offset_ms=s.offset_ms, preserve_pitch=s.preserve_pitch)
    log.debug("Plan: tempo=%.6f offset=%.1fms", plan.tempo, plan.offset_ms)
    return plan


def speed_filters(tempo: float, preserve_pitch: bool, sample_rate: int = 0) -> list[str]:
    """Filters that play the audio ``tempo`` times faster.

    Pitch kept: ``atempo``. Pitch not kept: the samples are played at another rate and resampled back,
    so the voice gets higher / lower with the speed (like PAL speed-up, and the way to undo it).
    That needs the sample rate; without it the pitch is kept.
    """
    if preserve_pitch or sample_rate <= 0:
        return atempo_chain(tempo)
    return [f"asetrate={round(sample_rate * tempo)}", f"aresample={sample_rate}"]


def audio_filter(plan: AudioPlan, *, apply_tempo: bool, input_label: str = "1:a", output_label: str = "a",
                 sample_rate: int = 0, cuts: list[dict] | None = None, layout: str = "") -> str:
    """The ``filter_complex`` chain for the dub, from its first sample: cuts, speed, offset. The export and the
    preview both use it.

    ``apply_tempo`` is False when something else changes the speed (Rubberband beforehand, or the preview's player).
    ``sample_rate``: the dub's sample rate, needed when the pitch is not kept.
    ``layout``: names the channels of a file that doesn't say which is which.
    """
    first = [FIRST_SAMPLE] + ([f"channelmap=channel_layout={layout}"] if layout else [])
    chain: list[str] = []
    if apply_tempo and plan.needs_stretch:
        chain.extend(speed_filters(plan.tempo, plan.preserve_pitch, sample_rate))

    if plan.needs_offset:
        if plan.offset_ms > 0:
            d = int(round(plan.offset_ms))
            chain += [f"adelay={d}:all=1", FIRST_SAMPLE]        # after atempo the silence has no time of its own
        else:
            start = -plan.offset_ms / 1000.0
            chain.append(f"atrim=start={start:.6f}")
            chain.append("asetpts=PTS-STARTPTS")

    if cuts := active_cuts(cuts):
        return (f"[{input_label}]{','.join(first)}[d];{cut_filter(cuts, plan.tempo, 'd')};"
                f"[out]{','.join(chain) or 'anull'}[{output_label}]")
    return f"[{input_label}]{','.join(first + chain)}[{output_label}]"
