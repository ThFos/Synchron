"""Unit tests for synchron.core.codecs — pure logic, no ffmpeg needed (probes are faked)."""
from __future__ import annotations

import pytest

from synchron.core import codecs as C
from synchron.core.ffmpeg_utils import FFTools, encoder_failed, error_from_stderr, progress_bytes, progress_seconds
from synchron.core.sync_engine import build_plan
from synchron.core.video_processor import Exporter
from synchron.models import ExportSettings, SyncProfile, SyncSettings

PLAIN = build_plan(SyncSettings(offset_ms=300))
SPEED = build_plan(SyncSettings(offset_ms=300, enable_time_stretch=True, stretch_factor=1.01))


def info(codec="ac3", channels=2, layout="stereo", bitrate=192000, profile="", rate=48000, delay=0.0):
    return {"codec": codec, "profile": profile, "bitrate": bitrate, "channels": channels,
            "layout": layout, "rate": rate, "delay": delay}


@pytest.fixture
def dub(monkeypatch):
    """Fake what ffprobe says about the dub: dub(info(...))."""
    def set_info(value):
        monkeypatch.setattr(C, "probe_audio", lambda path, ffprobe, track=0: value)
    return set_info


# ------------------------------------------------------------------ helpers
@pytest.mark.parametrize("value,expected", [
    ("192k", 192), ("192", 192), ("192K", 192), (" 96 kbps ", 96), (192000, 192), (128, 128),
    ("320000", 320), ("abc", None), (None, None), ("0", None),
])
def test_kbps(value, expected):
    assert C.kbps(value) == expected


def test_at_least_and_is_mp4():
    assert C.at_least("64k", 128) == "128k"
    assert C.at_least("192k", 128) == "192k"
    assert C.at_least(None, 128) is None
    assert C.is_mp4("mp4") and C.is_mp4("MP4") and C.is_mp4(None) and not C.is_mp4("mkv")


def test_fit_bitrate_snaps_clamps_and_skips_lossless():
    assert C.fit_bitrate(C.BY_KEY["ac3"], "200k") == "192k"          # nearest AC3 rate
    assert C.fit_bitrate(C.BY_KEY["ac3"], 700000) == "640k"           # AC3 tops out at 640k
    assert C.fit_bitrate(C.BY_KEY["mp3"], "1000k") == "320k"
    assert C.fit_bitrate(C.BY_KEY["aac-mf"], "100k") == "96k"         # Windows MF fixed rates
    assert C.fit_bitrate(C.BY_KEY["opus"], "900k") == "510k"
    assert C.fit_bitrate(C.BY_KEY["eac3"], "garbage") == "192k"       # unreadable -> fallback
    assert C.fit_bitrate(C.BY_KEY["flac"], "192k") is None


@pytest.mark.parametrize("name,profile,key", [
    ("aac", "LC", "aac-at"), ("aac", "HE-AAC", "aac-he"), ("aac", "HE-AACv2", "aac-hev2"),
    ("ac3", "", "ac3"), ("dts", "", "dts"), ("pcm_s16le", "", "pcm16"), ("pcm_s24le", "", "pcm24"),
    ("pcm_f32le", "", "pcm32f"), ("wmav2", "", None),
])
def test_dub_codec(name, profile, key):
    assert C._dub_codec(name, profile) == key


def test_describe_audio():
    assert C.describe_audio(info("aac", 6, "5.1", 384000, "HE-AAC")) == "AAC (HE-AAC) 384k · 5.1"
    assert C.describe_audio(info("ac3", 2, "stereo", None)) == "AC3"
    assert C.describe_audio(None) is None


# ------------------------------------------------------------------ the decision
def test_offset_only_copies(dub):
    dub(info("aac"))
    d = C.audio_decision("dub", ExportSettings(container="mp4", audio_codec="auto"), PLAIN, False, "ffprobe")
    assert (d.mode, d.why) == ("copy", "offset")


def test_speed_change_reencodes_same_codec(dub):
    dub(info("ac3", bitrate=448000))
    d = C.audio_decision("dub", ExportSettings(container="mkv", audio_codec="auto"), SPEED, False, "ffprobe")
    assert (d.mode, d.codec.key, d.bitrate, d.why) == ("encode", "ac3", "448k", "speed")


