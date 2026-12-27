"""Audio codecs, channel layouts, cuts and the export decisions.

Used by :class:`synchron.core.video_processor.Exporter`:

* choose the dub's audio codec ("same as dub" or a specific encoder), copy the dub untouched when
  only the offset changes (like a delay in MKVToolNix), fall back to another encoder if one refuses;
* 5.1 / 7.1: keep every channel in place, or make a proper 5.1 / stereo when a codec can't hold them;
* cuts: split the dub and insert / remove time at chosen points (for long pauses / black screens);
* the video file: keep every original audio track and the subtitles, refuse what MP4 can't hold;
* re-encode the video on the CPU if the hardware encoder won't open.

Everything a decision needs comes from the profile (``SyncSettings.cuts``,
``ExportSettings.copy_offset_only``) and from the exporter's own tools — there is no global state.
"""
from __future__ import annotations

import dataclasses
import logging
import sys
from dataclasses import dataclass, field

from synchron import APP_NAME
from synchron.core.cuts import active_cuts
from synchron.core.ffmpeg_utils import (
    HWACCEL_ENCODERS, ExportCancelled, FFmpegError, encoder_failed, ffprobe_json, hwaccel_choices,
)
from synchron.core.hdr import HDR_CURVES

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Codec:
    key: str          # stored in ExportSettings.audio_codec / presets
    label: str        # shown in the menu
    encoder: str      # ffmpeg encoder
    short: str        # short name for the info line
    lossless: bool = False
    mp4: str = "ok"   # "ok" | "exp" (experimental, few players) | "no"
    strict: bool = False
    rates: tuple = ()          # allowed kbps (snap to nearest), empty = any
    max_kbps: int = 0          # clamp, 0 = none
    extra: tuple = ()          # extra ffmpeg output args (e.g. AAC profile)
    family: str = ""           # menu grouping
    apple: bool = False        # CoreAudio encoder: Apple snaps bitrate itself
    windows: bool = False      # Windows-only encoder (Media Foundation)
    min_kbps: int = 0          # lowest bitrate the encoder takes (0 = 32k)


AC3_RATES = (32, 40, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320, 384, 448, 512, 576, 640)
MP3_RATES = (32, 40, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320)
MP2_RATES = (32, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320, 384)
MF_AAC_RATES = (96, 128, 160, 192)  # the only bitrates the Windows AAC encoder accepts

