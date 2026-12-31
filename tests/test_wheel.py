"""The wheel over a number or a drop-down scrolls the panel; a number changes only after a click in it."""
from __future__ import annotations

from PySide6.QtCore import QPoint, QPointF
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QScrollArea, QVBoxLayout, QWidget

from synchron.ui.widgets import ComboBox, ShiftSpin, WholeSpin


def wheel(widget):
    window = widget.window()
    centre = QPointF(widget.mapTo(window, widget.rect().center()))
    QTest.wheelEvent(window.windowHandle(), centre, QPoint(0, -120))        # as from the mouse: it goes on to the panel
    QApplication.processEvents()


def test_the_wheel_scrolls_the_panel():
    app = QApplication.instance() or QApplication([])
    while app.activeModalWidget():          # left open by another test: it would take the wheel
        app.activeModalWidget().hide()
    area, panel = QScrollArea(), QWidget()
    column = QVBoxLayout(panel)
    number, whole, other, choice = ShiftSpin(), WholeSpin(), ShiftSpin(), ComboBox()
    number.setRange(-10, 10)
    choice.addItems(["a", "b", "c"])
    choice.setEditable(True)
    for w in (number, whole, other, choice):
        column.addWidget(w)
    column.addStretch(1)
    panel.setMinimumHeight(2000)
    area.setWidget(panel)
    area.setWidgetResizable(True)
    area.resize(300, 300)
    area.show()
    area.activateWindow()
    other.setFocus()
    app.processEvents()
    bar = area.verticalScrollBar()
    for w in (number, whole, choice):
        before = bar.value()
        wheel(w)
        assert bar.value() > before
        assert other.hasFocus()
        bar.setValue(0)
    assert (number.value(), whole.value(), choice.currentIndex()) == (0, 0, 0)

    number.setFocus()
    app.processEvents()
    before = bar.value()
    wheel(number)
    assert number.value() == -1
    assert bar.value() == before
    area.close()