def test_cuts_force_encoding(dub):
    dub(info("ac3"))
    d = C.audio_decision("dub", ExportSettings(container="mkv", audio_codec="auto"), PLAIN, True, "ffprobe")
    assert (d.mode, d.why) == ("encode", "cuts")


def test_he_aac_outside_macos_becomes_lc_with_enough_bitrate(dub, monkeypatch):
    monkeypatch.setattr(C.sys, "platform", "win32")
    dub(info("aac", profile="HE-AAC", bitrate=48000))
    d = C.audio_decision("dub", ExportSettings(container="mp4", audio_codec="auto"), SPEED, False, "ffprobe")
    assert (d.codec.key, d.bitrate) == ("aac-forced", "128k")


def test_aac_on_macos_uses_coreaudio(dub, monkeypatch):
    monkeypatch.setattr(C.sys, "platform", "darwin")
    dub(info("aac", profile="LC", bitrate=160000))
    d = C.audio_decision("dub", ExportSettings(container="mp4", audio_codec="auto"), SPEED, False, "ffprobe")
    assert (d.codec.key, d.bitrate) == ("aac-at", "160k")


def test_chosen_codec_copies_only_when_allowed(dub):
    dub(info("ac3"))
    ex = ExportSettings(container="mkv", audio_codec="eac3", copy_offset_only=True)
    assert C.audio_decision("dub", ex, PLAIN, False, "ffprobe").mode == "copy"
    ex.copy_offset_only = False
    d = C.audio_decision("dub", ex, PLAIN, False, "ffprobe")
    assert (d.mode, d.codec.key, d.why) == ("encode", "eac3", "chosen")


def test_codec_mp4_cannot_hold_is_refused(dub):
    dub(info("ac3"))
    d = C.audio_decision("dub", ExportSettings(container="mp4", audio_codec="wavpack"), SPEED, False, "ffprobe")
    assert d.mode == "refused"


def test_unreadable_dub_falls_back_to_eac3(dub):
    dub(None)
    d = C.audio_decision("dub", ExportSettings(container="mp4", audio_codec="auto"), PLAIN, False, "ffprobe")
    assert (d.mode, d.codec.key, d.why) == ("encode", "eac3", "unknown")


def test_codec_mp4_cannot_copy_is_reencoded(dub):
    dub(info("wmav2"))
    d = C.audio_decision("dub", ExportSettings(container="mp4", audio_codec="auto"), PLAIN, False, "ffprobe")
    assert (d.mode, d.codec.key, d.why) == ("encode", "eac3", "container")


def test_classic_codec_names_are_legacy(dub):
    dub(info("ac3"))
    d = C.audio_decision("dub", ExportSettings(container="mp4", audio_codec="aac"), PLAIN, False, "ffprobe")
    assert d.mode == "legacy"


# ------------------------------------------------------------------ channels
@pytest.mark.parametrize("key,ch,layout,expected", [
    ("ac3", 8, "7.1", ("5.1(side)", 6)),        # 7.1 -> proper 5.1 with LFE (not 5.0)
    ("ac3", 6, "5.1(side)", (None, 6)),
    ("mp3", 6, "5.1", ("stereo", 2)),
    ("mp3", 1, "mono", (None, 1)),
    ("aac-hev2", 1, "mono", ("stereo", 2)),     # parametric stereo needs two channels
    ("aac-forced", 6, "5.1(side)", ("5.1", 6)),
    ("aac-forced", 8, "7.1", (None, 8)),
    ("opus", 6, "5.1(side)", ("5.1", 6)),
    ("alac", 8, "7.1", ("5.1", 6)),
    ("flac", 8, "7.1", (None, 8)),
])
def test_channel_plan(key, ch, layout, expected):
    assert C.channel_plan(C.BY_KEY[key], info(channels=ch, layout=layout)) == expected


def test_missing_layout():
    assert C.missing_layout(info(channels=6, layout="")) == "5.1"
    assert C.missing_layout(info(channels=6, layout="6 channels")) == "5.1"
    assert not C.missing_layout(info(channels=6, layout="5.1"))
    assert not C.missing_layout(info(channels=2, layout=""))


