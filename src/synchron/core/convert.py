"""Batch audio conversion: the audio of many files to another codec, alone or with the picture.

Only the command for one file is built here (it uses the export's codec rules); the window runs them.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from synchron import APP_NAME
from synchron.core.codecs import (BY_KEY, FULL_LEVEL, MP4_COPY, MP4_VIDEO_OK, _dub_codec, _ffprobe_json,
                                  channel_plan, encoder_args, fit_bitrate, kbps, language_code, missing_layout,
                                  same_quality, stored_as, subtitle_args)

DOWNMIX = {8: "7.1", 6: "5.1", 2: "stereo", 1: "mono"}

# ffmpeg encoder -> the codec name ffprobe reports
ENCODED_AS = {"aac_at": "aac", "aac_mf": "aac", "ac3_fixed": "ac3", "mp2fixed": "mp2", "libmp3lame": "mp3",
              "libopus": "opus", "libvorbis": "vorbis", "dca": "dts", "alac_at": "alac"}
MP4_INPUTS = {".mp4", ".m4v", ".mov"}


@dataclass
class Track:                # vars() of it is an "info" of codecs.py
    index: int              # among the file's audio tracks
    codec: str
    profile: str
    bitrate: int | None     # bit/s
    channels: int
    layout: str
    rate: int
    language: str


@dataclass
class Media:
    path: str
    vcodec: str
    tracks: list[Track]
    subs: list[str]
    duration: float
    size: int = 0           # bytes


@dataclass
class ConvertSettings:
    codec: str = "ac3"            # key in codecs.BY_KEY
    bitrate: str = ""             # "" = the same quality as the source (codecs.same_quality)
    language: str = ""            # ISO 639-2 of the tracks to convert, "" = all
    with_picture: bool = True
    keep_original: bool = False   # with the picture: the original track stays, after the converted one
    channels: int = 8             # at most this many (channel_choices): a track with fewer keeps its own
    out_dir: str = ""             # "" = next to the source


def probe(path: str, ffprobe: str) -> Media | None:
    data = _ffprobe_json(ffprobe, path, "stream=codec_type,codec_name,profile,bit_rate,channels,channel_layout,"
                                        "sample_rate:stream_tags=language,BPS:stream_disposition=attached_pic"
                                        ":format=duration,size")
    if data is None:
        return None
    vcodec, tracks, subs = "", [], []
    for st in data.get("streams", []):
        tags = st.get("tags") or {}
        if st.get("codec_type") == "video" and not vcodec and not (st.get("disposition") or {}).get("attached_pic"):
            vcodec = st.get("codec_name", "")
        elif st.get("codec_type") == "audio":
            br = st.get("bit_rate") or tags.get("BPS")
            tracks.append(Track(len(tracks), st.get("codec_name", "?"), st.get("profile") or "",
                                int(br) if str(br or "").isdigit() else None, st.get("channels") or 2,
                                st.get("channel_layout") or "", int(st.get("sample_rate") or 0),
                                tags.get("language", "und")))
        elif st.get("codec_type") == "subtitle":
            subs.append(st.get("codec_name", ""))
    form = data.get("format") or {}
    return Media(path, vcodec, tracks, subs, float(form.get("duration") or 0), int(form.get("size") or 0))


def channel_choices(codec: str) -> list[int]:
    """7.1, 5.1, stereo, mono: those the codec takes."""
    return [n for n in DOWNMIX if channel_plan(BY_KEY[codec], {"channels": n})[1] == n]


def channels_out(t: Track, s: ConvertSettings) -> int:
    return min(t.channels, s.channels)


def plan(m: Media, s: ConvertSettings) -> tuple[list[tuple[Track, str | None]], str]:
    """([(track to convert, its bitrate or "copy")], output suffix). The bitrate is None for lossless."""
    c = BY_KEY[s.codec]
    out = []
    for t in m.tracks:
        if s.language and language_code(vars(t)) != s.language:
            continue
        ch = channels_out(t, s)
        br = fit_bitrate(c, s.bitrate) if s.bitrate else same_quality(vars(t), c, ch)
        same = ENCODED_AS.get(c.encoder, c.encoder) == t.codec and ch == t.channels
        if c.family == "aac":              # HE-AAC, LD and ELD are not AAC-LC
            same = same and _dub_codec(t.codec, t.profile) == (c.key if c.apple else "aac-at")
        if same and (c.lossless or (t.bitrate and kbps(t.bitrate) <= kbps(br))):
            br = "copy"                    # already this codec, at no higher bitrate: nothing to gain
        out.append((t, br))
    mp4 = (s.with_picture and Path(m.path).suffix.lower() in MP4_INPUTS and c.mp4 == "ok"
           and m.vcodec in MP4_VIDEO_OK and all(t.codec in MP4_COPY for t in m.tracks))
    return out, ".mp4" if mp4 else ".mkv" if s.with_picture else ".mka"


def output_path(m: Media, s: ConvertSettings, suffix: str) -> str:
    folder = Path(s.out_dir) if s.out_dir else Path(m.path).parent
    return str(folder / f"{Path(m.path).stem} [{BY_KEY[s.codec].short}]{suffix}")


# mkvmerge's statistics of a track: they are not true for the converted one
STATISTICS = ("BPS", "NUMBER_OF_BYTES", "NUMBER_OF_FRAMES", "_STATISTICS_TAGS", "_STATISTICS_WRITING_APP",
              "_STATISTICS_WRITING_DATE_UTC")


def command(ffmpeg: str, m: Media, s: ConvertSettings, out: str, late: float = 0.0) -> list[str]:
    """``late``: ``codecs.lost_start`` of the tracks to convert, for the audio alone."""
    tracks, suffix = plan(m, s)
    c = BY_KEY[s.codec]
    chosen = {t.index: br for t, br in tracks}
    # +genpts: MPEG-PS / some AVI files have packets without timestamps
    cmd = [ffmpeg, "-y", "-hide_banner", "-v", "error", "-fflags", "+genpts", *FULL_LEVEL, "-i", m.path]
    if s.with_picture:
        cmd += ["-map", "0:v?" if suffix == ".mp4" else "0:V?", "-c:v", "copy"]    # MKV: a cover would become a video
    else:       # ffmpeg would also copy the film's title, tags and chapters
        cmd += ["-map_metadata:g", "-1", "-map_chapters", "-1"]
        cmd[1:1] = ["-itsoffset", f"{late:.3f}"]
    args, n = [], 0
    for t in m.tracks:
        if t.index not in chosen and s.with_picture:
            cmd += ["-map", f"0:a:{t.index}"]             # another language: stays as it is
            args += [f"-c:a:{n}", *stored_as(t.codec, suffix[1:], n)]
            n += 1
        elif t.index in chosen:
            cmd += ["-map", f"0:a:{t.index}"]
            br = chosen[t.index]
            if br == "copy":
                args += [f"-c:a:{n}", "copy"]
            else:
                ch = channels_out(t, s)
                info = {**vars(t), "channels": ch, "layout": t.layout if ch == t.channels else DOWNMIX[ch]}
                enc = [a.replace(":a:0", f":a:{n}") for a in encoder_args(c, br, info, suffix[1:])]
                if layout := missing_layout(vars(t)):     # encoders refuse it unnamed
                    enc += [f"-filter:a:{n}", f"channelmap=channel_layout={layout}"]
                if ch < t.channels:
                    layout, most = channel_plan(c, {"channels": t.channels})     # DTS, TrueHD: 5.1(side)
                    enc += [f"-ch_layout:a:{n}", layout if layout and most == ch else DOWNMIX[ch]]
                args += [f"-c:a:{n}", c.encoder, *enc, f"-metadata:s:a:{n}", f"encoder={APP_NAME}"]
                args += [x for tag in STATISTICS for x in (f"-metadata:s:a:{n}", f"{tag}=")]
            n += 1
            if s.with_picture and s.keep_original and br != "copy":
                cmd += ["-map", f"0:a:{t.index}"]
                args += [f"-c:a:{n}", *stored_as(t.codec, suffix[1:], n), f"-disposition:a:{n}", "0"]
                n += 1
    if suffix != ".mp4":
        cmd += ["-fflags", "+bitexact", "-metadata:s", "encoder="]     # no ffmpeg tags, as in the export
    cmd += args
    if s.with_picture:
        cmd += subtitle_args({"subs": m.subs}, suffix[1:])
    if suffix == ".mp4":
        cmd += ["-movflags", "+faststart"]
    return cmd + ["-progress", "pipe:1", "-nostats", out]