CODECS = [
    # AAC
    Codec("aac-at", "AAC-LC · Apple CoreAudio (best AAC)", "aac_at", "AAC-LC (CoreAudio)",
          family="aac", apple=True),  # LC is aac_at's default; no explicit profile
    Codec("aac-forced", "AAC-LC · FFmpeg", "aac", "AAC-LC (FFmpeg)", family="aac"),
    Codec("aac-mf", "AAC-LC · Windows Media Foundation", "aac_mf", "AAC-LC (Windows MF)",
          rates=MF_AAC_RATES, extra=("-ar:a:0", "48000"), family="aac", windows=True),
    # AAC profiles by number (AV_PROFILE_AAC_* in FFmpeg): since FFmpeg 7, aac_at doesn't know their names
    Codec("aac-he", "HE-AAC · Apple CoreAudio (low bitrate)", "aac_at", "HE-AAC (CoreAudio)",
          extra=("-profile:a:0", "4"), family="aac", apple=True),
    Codec("aac-hev2", "HE-AAC v2 · Apple CoreAudio (stereo, very low bitrate)", "aac_at", "HE-AACv2 (CoreAudio)",
          extra=("-profile:a:0", "28"), family="aac", apple=True),
    Codec("aac-ld", "AAC-LD · Apple CoreAudio (low delay, few players)", "aac_at", "AAC-LD (CoreAudio)",
          extra=("-profile:a:0", "22"), family="aac", apple=True),
    Codec("aac-eld", "AAC-ELD · Apple CoreAudio (low delay, few players)", "aac_at", "AAC-ELD (CoreAudio)",
          extra=("-profile:a:0", "38"), family="aac", apple=True),
    # Dolby / DTS
    Codec("eac3", "E-AC3 (Dolby Digital Plus)", "eac3", "E-AC3", max_kbps=6144, family="dolby"),
    Codec("ac3", "AC3 (Dolby Digital)", "ac3", "AC3", rates=AC3_RATES, family="dolby"),
    Codec("ac3-fixed", "AC3 (Dolby Digital) · fixed-point encoder", "ac3_fixed", "AC3 (fixed)",
          rates=AC3_RATES, family="dolby"),
    Codec("truehd", "Dolby TrueHD (lossless)", "truehd", "TrueHD", lossless=True, mp4="exp", strict=True,
          family="dolby"),
    Codec("dts", "DTS", "dca", "DTS", strict=True, max_kbps=3840, family="dolby"),
    # MPEG
    Codec("mp3", "MP3 (LAME)", "libmp3lame", "MP3", rates=MP3_RATES, family="mpeg"),
    Codec("mp2", "MP2", "mp2", "MP2", rates=MP2_RATES, family="mpeg"),
    Codec("mp2-fixed", "MP2 · fixed-point encoder", "mp2fixed", "MP2 (fixed)", rates=MP2_RATES, family="mpeg"),
    # Open codecs
    Codec("opus", "Opus (libopus)", "libopus", "Opus", max_kbps=510, family="open"),
    Codec("opus-native", "Opus · FFmpeg native (experimental)", "opus", "Opus (native)", strict=True,
          max_kbps=510, family="open"),
    Codec("vorbis", "Vorbis (libvorbis)", "libvorbis", "Vorbis", mp4="exp", max_kbps=480, family="open"),
    # Lossless
    Codec("flac", "FLAC (lossless)", "flac", "FLAC", lossless=True, family="lossless"),
    Codec("alac", "ALAC (lossless) · FFmpeg", "alac", "ALAC", lossless=True, family="lossless"),
    Codec("alac-at", "ALAC (lossless) · Apple CoreAudio", "alac_at", "ALAC (CoreAudio)", lossless=True,
          family="lossless", apple=True),
    Codec("wavpack", "WavPack (lossless, MKV only)", "wavpack", "WavPack", lossless=True, mp4="no",
          family="lossless"),
    Codec("tta", "TTA (lossless, MKV only)", "tta", "TTA", lossless=True, mp4="no", family="lossless"),
    # Uncompressed
    Codec("pcm16", "PCM 16-bit (uncompressed)", "pcm_s16le", "PCM 16-bit", lossless=True, mp4="exp", family="pcm"),
    Codec("pcm24", "PCM 24-bit (uncompressed)", "pcm_s24le", "PCM 24-bit", lossless=True, mp4="no", family="pcm"),
    Codec("pcm32f", "PCM 32-bit float (uncompressed)", "pcm_f32le", "PCM 32-bit float", lossless=True, mp4="exp",
          family="pcm"),
]
BY_KEY = {c.key: c for c in CODECS}

# Codec of the dub (ffprobe name) -> our codec, for "same codec" re-encoding.
FROM_DUB = {
    "aac": "aac-at", "eac3": "eac3", "ac3": "ac3", "dts": "dts", "truehd": "truehd",
    "mp3": "mp3", "mp2": "mp2", "opus": "opus", "vorbis": "vorbis", "flac": "flac",
    "alac": "alac", "wavpack": "wavpack", "tta": "tta",
}
# What MP4 accepts as a straight copy.
MP4_COPY = {"aac", "mp3", "mp2", "ac3", "eac3", "dts", "opus", "flac", "alac"}
# What Matroska doesn't: the uncompressed sound of a Blu-ray or a DVD, and of some AIFF / MOV files.
MKV_NO_COPY = {"pcm_bluray", "pcm_dvd", "pcm_f32be", "pcm_f64be"}
MP4_VIDEO_OK = {"h264", "hevc", "mpeg4", "mpeg2video", "mpeg1video", "av1", "vp9", "mjpeg", "vc1"}
TEXT_SUBS = {"subrip", "srt", "ass", "ssa", "mov_text", "webvtt", "text"}
MKV_SUBS = TEXT_SUBS | {"hdmv_pgs_subtitle", "hdmv_text_subtitle", "dvd_subtitle", "dvb_subtitle", "arib_caption"}
FALLBACK = "eac3"
# Files with only the dub's sound -> the one codec they hold (None: any, as chosen for the video).
SOUND_FILES = {"wav": "pcm24", "mp3": "mp3", "mka": None}


# --- small helpers -----------------------------------------------------------------------------

def is_mp4(container: str | None) -> bool:
    return (container or "mp4").lower() == "mp4"


