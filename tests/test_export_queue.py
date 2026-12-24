"""Export queue: projects are exported one by one with their own settings; what can't be exported is left out."""
from __future__ import annotations

import json
import shutil
import subprocess
from types import SimpleNamespace

import pytest
from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication, QMessageBox

from synchron.core.video_processor import Exporter
from synchron.models import ExportSettings, SyncProfile, SyncSettings
from synchron.persistence import project_store as ps
from synchron.ui import widgets
from synchron.ui.queue_dialog import QueueDialog

FFMPEG, FFPROBE = shutil.which("ffmpeg"), shutil.which("ffprobe")
TOOLS = SimpleNamespace(ffmpeg=FFMPEG, ffprobe=FFPROBE)
pytestmark = pytest.mark.skipif(not (FFMPEG and FFPROBE), reason="needs ffmpeg")


@pytest.fixture
def project(tmp_path):
    video, dub = tmp_path / "v.mkv", tmp_path / "dub.wav"
    subprocess.run([FFMPEG, "-v", "error", "-f", "lavfi", "-i", "testsrc=s=160x120:r=25", "-t", "2", "-c:v", "mpeg4",
                    str(video)], check=True)
    subprocess.run([FFMPEG, "-v", "error", "-f", "lavfi", "-i", "sine", "-t", "2", str(dub)], check=True)

    def make(name, codec, container="mkv", video=video) -> str:
        p = SyncProfile(video_path=str(video), audio_path=str(dub), sync=SyncSettings(offset_ms=100),
                        export=ExportSettings(container=container, audio_codec=codec, copy_offset_only=False))
        return str(ps.save_profile(p, tmp_path / name))
    return make


@pytest.fixture
def queue(tmp_path, monkeypatch):
    QApplication.instance() or QApplication([])
    monkeypatch.setattr(widgets, "_settings", QSettings(str(tmp_path / "s.ini"), QSettings.Format.IniFormat))
    monkeypatch.setattr(QMessageBox, "information", lambda *a: None)
    d = QueueDialog(None, TOOLS, "ffmpeg", lambda: ("open", SyncProfile()))
    d._folder = str(tmp_path / "out")
    (tmp_path / "out").mkdir()
    yield d
    d.deleteLater()


def codecs_in(folder) -> dict[str, list[str]]:
    return {f.name: subprocess.run([FFPROBE, "-v", "error", "-show_entries", "stream=codec_name", "-of", "csv=p=0",
                                    str(f)], capture_output=True, text=True).stdout.split() for f in folder.iterdir()}


def run(d) -> None:
    """In this thread; finished projects are reported as from the real one."""
    w = d._new_worker()
    d._done, d._failed, d._count = 0, [], len(w._jobs)
    w.finished_file.connect(d._file_done)
    w.run()


def test_each_project_keeps_its_settings_and_the_rest_go_on_after_a_failure(queue, project, tmp_path, monkeypatch):
    queue._add([project("a", "ac3"), project("b", "flac"), project("c", "mp3")])
    export = Exporter._export_base

    def fail_second(self, profile, *args):
        if profile.export.audio_codec == "flac":
            raise RuntimeError("disk full")
        return export(self, profile, *args)
    monkeypatch.setattr(Exporter, "_export_base", fail_second)
    run(queue)
    names = sorted(codecs_in(tmp_path / "out").values())
    assert names == [["mpeg4", "ac3"], ["mpeg4", "mp3"]]        # the same video: two names, nothing overwritten
    assert [f.split(": ")[1] for f in queue._failed] == ["disk full"]
    assert [i for i, _ in queue._waiting()] == [1]              # only that one is tried again


def test_what_cannot_be_exported_is_left_out_until_it_is_added_again(queue, project, tmp_path):
    path = project("a", "ac3", video=tmp_path / "gone.mkv")
    queue._add([path, project("b", "wavpack", container="mp4")])
    assert not queue._waiting() and not queue.start.isEnabled()
    project("a", "ac3")                                         # corrected and saved
    queue._add([path])
    assert [i for i, _ in queue._waiting()] == [0] and queue.files.topLevelItemCount() == 2


def test_stop_between_two_projects_starts_no_other(queue, project, tmp_path):
    queue._add([project("a", "ac3"), project("b", "flac")])
    w = queue._new_worker()
    w.finished_file.connect(lambda *_: w.stop())
    w.run()
    assert len(codecs_in(tmp_path / "out")) == 1


def test_a_project_of_the_earlier_builds_keeps_its_cuts(project):
    path = project("a", "ac3")
    doc = json.loads(open(path, encoding="utf-8").read())
    doc["mac"] = {"cuts": [{"src": 1.0, "gap_ms": 500}], "copy_offset_only": True}
    with open(path, "w", encoding="utf-8") as f:
        json.dump(doc, f)
    p = ps.load_profile(path)
    assert p.sync.cuts == [{"src": 1.0, "gap_ms": 500}] and p.export.copy_offset_only
