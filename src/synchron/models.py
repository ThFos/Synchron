"""Domain dataclasses shared across the application."""
from __future__ import annotations

import time
from dataclasses import dataclass, field, asdict
from typing import Any

# Common video frame rates supported for FPS conversion.
STANDARD_FPS: tuple[float, ...] = (23.976, 24.0, 25.0, 29.97, 30.0)


@dataclass(slots=True)
class MediaInfo:
    """Probed properties of a media file."""

    path: str
    duration: float = 0.0          # seconds
    fps: float = 25.0
    width: int = 0
    height: int = 0
    has_audio: bool = False
    has_video: bool = False
    video_codec: str = ""
    hdr: bool = False
    sample_rate: int = 0
    channels: int = 0


@dataclass(slots=True)
class SyncSettings:
    """User-controlled synchronization parameters."""

    offset_ms: float = 0.0             # +: delay dub, -: advance dub
    video_fps: float = 25.0
    audio_fps: float = 25.0
    enable_fps_conversion: bool = False
    enable_time_stretch: bool = False
    stretch_factor: float = 1.0       # extra manual tempo (>1 faster, <1 slower)
    preserve_pitch: bool = True
    # Cuts in the dub: [{"src": seconds in the dub file, "gap_ms": ms of video time}].
    # gap_ms > 0 inserts silence there, gap_ms < 0 removes that much dub audio after the point.
    # "muted": True silences the part that starts there (see core/cuts.py).
    cuts: list[dict[str, float]] = field(default_factory=list)
    # The second of the dub file (its first sound) that stays at the same video time when the speed changes.
    locked_start: float | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "SyncSettings":
        s = cls(**{k: v for k, v in d.items() if k in cls.__slots__ and k != "cuts"})
        s.cuts = [{"src": float(c["src"]), "gap_ms": float(c.get("gap_ms", 0.0))}
                  | ({"muted": True} if c.get("muted") else {})
                  for c in d.get("cuts") or [] if isinstance(c, dict) and "src" in c]
        return s


@dataclass(slots=True)
class ExportSettings:
    """Output/encoding parameters."""

    container: str = "mp4"            # mp4 | mkv | mka, wav, mp3 (the dub audio only)
    audio_codec: str = "aac"
    audio_bitrate: str = ""            # "" = the same quality as the dub (codecs.same_quality)
    keep_original_audio: bool = False
    transcode_video: bool = False
    hwaccel: str = "auto"            # auto | none | nvenc | qsv | videotoolbox | amf
    video_quality: str = "20"
    # When only the offset changes, copy the dub untouched (no re-encode) even if a codec is chosen.
    copy_offset_only: bool = True
    # Language written on the dub track, ISO 639-2 ("gre" = Greek, "und" = not set).
    dub_language: str = "gre"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "ExportSettings":
        return cls(**{k: v for k, v in d.items() if k in cls.__slots__})


@dataclass(slots=True)
class AudioPlan:
    """Resolved processing plan produced by the sync engine."""

    tempo: float                      # overall playback speed multiplier
    offset_ms: float                  # post-tempo offset
    preserve_pitch: bool

    @property
    def needs_stretch(self) -> bool:
        return abs(self.tempo - 1.0) > 1e-6

    @property
    def needs_offset(self) -> bool:
        return abs(self.offset_ms) > 1e-6


@dataclass(slots=True)
class SyncProfile:
    """A persistable project: media references + settings."""

    name: str = "Untitled"
    video_path: str = ""
    audio_path: str = ""
    video_audio_track: int | None = None    # which of the video's audio tracks the dub is compared with
    audio_track: int = 0               # which audio track of that file is the dub (a video can have several)
    sync: SyncSettings = field(default_factory=SyncSettings)
    export: ExportSettings = field(default_factory=ExportSettings)
    created: float = field(default_factory=time.time)
    modified: float = field(default_factory=time.time)

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "video_path": self.video_path,
            "audio_path": self.audio_path,
            "video_audio_track": self.video_audio_track,
            "audio_track": self.audio_track,
            "sync": self.sync.to_dict(),
            "export": self.export.to_dict(),
            "created": self.created,
            "modified": self.modified,
        }

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "SyncProfile":
        return cls(
            name=d.get("name", "Untitled"),
            video_path=d.get("video_path", ""),
            audio_path=d.get("audio_path", ""),
            video_audio_track=d.get("video_audio_track"),
            audio_track=int(d.get("audio_track") or 0),
            sync=SyncSettings.from_dict(d.get("sync", {})),
            export=ExportSettings.from_dict(d.get("export", {})),
            created=d.get("created", time.time()),
            modified=d.get("modified", time.time()),
        )