def is_audio_only(container: str | None) -> bool:
    """Only the dub, as it ends up in the video (no video, original tracks or subtitles)."""
    return (container or "").lower() in SOUND_FILES


def kbps(value) -> int | None:
    """Bitrate in kbit/s from "192k", "192", 192000 (bps) or 192 (kbps); None if unreadable."""
    if value is None:
        return None
    if isinstance(value, (int, float)):
        v = float(value)
    else:
        s = str(value).strip().lower()
        for suffix in ("kbps", "kb/s", "kb", "k", "bps", "b"):
            if s.endswith(suffix):
                s = s[: -len(suffix)]
                break
        try:
            v = float(s)
        except ValueError:
            return None
    if v <= 0:
        return None
    return round(v / 1000) if v > 10000 else round(v)


def at_least(bitrate: str | None, floor_kbps: int) -> str | None:
    k = kbps(bitrate)
    return f"{floor_kbps}k" if k is not None and k < floor_kbps else bitrate


# --- probing (with the ffprobe the app is configured with) -------------------------------------

_audio_cache: dict[tuple[str, int], dict | None] = {}
_video_cache: dict[str, dict] = {}


def forget(path: str) -> None:
    """Drop cached probe results for ``path`` (the file may have changed)."""
    for key in [k for k in _audio_cache if k[0] == path]:
        del _audio_cache[key]
    _video_cache.pop(path, None)


def _ffprobe_json(ffprobe: str, path: str, entries: str) -> dict | None:
    """ffprobe output as a dict, or None if ffprobe could not run / read the file."""
    try:
        return ffprobe_json(ffprobe, path, entries)
    except FFmpegError as exc:
        log.warning("ffprobe failed on %s: %s", path, exc)
        return None


def probe_audio(path: str, ffprobe: str, track: int = 0) -> dict | None:
    """codec, profile, bitrate (bps or None), channels, layout, rate and delay of audio track ``track``.

    Only successful reads are cached, so a passing problem doesn't stick.
    """
    if not path:
        return None
    if (path, track) in _audio_cache:
        return _audio_cache[path, track]
    data = _ffprobe_json(ffprobe, path,
                         "stream=codec_type,codec_name,profile,bit_rate,channels,channel_layout,sample_rate,"
                         "start_time:stream_tags=BPS:format=bit_rate,start_time")
    if data is None:
        return None
    info = None
    streams = data.get("streams", [])
    audio = [s for s in streams if s.get("codec_type") == "audio"]
    if track < len(audio):
        a = audio[track]
        br = a.get("bit_rate") or (a.get("tags") or {}).get("BPS")
        if not br and len(streams) == 1:
            br = (data.get("format") or {}).get("bit_rate")
        info = {"codec": a.get("codec_name", "?"),
                "profile": a.get("profile") or "",
                "bitrate": int(br) if br and str(br).isdigit() else None,
                "channels": a.get("channels"),
                "layout": a.get("channel_layout") or "",
                "rate": int(a.get("sample_rate") or 0),
                "delay": 0.0}
        try:   # audio that starts later than the rest of its file (e.g. a video used as the dub)
            starts = [float(x["start_time"]) for x in streams if x.get("start_time") not in (None, "N/A")]
            d = float(a.get("start_time")) - min(starts)
            info["delay"] = d if d > 0.001 else 0.0
        except (TypeError, ValueError):
            pass
    _audio_cache[path, track] = info
    return info


def is_cover(stream: dict) -> bool:
    """The cover art of an MP3 or M4A is stored as a video stream with one picture."""
    return bool((stream.get("disposition") or {}).get("attached_pic"))


