"""The fps boxes take only a number: a letter in them would silently count as 25 fps."""
from __future__ import annotations

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from synchron.config import load_config
from synchron.ui.window import MainWindow, fps_value


@pytest.mark.parametrize("typed, text, fps", [
    ("23.976c", "23.976", 23.976), ("23,976", "23,976", 23.976), ("c24", "24", 24), ("119.88", "119.88", 119.88),
    ("0", "", 25),
])
def test_only_a_number_is_typed(typed, text, fps):
    QApplication.instance() or QApplication([])
    w = MainWindow(load_config())
    box = w.video_fps
    w.fps_enable.setChecked(True)
    box.lineEdit().clear()
    QTest.keyClicks(box.lineEdit(), typed)
    assert box.currentText() == text and fps_value(text) == fps
    lines = box.count()
    QTest.keyClick(box.lineEdit(), Qt.Key.Key_Return)
    assert box.count() == lines and box.currentText() == text       # Enter doesn't add it to the list
    w.deleteLater()     # not close(): closeEvent saves to the user's real settings
