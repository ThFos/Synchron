"""Speed: 5 decimals; arrows step 0.0001, with Shift 0.001."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from synchron.ui.widgets import ShiftSpin


def test_arrows_and_shift_arrows():
    QApplication.instance() or QApplication([])
    s = ShiftSpin()
    s.setRange(0.25, 4.0)
    s.setDecimals(5)
    s.setSingleStep(0.0001)
    s.setValue(1.0)
    QTest.keyClick(s, Qt.Key.Key_Up)
    assert round(s.value(), 5) == 1.0001
    QTest.keyClick(s, Qt.Key.Key_Up, Qt.KeyboardModifier.ShiftModifier)
    assert round(s.value(), 5) == 1.0011
    QTest.keyClick(s, Qt.Key.Key_Down, Qt.KeyboardModifier.ShiftModifier)
    assert round(s.value(), 5) == 1.0001
    s.setValue(1.00012)
    assert s.text().replace(",", ".") == "1.00012"