def probe_video(path: str, ffprobe: str) -> dict:
    """{'vcodec', 'hdr', 'audio': [{codec, channels, title, language, default}], 'subs': [codec], 'starts'} of the
    video file. 'starts': see ``lost_start``."""
    if path in _video_cache:
        return _video_cache[path]
    info: dict = {"vcodec": "", "hdr": False, "audio": [], "subs": [], "starts": {}}
    data = _ffprobe_json(ffprobe, path, "format=format_name,start_time:"
                                        "stream=codec_type,codec_name,channels,color_transfer,start_time"
                                        ":stream_tags=title,language"
                                        ":stream_disposition=attached_pic,default") if path else None
    if data is None:
        return info
    for st in data.get("streams", []):
        t = st.get("codec_type")
        if t == "video" and not info["vcodec"] and not is_cover(st):
            info["vcodec"] = st.get("codec_name", "")
            info["hdr"] = st.get("color_transfer") in HDR_CURVES
        elif t == "audio":
            info["audio"].append({"codec": st.get("codec_name", ""), "channels": st.get("channels") or 2,
                                  "title": (st.get("tags") or {}).get("title", ""),
                                  "language": (st.get("tags") or {}).get("language", ""),
                                  "default": bool((st.get("disposition") or {}).get("default"))})
        elif t == "subtitle":
            info["subs"].append(st.get("codec_name", ""))
    whole = data.get("format", {})
    if whole.get("format_name") in _OWN_CLOCK:
        for kind in ("video", "audio", "subtitle"):
            streams = [st for st in data["streams"] if st.get("codec_type") == kind and not is_cover(st)]
            info["starts"] |= {f"{kind[0]}:{i}": float(st["start_time"]) - float(whole["start_time"])
                               for i, st in enumerate(streams) if "start_time" in st}
    _video_cache[path] = info
    return info


_OWN_CLOCK = ("mpegts", "mpeg")       # TS, and the VOB of a DVD


def lost_start(path: str, ffprobe: str, *used: str) -> float:
    """Seconds to add (``-itsoffset``) in a command that uses only the streams ``used`` ("v:0", "a:1", "s:0"). In
    these files ffmpeg counts the time from the first stream that it uses, not from the beginning of the file: a sound
    that starts later than the picture would be early when it is read alone."""
    starts = probe_video(path, ffprobe).get("starts", {})
    return max(0.0, min((s for name, s in starts.items() if name in used), default=0.0))


LANG_ALIASES = {"ell": "gre", "fra": "fre", "deu": "ger"}     # ISO 639-2/T -> /B, as in the language list


def language_code(track: dict) -> str:
    """The language of a ``probe_video`` audio track as the language list writes it, "und" if not set."""
    code = track.get("language") or "und"
    return LANG_ALIASES.get(code, code)


def dub_track(tracks: list[dict], language: str) -> int:
    """Which of a file's audio tracks is probably the dub: the first in ``language``, else the first."""
    return next((i for i, t in enumerate(tracks) if language != "und" and language_code(t) == language), 0)


def main_track(tracks: list[dict]) -> int:
    """The audio track that ffmpeg takes by itself: marked as default, then with the most channels."""
    return max(range(len(tracks)), key=lambda i: (tracks[i]["default"], tracks[i]["channels"]), default=0)


def describe_audio(info: dict | None) -> str | None:
    """'AAC (HE-AAC) 128k · 5.1' — the dub as shown in the window (None if unknown)."""
    if not info:
        return None
    s = info["codec"].upper()
    if info.get("profile") and info["codec"] == "aac" and info["profile"].upper() != "LC":
        s += f" ({info['profile']})"
    if info.get("bitrate"):
        s += f" {round(info['bitrate'] / 1000)}k"
    if (info.get("channels") or 0) > 2:
        s += " · " + layout_name(info["channels"])
    return s


# --- the decision: copy or encode, and with what ------------------------------------------------

def can_copy(info: dict | None, container: str) -> bool:
    if not info:
        return False
    only = SOUND_FILES.get(container)
    if only:
        return info["codec"] == only if only == "mp3" else info["codec"] in ("pcm_s16le", "pcm_s24le")
    return info["codec"] in MP4_COPY if is_mp4(container) else info["codec"] not in MKV_NO_COPY


def _dub_codec(name: str, profile: str = "") -> str | None:
    if name == "aac":
        p = (profile or "").upper()
        if "HE-AACV2" in p:
            return "aac-hev2"
        if "HE-AAC" in p:
            return "aac-he"
        if "ELD" in p:
            return "aac-eld"
        if p == "LD":
            return "aac-ld"
    if name in FROM_DUB:
        return FROM_DUB[name]
    if name.startswith("pcm_"):
        if "f32" in name or "f64" in name:
            return "pcm32f"
        return "pcm24" if "24" in name or "32" in name or name in MKV_NO_COPY else "pcm16"
    return None


