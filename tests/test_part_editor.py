"""The parts of the dub on the waveform: drawing them, dragging, deleting and joining them with the mouse and keys."""
from __future__ import annotations

import os
import shutil
import time
import wave

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import numpy as np
import pytest
from PySide6.QtCore import QEvent, QPoint, QPointF, QSettings, Qt
from PySide6.QtGui import QContextMenuEvent, QEnterEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QMenu

from synchron.config import load_config
from synchron.core.cuts import place_parts
from synchron.gui.hdwave import HD
from synchron.gui.waveform_widget import WaveformCanvas
from synchron.i18n import lang
from synchron.models import MediaInfo
from synchron.ui.window import MainWindow

LEFT, ALT, NONE = Qt.MouseButton.LeftButton, Qt.KeyboardModifier.AltModifier, Qt.KeyboardModifier.NoModifier


@pytest.fixture
def window(tmp_path):
    """A dub of 30 s with cuts at 10 and 20 s, on a waveform of 10 pixels per second."""
    QApplication.instance() or QApplication([])
    w = MainWindow(load_config())
    w._autosave.timeout.disconnect()
    w.settings = QSettings(str(tmp_path / "s.ini"), QSettings.Format.IniFormat)     # not the user's
    w._render_preview = lambda: None
    w.profile.audio_path = "d.wav"
    w.video_info = MediaInfo("v", duration=60.0)
    w.dub_info = MediaInfo("d", duration=30.0, has_audio=True)
    w._dub_hd = HD(np.sin(np.arange(30 * 1000) * 0.7) * 0.8, 1000)
    canvas = w.waveform.canvas
    canvas.setParent(None)
    canvas.resize(600, 200)
    w.waveform.set_detail("dub", w._dub_hd)
    w.waveform.set_dub_waveform(w._dub_hd.api_peaks(2000), 30.0)
    w.waveform.set_video_waveform(np.zeros(100, dtype=np.float32), 60.0)
    w._add_cut(10.0, 0)
    w._add_cut(20.0, 0)
    w._hist_reset()
    yield w
    canvas.setParent(w.waveform)
    w.deleteLater()     # not close(): closeEvent saves to the user's real settings


def starts(w):
    return [round(w._dub().at(p.start), 2) for p in w._dub().parts()]


