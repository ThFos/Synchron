"""Speed: typed with a point or a comma, in any language."""
from __future__ import annotations

import pytest
from PySide6.QtCore import Qt, QLocale
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from synchron.ui.widgets import SpeedSpin


@pytest.mark.parametrize("language", [QLocale.Language.Greek, QLocale.Language.English])
@pytest.mark.parametrize("typed", ["1.00500", "1,00500"])
def test_a_point_and_a_comma_are_the_same(language, typed):
    QApplication.instance() or QApplication([])
    s = SpeedSpin()
    s.setLocale(QLocale(language))
    s.setRange(0.25, 4.0)
    s.setDecimals(5)
    s.setValue(1.0)
    s.selectAll()
    QTest.keyClicks(s, typed)
    QTest.keyClick(s, Qt.Key.Key_Return)
    assert s.value() == pytest.approx(1.005)