# kbit/s each encoder needs for the same quality as AAC from Apple CoreAudio
# (AAC 256k ~ FFmpeg AAC 320k ~ E-AC3 320k ~ AC3 448k ~ Opus 192k)
COST = {"aac-at": 1.0, "aac-forced": 1.25, "aac-mf": 1.25, "aac-he": 0.5, "aac-hev2": 0.35, "aac-ld": 1.5,
        "aac-eld": 1.25, "eac3": 1.25, "ac3": 1.75, "ac3-fixed": 1.75, "dts": 2.0, "mp3": 1.25, "mp2": 1.75,
        "mp2-fixed": 1.75, "opus": 0.75, "opus-native": 1.0, "vorbis": 0.9}
STEPS = (64, 80, 96, 112, 128, 160, 192, 224, 256, 288, 320, 384, 448, 512, 576, 640, 768, 960, 1024, 1536)


def same_quality(info: dict | None, c: Codec, channels: int = 0) -> str | None:
    """Bitrate for ``c`` with the quality of the audio in ``info`` (probe_audio), mixed to ``channels``
    (0: as many as ``c`` takes). None for a lossless ``c``. Lossless / unknown audio: a generous one."""
    if c.lossless:
        return None
    info = info or {}
    n = info.get("channels") or 2
    ch = channels or channel_plan(c, info)[1] or n
    profile = info.get("profile") or ""
    src = None if "MA" in profile else COST.get(_dub_codec(info.get("codec") or "", profile))   # DTS-HD MA: lossless
    aac = kbps(info["bitrate"]) * ch / n / src if src and info.get("bitrate") else 96 * ch
    # AAC has no room for more than 6 bits per sample: 576k for stereo at 48 kHz
    most = 6 * (info.get("rate") or 48000) * ch / 1000 if c.family == "aac" else float("inf")
    steps = [r for r in c.rates or STEPS if r <= most] or [min(STEPS)]
    return fit_bitrate(c, min((r for r in steps if r >= round(aac * COST[c.key])), default=max(steps)))   # rounded up


def dub_bitrate(c: Codec, ex, info: dict | None) -> str | None:
    """The bitrate typed in the export settings, else the same quality as the dub."""
    return fit_bitrate(c, ex.audio_bitrate) if ex.audio_bitrate else same_quality(info, c)


def fit_bitrate(c: Codec, wanted, fallback: str = "192k") -> str | None:
    """Bitrate string the encoder will accept (None for lossless)."""
    if c.lossless:
        return None
    k = kbps(wanted) or kbps(fallback) or 192
    k = max(c.min_kbps or 32, k)
    if c.rates:
        k = min(c.rates, key=lambda r: abs(r - k))
    if c.max_kbps:
        k = min(k, c.max_kbps)
    return f"{k}k"


@dataclass
class Decision:
    """What happens to the dub on export.

    mode: "copy" | "encode" | "refused" (codec can't go in this container) | "legacy" (a codec name
    from the classic interface's presets, e.g. "aac": encoded the way the classic interface does).
    why:  "offset" (copy: only the offset changes; encode: an audio-only file can't hold the offset) |
          "chosen" | "speed" | "cuts" | "container"
          (the dub's codec can't stay as it is) | "unknown" (the dub could not be read).
    """
    mode: str
    codec: Codec | None = None
    bitrate: str | None = None
    why: str = ""
    info: dict | None = None


def audio_decision(path: str, ex, plan, cuts_on: bool, ffprobe: str, override: str | None = None,
                   track: int = 0) -> Decision:
    """The one place that decides what happens to the dub (used by the export and the window)."""
    info = probe_audio(path, ffprobe, track)
    choice = override or SOUND_FILES.get(ex.container) or ex.audio_codec
    if choice != "auto" and choice not in BY_KEY:
        return Decision("legacy", info=info)
    shift = is_audio_only(ex.container) and plan.needs_offset     # without the video there's nothing to shift against
    must = plan.needs_stretch or cuts_on or shift
    if (choice == "auto" or getattr(ex, "copy_offset_only", True)) and not must and can_copy(info, ex.container):
        return Decision("copy", why="offset", info=info)
    why = ("speed" if plan.needs_stretch else "cuts" if cuts_on else "offset" if shift
           else "container" if info else "unknown")
    if choice in BY_KEY:
        c = BY_KEY[choice]
        if is_mp4(ex.container) and c.mp4 == "no":
            return Decision("refused", c, why="container", info=info)
        return Decision("encode", c, dub_bitrate(c, ex, info), why if must else "chosen", info)
    # auto: the same codec as the dub where possible, with the same quality
    if not info:
        c = BY_KEY[FALLBACK]
        return Decision("encode", c, dub_bitrate(c, ex, None), "unknown", None)
    key = _dub_codec(info["codec"], info.get("profile", ""))
    c = BY_KEY.get(key) if key else None
    if c is not None and c.apple and sys.platform != "darwin":   # no CoreAudio outside macOS
        c = BY_KEY["alac" if c.key == "alac-at" else "aac-forced"]
    if c and not (is_mp4(ex.container) and c.mp4 != "ok"):
        br = same_quality(info, c) if info.get("bitrate") else dub_bitrate(c, ex, info)     # unknown: the typed one
        return Decision("encode", c, br, why, info)
    c = BY_KEY[FALLBACK]
    return Decision("encode", c, dub_bitrate(c, ex, info), "container", info)


