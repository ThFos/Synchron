"""A double click takes a slider back to its usual value, and a click outside a box ends the typing in it."""
from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QPoint, QSettings, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from synchron.config import load_config
from synchron.gui.player_widget import ResetSlider
from synchron.ui.window import MainWindow

LEFT = Qt.MouseButton.LeftButton


def test_a_double_click_takes_the_slider_back():
    QApplication.instance() or QApplication([])
    s = ResetSlider(0, 100, 90)
    s.setValue(20)
    QTest.mouseDClick(s, LEFT)
    assert s.value() == 90


def test_a_click_on_the_waveform_ends_the_typing(tmp_path):
    app = QApplication.instance() or QApplication([])
    w = MainWindow(load_config())
    w._autosave.timeout.disconnect()
    w.settings = QSettings(str(tmp_path / "s.ini"), QSettings.Format.IniFormat)     # not the user's
    w.pages.setCurrentIndex(1)
    w.show()
    w.activateWindow()
    app.processEvents()
    box = w.offset_spin
    box.setFocus()
    box.selectAll()
    QTest.keyClicks(box, "250")
    QTest.mouseClick(w.waveform.canvas, LEFT, pos=QPoint(50, 10))
    assert box.value() == 250 and not box.hasFocus() and app.focusWidget() is w.main_split
    w.hide()
    w.deleteLater()     # not close(): closeEvent saves to the user's real settings