def test_encoder_args():
    assert C.encoder_args(C.BY_KEY["ac3"], "448k", info(channels=8, layout="7.1"), "mkv") == \
        ["-b:a:0", "448k", "-ch_layout:a:0", "5.1(side)"]
    assert C.encoder_args(C.BY_KEY["vorbis"], "256k", info(channels=1, layout="mono"), "mkv") == \
        ["-q:a:0", "10.0"]                                   # quality mode, per-channel rate
    assert C.encoder_args(C.BY_KEY["dts"], "448k", info(channels=6, layout="5.1"), "mkv")[:2] == \
        ["-b:a:0", "768k"]                                   # DTS won't open lower
    assert "-ar:a:0" in C.encoder_args(C.BY_KEY["mp2"], "224k", info(rate=22050), "mkv")
    assert C.encoder_args(C.BY_KEY["truehd"], None, info(), "mkv") == ["-strict", "-2"]
    assert C.encoder_args(C.BY_KEY["pcm16"], None, info(), "mp4") == ["-strict", "-2"]


# ------------------------------------------------------------------ tracks
VINFO = {"vcodec": "h264", "audio": [{"codec": "ac3", "channels": 6, "title": "English"},
                                     {"codec": "pcm_s16le", "channels": 8, "title": ""}],
         "subs": ["subrip", "hdmv_pgs_subtitle"]}


def test_original_tracks():
    mkv = C.original_tracks(VINFO, "mkv")
    assert [(t.index, t.codec_args, t.title) for t in mkv] == [(0, ["copy"], "English"), (1, ["copy"], "Original")]
    mp4 = C.original_tracks(VINFO, "mp4")
    assert mp4[0].codec_args == ["copy"]
    assert mp4[1].codec_args == ["aac", "-b:a:2", "384k", "-ac:a:2", "6"]   # PCM can't go in MP4


def test_subtitle_args():
    fonts = ["-map", "0:t?", "-c:t", "copy"]
    assert C.subtitle_args(VINFO, "mkv") == ["-map", "0:s:0", "-map", "0:s:1", "-c:s", "copy", *fonts]
    assert C.subtitle_args({"subs": ["dvb_teletext", "mov_text"]}, "mkv") == \
        ["-map", "0:s:1", "-c:s", "copy", "-c:s:0", "srt", *fonts]      # MKV can't hold them as they are
    assert C.subtitle_args(VINFO, "mp4") == ["-map", "0:s:0", "-c:s", "mov_text"]   # text subs only
    assert C.subtitle_args({"subs": []}, "mkv") == []


# ------------------------------------------------------------------ the ffmpeg command
@pytest.fixture
def exporter():
    return Exporter(FFTools("ffmpeg", "ffprobe"), stretch_backend="ffmpeg")


def profile(**export):
    return SyncProfile(video_path="v.mp4", audio_path="d.ac3", sync=SyncSettings(offset_ms=300),
                       export=ExportSettings(**export))


def test_copy_command(exporter):
    cmd = exporter._build_base_command(profile(container="mkv"), "out.mkv", None,
                                       audio=C.AudioOut(copy=True, shift_ms=300))
    assert cmd[cmd.index("d.ac3") - 3:cmd.index("d.ac3") + 1] == ["-itsoffset", "0.300", "-i", "d.ac3"]
    assert "-filter_complex" not in cmd
    assert cmd[cmd.index("-c:a:0") + 1] == "copy" and "1:a:0" in cmd


def test_encode_command_with_tracks_and_subs(exporter):
    audio = C.AudioOut(copy=False, encoder="eac3", args=["-b:a:0", "640k"])
    originals = C.original_tracks(VINFO, "mkv")
    cmd = exporter._build_base_command(profile(container="mkv", keep_original_audio=True), "out.mkv", None,
                                       audio=audio, originals=originals,
                                       subtitle_args=C.subtitle_args(VINFO, "mkv"))
    fc = cmd[cmd.index("-filter_complex") + 1]
    assert fc.startswith("[1:a:0]asetpts=N/SR/TB,adelay=300")
    assert cmd[cmd.index("-c:a:0"):cmd.index("-c:a:0") + 4] == ["-c:a:0", "eac3", "-b:a:0", "640k"]
    assert ["-map", "0:a:0?", "-map", "0:a:1?"] == cmd[cmd.index("0:a:0?") - 1:cmd.index("0:a:1?") + 1]
    assert "title=English" in cmd and "-c:s" in cmd and cmd[-1] == "out.mkv"