# --- multichannel (5.1 / 7.1) ------------------------------------------------------------------
# Codecs that only take stereo, codecs that stop at 5.1, and codecs that need 5.1 rather
# than 5.1(side). Without this FFmpeg picks a layout on its own: e.g. 7.1 -> AC3 became 5.0
# (LFE lost) and 5.1(side) -> Opus failed.
_STEREO_ONLY = {"mp3", "mp2", "mp2-fixed", "opus-native", "aac-hev2"}
_EXACT_STEREO = {"aac-hev2"}      # parametric stereo: mono must be made stereo too
_MAX51_SIDE = {"ac3", "ac3-fixed", "eac3", "dts", "truehd"}
_MAX51 = {"aac-mf", "alac", "alac-at"}
_NO_SIDE = {"opus"}
_DEFAULT_LAYOUT = {3: "3.0", 4: "quad", 5: "5.0", 6: "5.1", 7: "6.1", 8: "7.1"}


def layout_name(n: int | None) -> str:
    return {1: "mono", 2: "stereo", 3: "2.1", 6: "5.1", 7: "6.1", 8: "7.1"}.get(n or 0, f"{n}ch")


def missing_layout(info: dict | None) -> str:
    """The layout to name for multichannel audio without one (some 5.1 AAC/WAV files): encoders refuse it."""
    if not info:
        return ""
    n, lay = info.get("channels") or 0, (info.get("layout") or "")
    return _DEFAULT_LAYOUT.get(n, "") if lay in ("", "unknown") or lay.endswith("channels") else ""


def channel_plan(c: Codec, info: dict | None) -> tuple[str | None, int | None]:
    """(output layout to force or None, resulting channel count) for encoding ``info`` with ``c``."""
    n = (info or {}).get("channels") or 0
    lay = (info or {}).get("layout") or ""
    if not n:
        return None, None
    if c.key in _EXACT_STEREO:
        return ("stereo", 2) if n != 2 else (None, 2)
    if c.key in _STEREO_ONLY:
        return ("stereo", 2) if n > 2 else (None, n)
    if c.key in _MAX51_SIDE:
        return ("5.1(side)", 6) if n > 6 else (None, n)
    if c.key in _MAX51:
        if n > 6:
            return "5.1", 6
        return ("5.1", 6) if lay == "5.1(side)" else (None, n)
    if (c.family == "aac" or c.key in _NO_SIDE) and lay == "5.1(side)":
        return "5.1", 6
    return None, n


def encoder_args(c: Codec, bitrate: str | None, info: dict | None, container: str) -> list[str]:
    """Output options for the dub track (after ``-c:a:0 <encoder>``)."""
    args: list[str] = []
    layout, out_ch = channel_plan(c, info)
    rate = (info or {}).get("rate") or 0
    if bitrate:
        if c.encoder == "libvorbis":
            # libvorbis refuses many bitrate / channel / rate combinations; quality mode always works
            per_ch = (kbps(bitrate) or 192) / max(1, out_ch or (info or {}).get("channels") or 2)
            args += ["-q:a:0", f"{max(0.0, min(10.0, round(per_ch / 16, 1)))}"]
        elif c.key == "dts":
            # the DTS encoder will not open below ~320k (stereo) / ~640k (5.1): use the standard rates
            floor = 768 if (out_ch or 2) > 2 else 320
            args += ["-b:a:0", at_least(bitrate, floor)]
        else:
            args += ["-b:a:0", bitrate]
    args += list(c.extra)
    if c.strict or (is_mp4(container) and c.mp4 == "exp"):
        args += ["-strict", "-2"]
    if layout:
        args += ["-ch_layout:a:0", layout]
    if c.encoder in ("mp2", "mp2fixed") and 0 < rate < 32000:
        args += ["-ar:a:0", "48000"]          # MP2 at 16-24 kHz stops at 160k: use the normal rate
    return args


