"""Drop-down lists: the list is wide enough for its lines and the check mark, also when the box is narrow."""
from __future__ import annotations

from PySide6.QtWidgets import QApplication

from synchron.ui.widgets import ComboBox


def test_the_list_fits_its_longest_line():
    QApplication.instance() or QApplication([])
    box = ComboBox()
    box.addItems(["1", "2 · English · TRUEHD · 7.1 · Surround 7.1"])
    box.setFixedWidth(60)
    box.show()
    box.showPopup()
    QApplication.processEvents()
    text = box.fontMetrics().horizontalAdvance(box.itemText(1))
    assert box.view().width() >= text + 3 * box.fontMetrics().height()
    box.hidePopup()
    box.deleteLater()