def test_classic_command_is_unchanged_without_audio(exporter):
    cmd = exporter._build_base_command(profile(container="mp4", keep_original_audio=True), "out.mp4", None)
    assert cmd[cmd.index("-c:a:0") + 1:cmd.index("-c:a:0") + 4] == ["aac", "-b:a:0", "192k"]
    assert "-c:a:1" in cmd and "-movflags" in cmd


def test_build_command_refuses_what_mp4_cannot_hold(exporter, dub, monkeypatch):
    dub(info("ac3"))
    monkeypatch.setattr(C, "probe_video", lambda path, ffprobe, track=0: {"vcodec": "h264", "audio": [], "subs": []})
    # offset only + copy allowed: the dub is copied, so the chosen codec doesn't matter
    C.build_command(exporter, profile(container="mp4", audio_codec="wavpack"), "o.mp4", None)
    with pytest.raises(ValueError, match="MP4"):
        C.build_command(exporter, profile(container="mp4", audio_codec="wavpack", copy_offset_only=False),
                        "o.mp4", None)
    monkeypatch.setattr(C, "probe_video", lambda path, ffprobe, track=0: {"vcodec": "wmv2", "audio": [], "subs": []})
    with pytest.raises(ValueError, match="WMV2"):
        C.build_command(exporter, profile(container="mp4", audio_codec="auto"), "o.mp4", None)


def test_build_command_copies_and_compensates_delay(exporter, dub, monkeypatch):
    dub(info("ac3", delay=0.5))
    monkeypatch.setattr(C, "probe_video", lambda path, ffprobe, track=0: {"vcodec": "h264", "audio": [], "subs": []})
    cmd = C.build_command(exporter, profile(container="mkv", audio_codec="auto"), "o.mkv", None)
    assert ["-itsoffset", "-0.200"] == cmd[cmd.index("d.ac3") - 3:cmd.index("d.ac3") - 1]   # 300 ms - 500 ms


# ------------------------------------------------------------------ ffmpeg helpers
def test_encoder_failed():
    err = "[h264_nvenc @ 0x1] OpenEncodeSessionEx failed: unsupported device (2)\nError while opening encoder"
    assert encoder_failed(err, ("h264_nvenc",))
    assert not encoder_failed(err, ("aac_at",))
    assert not encoder_failed("No space left on device", ("h264_nvenc",))
    assert not encoder_failed("The video (WMV2) can't be copied into MP4.", ("h264_nvenc",))


def test_error_from_stderr_and_progress():
    e = error_from_stderr("line one\n[aac_at @ 1] Error while opening encoder\nConversion failed!\n")
    assert str(e) == "[aac_at @ 1] Error while opening encoder" and "line one" in e.details
    assert progress_seconds("out_time_ms=1500000") == 1.5
    assert progress_seconds("frame=10") is None
    assert progress_bytes("total_size=2048") == 2048
    assert progress_bytes("total_size=N/A") is None and progress_bytes("out_time_ms=5") is None


def test_apples_aac_profiles_are_numbers():
    """FFmpeg 7 and newer refuse their names ("aac_he") for aac_at; the numbers work in every version."""
    profiles = {c.key: c.extra[c.extra.index("-profile:a:0") + 1] for c in C.CODECS if "-profile:a:0" in c.extra}
    assert profiles == {"aac-he": "4", "aac-hev2": "28", "aac-ld": "22", "aac-eld": "38"}


@pytest.mark.parametrize("subs, transcode, by_size", [(["subrip"], False, True), ([], False, False),
                                                      (["subrip"], True, False)])
def test_the_bar_of_an_export_with_subtitles_goes_by_size(
        tmp_path, monkeypatch, exporter, dub, subs, transcode, by_size):
    video, sizes = tmp_path / "v.mkv", []
    video.write_bytes(b"x" * 500)
    dub(info())
    monkeypatch.setattr(C, "probe_video", lambda path, ffprobe: {"vcodec": "h264", "hdr": False, "audio": [],
                                                                   "subs": subs})
    monkeypatch.setattr(exporter, "_run_with_progress", lambda cmd, cb, total, size: sizes.append(size))
    exporter._export_base(SyncProfile(video_path=str(video), audio_path="d.ac3", export=ExportSettings(
        container="mkv", audio_codec="ac3", transcode_video=transcode)), "out.mkv")
    assert sizes == [500 if by_size else 0]
