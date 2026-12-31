"""Numbers: typed with a point or a comma, in any language."""
from __future__ import annotations

import pytest
from PySide6.QtCore import QLocale, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from synchron.ui.widgets import ShiftSpin


@pytest.mark.parametrize("language", [QLocale.Language.Greek, QLocale.Language.English])
@pytest.mark.parametrize("typed, decimals, value", [
    ("1.00500", 5, 1.005), ("1,00500", 5, 1.005),
    ("832.8", 1, 832.8), ("832,8", 1, 832.8), ("-832.8", 1, -832.8), ("1500", 1, 1500),
])
def test_a_point_and_a_comma_are_the_same(language, typed, decimals, value):
    QApplication.instance() or QApplication([])
    s = ShiftSpin()
    s.setLocale(QLocale(language))
    s.setRange(-36_000_000, 36_000_000)
    s.setDecimals(decimals)
    s.setSuffix(" ms")
    s.selectAll()
    QTest.keyClicks(s, typed)
    QTest.keyClick(s, Qt.Key.Key_Return)
    assert s.value() == pytest.approx(value)
