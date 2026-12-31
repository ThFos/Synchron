"""A long file name without spaces doesn't make the right panel wider than its place, and all of it is shown."""
from __future__ import annotations

from PySide6.QtWidgets import QApplication

from synchron.ui.parts import PartBox
from synchron.ui.widgets import FileCard


def test_a_long_file_name_goes_to_the_next_line():
    QApplication.instance() or QApplication([])
    card = FileCard("film", "video")
    card.set_name("A.Long_Film.Name." * 12)
    assert card.minimumSizeHint().width() < 300
    assert card.name.heightForWidth(200) > 4 * card.name.fontMetrics().height()


def test_a_name_with_nowhere_to_break_does_not_widen_the_card():
    QApplication.instance() or QApplication([])
    card = FileCard("film", "video")
    card.set_name("x" * 200)
    assert card.minimumSizeHint().width() < 300


def test_the_buttons_of_a_part_fit_in_the_panel():
    QApplication.instance() or QApplication([])
    box = PartBox(lambda: None, lambda: None)
    box.toggle_btn.setText("Επαναφορά κομματιού")
    box.join_btn.setText("Ένωση με το προηγούμενο")
    assert box.minimumSizeHint().width() < 300
