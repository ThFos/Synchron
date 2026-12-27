"""Export queue: projects are exported one by one with their own settings; what can't be exported is left out."""
from __future__ import annotations

import json
import shutil
import subprocess
import time
from types import SimpleNamespace

import pytest
from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication, QMessageBox

from synchron.config import load_config
from synchron.core.video_processor import Exporter
from synchron.models import ExportSettings, SyncProfile, SyncSettings
from synchron.persistence import project_store as ps
from synchron.ui import widgets
from synchron.ui.queue_dialog import QueueDialog
from synchron.ui.window import MainWindow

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
    d = QueueDialog(None, TOOLS, "ffmpeg", lambda: ("open", SyncProfile()), lambda: False)
    d._folder = str(tmp_path / "out")
    (tmp_path / "out").mkdir()
    yield d
    d.deleteLater()


def codecs_in(folder) -> dict[str, list[str]]:
    return {f.name: subprocess.run([FFPROBE, "-v", "error", "-show_entries", "stream=codec_name", "-of", "csv=p=0",
                                    str(f)], capture_output=True, text=True).stdout.split() for f in folder.iterdir()}


def run(d) -> None:
    """In this thread; finished projects are reported as from the real one."""
    w = d._new_worker(d._waiting())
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


def test_projects_that_are_not_saved_are_told_apart(queue):
    def add(video, dub, offset=0.0):
        queue._put(video, SyncProfile(video_path=video, audio_path=dub, sync=SyncSettings(offset_ms=offset)))
    add("S01/01.mkv", "a.wav")
    add("S02/01.mkv", "a.wav")
    add("S02/01.mkv", "b.wav")
    add("S01/01.mkv", "a.wav", 500)             # again, after a change
    assert [j.profile.sync.offset_ms for j in queue._jobs] == [500, 0, 0]


def test_stop_between_two_projects_starts_no_other(queue, project, tmp_path):
    queue._add([project("a", "ac3"), project("b", "flac")])
    w = queue._new_worker(queue._waiting())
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


def finish(d) -> None:
    """Start, and wait for the real thread."""
    d._start()
    end = time.monotonic() + 60
    while d.running() and time.monotonic() < end:
        QApplication.processEvents()
    assert not d.running()


def test_the_summary_names_the_projects_that_were_left_out(queue, project, tmp_path, monkeypatch):
    said = []
    monkeypatch.setattr(QMessageBox, "information", lambda parent, title, text: said.append(text))
    queue._add([project("a", "ac3"), project("b", "ac3", video=tmp_path / "gone.mkv")])
    finish(queue)
    summary, reason = said[0].split("\n\n")
    assert "Skipped: 1" in summary and reason.startswith("b.synchronproj: ") and "gone.mkv" in reason


def test_a_dub_that_was_replaced_is_read_again(queue, project, tmp_path):
    path = project("a", "auto")
    queue._add([path])
    assert "PCM" in queue._plan(queue._jobs[0].profile)[0]
    subprocess.run([FFMPEG, "-v", "error", "-y", "-f", "lavfi", "-i", "sine", "-t", "2", "-c:a", "ac3", "-f", "ac3",
                    str(tmp_path / "dub.wav")], check=True)
    queue._add([path])
    assert "AC3" in queue._plan(queue._jobs[0].profile)[0]


@pytest.mark.parametrize("damaged", ["v.mkv", "dub.wav"])
def test_a_damaged_file_is_left_out(queue, project, tmp_path, damaged):
    path = project("a", "ac3")
    (tmp_path / damaged).write_bytes(b"x" * 5000)
    queue._add([path])
    assert not queue._waiting()


def test_files_that_were_moved_before_the_start(queue, project, tmp_path):
    queue._add([project("a", "ac3")])
    (tmp_path / "dub.wav").rename(tmp_path / "moved.wav")
    queue._start()
    assert not queue.running() and not queue.start.isEnabled()


def test_the_queue_waits_for_the_export_of_the_window(queue, project, monkeypatch):
    said = []
    monkeypatch.setattr(QMessageBox, "warning", lambda *a: said.append(a[-1]))
    queue._add([project("a", "ac3")])
    queue._exporting = lambda: True
    queue._start()
    assert len(said) == 1 and not queue.running()


@pytest.fixture
def window():
    QApplication.instance() or QApplication([])
    w = MainWindow(load_config())
    w._autosave.timeout.disconnect()
    w._error = pytest.fail
    yield w
    w.deleteLater()


def test_the_window_exports_nothing_while_the_queue_runs(window, monkeypatch):
    said = []
    window._error = said.append
    monkeypatch.setattr(window, "collect_profile", lambda: SyncProfile(video_path="v.mkv", audio_path="d.ac3"))
    window.open_queue()
    assert window._profile_to_export()
    window._queue._worker = object()
    assert window._profile_to_export() is None and len(said) == 1
    window._queue._worker = None
    window._queue.close()


def test_a_project_that_is_not_saved_has_the_path_of_its_video(window):
    window.open_queue()
    assert window._queue._open_project()[0] == "Untitled"
    window.profile.video_path = "S01/01.mkv"
    assert window._queue._open_project()[0] == "S01/01.mkv"
    window._queue.close()


def test_closing_the_queue_keeps_its_list(window, project):
    window.open_queue()
    window._queue._add([project("a", "ac3")])
    window._queue.close()
    window.open_queue()
    assert window._queue.isVisible() and window._queue.files.topLevelItemCount() == 1
    window._queue.close()