# Before the dub's "-i" when it is decoded. AC3 can hold instructions to make loud parts quieter, for the device that
# plays it; ffmpeg would follow them, and the export would stay that way.
FULL_LEVEL = ["-drc_scale", "0"]


def dub_wav_cmd(ffmpeg: str, src: str, dub_filter: str, out: str) -> list[str]:
    """Command that renders the dub to a 24-bit WAV, through the filter of ``sync_engine.audio_filter``."""
    return [ffmpeg, "-y", "-hide_banner", "-v", "error", *FULL_LEVEL, "-i", src, "-filter_complex", dub_filter,
            "-map", "[a]", "-vn", "-sn", "-dn", "-c:a", "pcm_s24le", out]


# --- the video file: what can go into MP4, which tracks to keep ---------------------------------

@dataclass
class AudioOut:
    """How the dub track is written (see ``Exporter._build_base_command``)."""
    copy: bool
    shift_ms: float = 0.0          # copy: delay (+) / advance (-) of the copied dub
    encoder: str = ""              # encode: ffmpeg encoder
    args: list[str] = field(default_factory=list)
    layout: str = ""               # encode: names the channels, if the dub doesn't (see ``missing_layout``)


@dataclass
class TrackOut:
    """An original audio track of the video that is kept."""
    index: int
    codec_args: list[str]
    title: str


def video_problem(video_path: str, ex, ffprobe: str) -> str | None:
    """The video codec, if it can't be stream-copied into the chosen container (None = fine)."""
    if not is_mp4(ex.container) or ex.transcode_video:
        return None
    vc = probe_video(video_path, ffprobe)["vcodec"]
    return vc if vc and vc not in MP4_VIDEO_OK else None


def stored_as(codec: str, container: str, n: int) -> list[str]:
    """What follows ``-c:a:n`` for a track that is kept: a copy, or FLAC (lossless) if MKV can't hold it."""
    if codec in MKV_NO_COPY and not is_mp4(container):
        return ["flac", f"-metadata:s:a:{n}", f"encoder={APP_NAME}"]
    return ["copy"]


def original_tracks(vinfo: dict, container: str) -> list[TrackOut]:
    """Every original audio track; the ones MP4 can't hold are converted to AAC."""
    out = []
    for i, a in enumerate(vinfo["audio"]):
        if is_mp4(container) and a["codec"] not in MP4_COPY:
            args = ["aac", "-b:a:%d" % (i + 1), "384k" if a["channels"] > 2 else "192k"]
            if a["channels"] > 6:
                args += ["-ac:a:%d" % (i + 1), "6"]
        else:
            args = stored_as(a["codec"], container, i + 1)
        out.append(TrackOut(i, args, a["title"] or "Original"))
    return out


def subtitle_args(vinfo: dict, container: str) -> list[str]:
    """Keep the subtitles that the container can hold, e.g. not a broadcast's teletext or pictures in MP4, and in MKV
    also the fonts. MP4's own kind of text becomes SRT in MKV."""
    mp4 = is_mp4(container)
    kept = [(i, sc) for i, sc in enumerate(vinfo["subs"]) if sc in (TEXT_SUBS if mp4 else MKV_SUBS)]
    if not kept:
        return []
    args = [x for i, _ in kept for x in ("-map", f"0:s:{i}")] + ["-c:s", "mov_text" if mp4 else "copy"]
    if mp4:
        return args
    srt = [x for n, (_, sc) in enumerate(kept) if sc == "mov_text" for x in (f"-c:s:{n}", "srt")]
    return [*args, *srt, "-map", "0:t?", "-c:t", "copy"]


# --- the export itself (Exporter.export / Exporter.build_command call these) -------------------

def _details(exc: BaseException) -> str:
    return getattr(exc, "details", "") or str(exc)


def hevc_encoder(h264_encoder: str) -> str:
    """The HEVC encoder of the same hardware: for HDR, which H.264 can't hold in a way that players know."""
    return h264_encoder.replace("h264_", "hevc_")