def drag(w, start_s: float, end_s: float, keys=NONE):
    c = w.waveform.canvas
    a, b = QPoint(int(start_s * 10), 150), QPoint(int(end_s * 10), 150)
    QTest.mousePress(c, LEFT, keys, a)
    for x in (a.x() + (b.x() - a.x()) // 2, b.x()):
        QTest.mouseMove(c, QPoint(x, 150))
    QTest.mouseRelease(c, LEFT, keys, b)


def orange(w, sec: float) -> int:
    """Pixels in the colour of an overlap, in a second of the dub's lane."""
    image = w.waveform.canvas.grab().toImage()
    colors = [image.pixelColor(x, y) for x in range(int(sec * 10), int(sec * 10) + 10) for y in range(110, 190)]
    return sum(c.red() > c.blue() + 40 for c in colors)


# ------------------------------------------------------------------ dragging
def test_a_part_moves_alone_and_undo_brings_it_back(window):
    drag(window, 15, 18)
    assert starts(window) == [0, 13, 20]
    assert window.parts.index == 1 and window.offset_spin.value() == 0
    window.undo()
    assert starts(window) == [0, 10, 20]


def test_with_alt_everything_after_it_moves_too(window):
    drag(window, 15, 18, ALT)
    assert starts(window) == [0, 13, 23]


def test_the_first_part_moves_with_the_offset(window):
    drag(window, 5, 3)
    assert starts(window) == [-2, 10, 20] and window.offset_spin.value() == -2000
    window.undo()
    assert starts(window) == [0, 10, 20] and window.offset_spin.value() == 0


def test_beside_the_parts_the_whole_dub_moves(window):
    drag(window, 45, 47)
    assert starts(window) == [2, 12, 22]


def test_locked_against_the_mouse(window):
    window.lock_btn.setChecked(True)
    drag(window, 15, 18)
    assert starts(window) == [0, 10, 20]


def test_a_click_chooses_the_part_and_goes_there(window):
    QTest.mouseClick(window.waveform.canvas, LEFT, NONE, QPoint(250, 150))
    assert window.parts.index == 2 and window._playhead() == pytest.approx(25)
    assert not window.part_box.isHidden() and "3" in window.part_box.title.text()


def test_without_cuts_a_drag_changes_the_offset(window):
    window._clear_cuts()
    drag(window, 15, 18)
    assert window.offset_spin.value() == pytest.approx(3000)
    assert window.waveform.canvas._parts == [] and window.part_box.isHidden()


@pytest.mark.parametrize("code", ["el", "en"])
def test_a_cut_is_not_one_long_line(window, code):
    """It was wider than the right panel, and the right side of every card was cut off."""
    before = lang.code
    lang.set(code)
    try:
        window.dub_info.duration = 7200.0                   # a long film: long times
        window._dub_hd = None
        window._set_cuts([{"src": 5000.0, "gap_ms": -100000}, {"src": 5050.0, "gap_ms": 100000}])
        assert len(window._cut_rows) == 2
        for pos, spin in window._cut_rows:                  # not in pixels: the fonts are not those of the app
            row, buttons = pos.parentWidget(), 2 * 48
            assert row.minimumSizeHint().width() < (pos.minimumSizeHint().width() + spin.minimumSizeHint().width()
                                                    + buttons)
    finally:
        lang.set(before)


# ------------------------------------------------------------------ overlap
def test_an_overlap_is_shown_and_explained(window):
    assert not orange(window, 21)
    drag(window, 15, 18)                                    # part 2 now covers 3 s of part 3
    assert orange(window, 21) > 100 and not orange(window, 27)
    assert "3.00" in window.part_box.note.text()
    assert "⚠" in window._cut_rows[1][1].prefix() and "3.00" in window._cut_rows[1][1].toolTip()
    drag(window, 18, 15)
    assert not orange(window, 21) and window.part_box.note.isHidden()


# ------------------------------------------------------------------ deleting, joining
def test_delete_and_bring_back(window):
    window.parts.choose(1)
    window.parts.delete()
    assert window.cuts[0].get("muted") and starts(window) == [0, 10, 20]
    window.parts.delete()                                   # the key again: nothing more to delete
    assert window.cuts[0].get("muted")
    window.part_box.toggle_btn.click()
    assert not window.cuts[0].get("muted")


def test_the_last_part_heard_is_not_deleted(window):
    for i in (0, 1, 2):
        window.parts.choose(i)
        window.parts.delete()
    assert [p.heard for p in window._dub().parts()] == [False, False, True]
    assert window.statusBar().currentMessage()


def test_the_rows_and_the_first_part(window):
    """A silent first part has an entry of its own in the cuts, which is not a row."""
    window.parts.choose(0)
    window.parts.delete()
    assert len(window.cuts) == 3 and len(window._cut_rows) == 2
    window._cut_rows[1][1].setValue(500)
    assert starts(window) == [0, 10, 20.5]
    window._join_part(2)
    assert [c["src"] for c in window.cuts] == [0, 10] and len(window._cut_rows) == 1
    assert window.parts.index == 1


def test_the_menu(window, monkeypatch):
    shown = []
    monkeypatch.setattr(QMenu, "popup", lambda self, _where: shown.append([a for a in self.actions()]))
    canvas = window.waveform.canvas

    def right_click(x):
        at = QPoint(x, 150)
        QApplication.sendEvent(canvas, QContextMenuEvent(QContextMenuEvent.Reason.Mouse, at, at))
    right_click(550)                                        # nothing there
    assert not shown
    right_click(50)
    right_click(150)
    assert [len(actions) for actions in shown] == [1, 2] and window.parts.index == 1
    shown[1][1].trigger()
    assert [c["src"] for c in window.cuts] == [20]


# ------------------------------------------------------------------ projects
@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="needs ffmpeg")
def test_the_parts_come_back_with_the_project(window, tmp_path):
    def sound(name):
        with wave.open(str(tmp_path / name), "wb") as f:
            f.setnchannels(1)
            f.setsampwidth(2)
            f.setframerate(8000)
            f.writeframes((np.sin(np.arange(30 * 8000) * 0.3) * 9000).astype("<i2").tobytes())
        return (tmp_path / name).as_posix()

    def drawn():
        end = time.monotonic() + 20
        while window._dub_hd is None and time.monotonic() < end:
            QApplication.processEvents()
            time.sleep(0.01)
        return [(round(p.start, 2), p.muted) for p in window.waveform.canvas._parts]
    window.set_dub(sound("a.wav"))
    drawn()
    window._add_cut(10.0, 0)
    window._add_cut(20.0, 2000)
    window.parts.choose(0)
    window.parts.delete()
    project = str(tmp_path / "p.synchronproj")
    window._write_project(project)
    parts = [(0, True), (10, False), (22, False)]
    assert drawn() == parts
    window._reset()
    assert window.waveform.canvas._parts == [] and window.part_box.isHidden()
    assert window.open_project(project, ask=False)
    assert drawn() == parts and len(window._cut_rows) == 2
    window.set_dub(sound("b.wav"))                          # cuts belong to the previous dub
    assert drawn() == [] and window.cuts == [] and window._cut_rows == []


# ------------------------------------------------------------------ drawing
def test_the_row_under_the_mouse_lights_its_part(window):
    row = window.cut_list_layout.itemAt(0).widget()
    QApplication.sendEvent(row, QEnterEvent(QPointF(1, 1), QPointF(1, 1), QPointF(1, 1)))
    assert window.waveform.canvas._lit == 1
    QApplication.sendEvent(row, QEvent(QEvent.Type.Leave))
    assert window.waveform.canvas._lit == -1


def test_every_part_is_drawn_where_it_is():
    QApplication.instance() or QApplication([])
    c = WaveformCanvas()
    c.resize(600, 200)
    c.set_dub_waveform(np.ones(3000, dtype=np.float32), 30.0)
    c.set_video_waveform(np.zeros(100, dtype=np.float32), 60.0)
    c.set_parts(place_parts([{"src": 10, "gap_ms": 5000}, {"src": 20, "gap_ms": 0, "muted": True}], 1.0, 30.0))
    image = c.grab().toImage()
    blue = [image.pixelColor(int(s * 10), 160).blue() for s in (5, 12.5, 20, 30, 40)]  # below the labels
    assert blue[0] > 200 and blue[2] > 200                  # heard: 0-10 and 15-25
    assert max(blue[1], blue[3], blue[4]) < 130             # the gap, the deleted part, after the dub
    assert [c.part_at(s) for s in (5, 12.5, 20, 30, 40)] == [0, None, 1, 2, None]


def test_the_picture_stays_when_the_window_gets_smaller(window):
    window._new_waveform()                                  # as for a new project
    split = window.editor_split
    window.pages.setCurrentWidget(split)
    window.resize(1280, 1400)
    window.show()
    QApplication.processEvents()
    split.setSizes([split.height() // 2] * 2)
    window.resize(1280, 830)
    QApplication.processEvents()
    picture, waveform = split.sizes()
    assert picture == pytest.approx(waveform, abs=10)
