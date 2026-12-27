"""Batch audio conversion: bitrate for the same quality, which tracks change, the ffmpeg command."""
from __future__ import annotations

import json
import shutil
import subprocess

import pytest

from synchron.core import convert as C

FFMPEG, FFPROBE = shutil.which("ffmpeg"), shutil.which("ffprobe")


def track(codec, kbit=None, channels=2, language="gre", index=0, profile=""):
    return C.Track(index, codec, profile, kbit and kbit * 1000, channels, "", 48000, language)


def test_downmix():
    m = C.Media("film.mkv", "h264", [track("ac3", 640, 6)], [], 0.0)
    s = C.ConvertSettings(codec="ac3", channels=2)
    assert C.plan(m, s)[0][0][1] == "224k"                  # stereo: the bitrate shrinks with the channels
    cmd = C.command("ffmpeg", m, s, "o.mkv")                # the same codec, but fewer channels: encoded
    assert cmd[cmd.index("-c:a:0") + 1] == "ac3" and cmd[cmd.index("-ch_layout:a:0") + 1] == "stereo"
    assert "channelmap=channel_layout=5.1" in cmd           # the file doesn't name its layout: encoders refuse it


def test_ac3_is_read_at_full_level():
    cmd = C.command("ffmpeg", C.Media("film.mkv", "h264", [track("ac3", 448)], [], 0.0), C.ConvertSettings("flac"), "o")
    assert cmd[cmd.index("-drc_scale") + 1] == "0" and cmd.index("-drc_scale") < cmd.index("-i")


def test_channel_choices():
    assert C.channel_choices("flac") == [8, 6, 2, 1]
    assert C.channel_choices("ac3") == [6, 2, 1]
    assert C.channel_choices("mp3") == [2, 1]
    assert C.channel_choices("aac-hev2") == [2]


def test_only_the_chosen_language_changes_and_the_same_codec_is_copied():
    m = C.Media("film.mp4", "h264", [track("aac", 256, index=0), track("ac3", 448, language="eng", index=1),
                                    track("ac3", 384, index=2)], [], 0.0)
    tracks, suffix = C.plan(m, C.ConvertSettings(codec="ac3", language="gre"))
    assert [(t.index, br) for t, br in tracks] == [(0, "448k"), (2, "copy")] and suffix == ".mp4"
    cmd = C.command("ffmpeg", m, C.ConvertSettings(codec="ac3", language="gre", keep_original=True), "o.mp4")
    assert cmd[cmd.index("-c:a:0") + 1] == "ac3" and cmd[cmd.index("-b:a:0") + 1] == "448k"
    assert [cmd[cmd.index(f"-c:a:{n}") + 1] for n in (1, 2, 3)] == ["copy"] * 3   # original, English, copied
    assert cmd[cmd.index("-disposition:a:1") + 1] == "0"


@pytest.mark.parametrize("profile,codec,bitrate", [
    ("LC", "aac-forced", "copy"),
    ("HE-AAC", "aac-forced", "160k"),       # not AAC-LC yet: encoded
    ("HE-AAC", "aac-he", "copy"),
])
def test_aac_is_copied_only_in_the_same_profile(profile, codec, bitrate):
    m = C.Media("film.mkv", "h264", [track("aac", 64, profile=profile)], [], 0.0)
    assert C.plan(m, C.ConvertSettings(codec=codec))[0][0][1] == bitrate


@pytest.mark.parametrize("path,codec,with_picture,suffix", [
    ("film.mp4", "flac", True, ".mp4"),
    ("film.mp4", "wavpack", True, ".mkv"),      # MP4 can't hold it
    ("film.avi", "ac3", True, ".mkv"),
    ("film.mp4", "ac3", False, ".mka"),
])
def test_output_format(path, codec, with_picture, suffix):
    m = C.Media(path, "h264", [track("aac", 256)], [], 0.0)
    assert C.plan(m, C.ConvertSettings(codec=codec, with_picture=with_picture))[1] == suffix


def test_subtitles_stay_with_the_picture_and_the_films_title_not_with_the_audio_alone():
    m = C.Media("film.mkv", "h264", [track("aac", 256)], ["subrip"], 0.0)
    film = C.command("ffmpeg", m, C.ConvertSettings(), "o.mkv")
    audio = C.command("ffmpeg", m, C.ConvertSettings(with_picture=False), "o.mka")
    assert film[film.index("0:s:0") + 1:film.index("0:s:0") + 3] == ["-c:s", "copy"] and "-map_metadata:g" not in film
    assert "0:s:0" not in audio and audio[audio.index("-map_metadata:g") + 1] == "-1"


def test_a_cover_does_not_become_a_video_in_mkv():
    def pictures(name):
        cmd = C.command("ffmpeg", C.Media(name, "h264", [track("aac", 256)], [], 0.0), C.ConvertSettings(), "o")
        return cmd[cmd.index("-map") + 1]
    assert pictures("film.mkv") == "0:V?" and pictures("film.mp4") == "0:v?"       # MP4 keeps it as a cover


@pytest.mark.skipif(not (FFMPEG and FFPROBE), reason="needs ffmpeg")
def test_real_conversion(tmp_path):
    src, out = tmp_path / "v.mkv", tmp_path / "o.mkv"
    subprocess.run([FFMPEG, "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc=s=160x120:r=25", "-f", "lavfi",
                    "-i", "sine", "-f", "lavfi", "-i", "sine=f=500", "-t", "2", "-map", "0", "-map", "1",
                    "-map", "2", "-c:v", "mpeg4", "-c:a", "aac", "-b:a", "256k", "-metadata:s:a:0", "language=gre",
                    "-metadata:s:a:1", "language=eng", str(src)], check=True)
    m = C.probe(str(src), FFPROBE)
    s = C.ConvertSettings(codec="ac3", language="gre", keep_original=True)
    subprocess.run(C.command(FFMPEG, m, s, str(out)), check=True, capture_output=True)
    info = json.loads(subprocess.run([FFPROBE, "-v", "error", "-show_entries", "stream=codec_name:stream_tags=language",
                                      "-of", "json", str(out)], capture_output=True, text=True, check=True).stdout)
    assert [(s["codec_name"], s.get("tags", {}).get("language")) for s in info["streams"]] == [
        ("mpeg4", None), ("ac3", "gre"), ("aac", "gre"), ("aac", "eng")]


def test_the_old_bitrate_is_not_left_on_the_converted_track():
    m = C.Media("film.mkv", "h264", [track("dts", 1509, language="eng"), track("aac", 256, index=1)], [], 0.0)
    cmd = C.command("ffmpeg", m, C.ConvertSettings("aac-forced", language="eng"), "o.mkv")
    assert [cmd[i - 1] for i, x in enumerate(cmd) if x == "BPS="] == ["-metadata:s:a:0"]       # not on the other one