def export(exporter, profile, output, progress_cb=None, total_duration=0.0):
    """Export; if a hardware video encoder can't be opened, do it again with the next one, or on the processor."""
    exporter.last_notes = {}
    ex, failed = profile.export, None
    for choice in hwaccel_choices(exporter._tools.ffmpeg, (ex.hwaccel or "auto") if ex.transcode_video else "none"):
        try:
            out = _export_audio(exporter, dataclasses.replace(
                profile, export=dataclasses.replace(ex, hwaccel=choice)), output, progress_cb, total_duration)
        except ExportCancelled:
            raise
        except Exception as exc:
            hw = HWACCEL_ENCODERS.get(choice)
            if not hw or not encoder_failed(_details(exc), (hw, hevc_encoder(hw))):
                raise                                    # a different problem: report it as it is
            log.warning("%s could not be opened: %s", hw, str(exc)[-300:])
            failed = hw
        else:
            if failed and choice == "none":
                exporter.last_notes["video_fallback"] = failed
            return out


def _export_audio(exporter, profile, output, progress_cb=None, total_duration=0.0):
    """Export; if an Apple / Windows audio encoder refuses the audio, use FFmpeg's instead."""
    from synchron.core import sync_engine
    exporter._override = None
    try:
        return exporter._export_base(profile, output, progress_cb, total_duration)
    except ExportCancelled:
        raise
    except Exception as exc:
        plan = sync_engine.build_plan(profile.sync)
        cuts_on = bool(active_cuts(profile.sync.cuts))
        d = audio_decision(profile.audio_path, profile.export, plan, cuts_on, exporter._tools.ffprobe,
                           track=profile.audio_track)
        c = d.codec if d.mode == "encode" else None
        if c is None or not (c.apple or c.windows) or not encoder_failed(_details(exc), (c.encoder,)):
            raise
        fallback = BY_KEY["alac" if c.key == "alac-at" else "aac-forced"]
        br = dub_bitrate(fallback, profile.export, d.info)
        log.warning("%s refused to open (%s); retrying with %s %s", c.short, str(exc)[-300:], fallback.short, br)
        exporter._override = fallback.key
        try:
            out = exporter._export_base(dataclasses.replace(
                profile, export=dataclasses.replace(profile.export, audio_bitrate=br)),
                output, progress_cb, total_duration)
        finally:
            exporter._override = None
        exporter.last_notes["audio_fallback"] = (c.short, fallback.short, br)
        return out


def build_command(exporter, profile, output, prepared_audio):
    """The ffmpeg command for this export: copy or encode the dub, keep tracks and subtitles."""
    from synchron.core import sync_engine
    ex = profile.export
    plan = sync_engine.build_plan(profile.sync)
    ffprobe = exporter._tools.ffprobe
    d = audio_decision(profile.audio_path, ex, plan, bool(active_cuts(profile.sync.cuts)), ffprobe,
                       exporter._override, profile.audio_track)
    if d.mode == "refused":
        raise ValueError(f"{d.codec.short} audio cannot be stored in MP4. Choose MKV as container, "
                         f"or another audio codec.")
    vc = video_problem(profile.video_path, ex, ffprobe)
    if vc:
        raise ValueError(f"The video ({vc.upper()}) can't be copied into MP4. Choose MKV as container, "
                         f"or turn on 'Re-encode video'.")
    if d.mode == "legacy":
        cmd = exporter._build_base_command(profile, output, prepared_audio)
    else:
        vinfo = probe_video(profile.video_path, ffprobe)
        originals = original_tracks(vinfo, ex.container) if ex.keep_original_audio else None
        if d.mode == "copy":
            log.info("Copying dub audio as-is (%+.0f ms)", plan.offset_ms)
            delay = (d.info or {}).get("delay") or 0.0
            lost = lost_start(profile.audio_path, ffprobe, f"a:{profile.audio_track}")
            audio = AudioOut(copy=True, shift_ms=plan.offset_ms + (lost - delay) * 1000)
        else:
            log.info("Encoding dub audio: %s %s", d.codec.short, d.bitrate)
            audio = AudioOut(copy=False, encoder=d.codec.encoder,
                             args=encoder_args(d.codec, d.bitrate, d.info, ex.container),
                             layout=missing_layout(d.info))
        cmd = exporter._build_base_command(profile, output, prepared_audio, audio=audio, originals=originals,
                                           subtitle_args=subtitle_args(vinfo, ex.container))
    log.info("Export command: %s", " ".join(cmd))
    return cmd
