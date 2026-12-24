"""The new features in pictures: when they open by themselves, moving through them, and that every picture is there."""
from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import QSettings, Qt
from PySide6.QtGui import QImage
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QDialog

from synchron.config import load_config
from synchron.i18n import lang
from synchron.ui import tour
from synchron.ui.help import CHANGELOG
from synchron.ui.tour import SEEN_KEY, TOURS, Feature, Step, TourDialog, image_path, take_unseen, tours_since
from synchron.ui.window import MainWindow

ONE = Feature(("Ένα", "One"), (Step("a", ("α", "a")), Step("b", ("β", "b"))))
TWO = Feature(("Δύο", "Two"), (Step("c", ("γ", "c")), Step("d", ("δ", "d")), Step("e", ("ε", "e"))))
VERSIONS = [("next", (ONE,)), ("2.10.0", (ONE,)), ("2.3.0", (TWO,)), ("2.2.0", (ONE,))]


@pytest.fixture
def settings(tmp_path):
    return QSettings(str(tmp_path / "s.ini"), QSettings.Format.IniFormat)


# ------------------------------------------------------------------ the contents
def test_every_step_has_its_pictures_and_none_is_left_over():
    steps = [s for _, features in TOURS for f in features for s in f.steps]
    paths = {image_path(s.image, code, dark) for s in steps for code in ("el", "en") for dark in (False, True)}
    assert paths == set(tour.IMAGES.glob("*"))
    assert not any(QImage(str(p)).isNull() for p in paths)
    assert all(all(s.text) for s in steps)


def test_the_versions_are_those_of_the_changelog():
    """So "next" can't be renamed in only one of the two at a release."""
    assert {v for v, _ in TOURS} <= {v for v, _ in CHANGELOG}


# ------------------------------------------------------------------ when it opens
@pytest.mark.parametrize("seen, current, expected", [
    ("2.2.0", "2.3.0", ["2.3.0"]), ("2.1.0", "2.10.0", ["2.10.0", "2.3.0", "2.2.0"]), ("2.3.0", "2.3.0", []),
    ("2.3.0", "2.3.1", []), ("2.10.0", "2.3.0", []),
])
def test_only_versions_not_seen_yet(monkeypatch, seen, current, expected):
    monkeypatch.setattr(tour, "TOURS", VERSIONS)
    assert [v for v, _ in tours_since(seen, current)] == expected


def test_it_opens_once_after_an_update(monkeypatch, settings):
    monkeypatch.setattr(tour, "TOURS", VERSIONS)
    settings.setValue("geometry", b"x")                     # used before, by a version that noted nothing
    assert [v for v, _ in take_unseen(settings, "2.3.0")] == ["2.3.0"]
    assert take_unseen(settings, "2.3.0") == []
    assert take_unseen(settings, "2.2.0") == []             # an older one again: nothing, and nothing is forgotten
    assert settings.value(SEEN_KEY) == "2.3.0"
    assert [v for v, _ in take_unseen(settings, "2.10.0")] == ["2.10.0"]


def test_not_on_a_new_computer(monkeypatch, settings):
    monkeypatch.setattr(tour, "TOURS", VERSIONS)
    assert take_unseen(settings, "2.3.0") == []
    assert [v for v, _ in take_unseen(settings, "2.10.0")] == ["2.10.0"]        # but after its first update


def test_the_window_opens_it(monkeypatch, settings):
    QApplication.instance() or QApplication([])
    w = MainWindow(load_config())
    w._autosave.timeout.disconnect()
    w.settings = settings                                   # not the user's
    opened = []
    monkeypatch.setattr(w, "show_tour", opened.append)
    monkeypatch.setattr("synchron.ui.window.take_unseen", lambda s: [])
    w.tour_after_update()
    assert not opened
    monkeypatch.setattr("synchron.ui.window.take_unseen", lambda s: VERSIONS[:1])
    w.tour_after_update()
    w.a_tour.trigger()                                      # Help menu: all of them
    assert opened == [VERSIONS[:1], TOURS]
    w.deleteLater()     # not close(): closeEvent saves to the user's real settings


# ------------------------------------------------------------------ moving through it
@pytest.fixture
def dialog():
    QApplication.instance() or QApplication([])
    d = TourDialog([("2.3.0", (ONE, TWO))], dark=False)
    d.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, False)
    d.show()
    yield d
    d.deleteLater()


def test_next_goes_through_every_step_and_ends(dialog):
    assert not dialog.back_btn.isEnabled()
    seen = [dialog.place]
    for _ in range(4):
        dialog.next_btn.click()
        seen.append(dialog.place)
    assert seen == [(0, 0), (0, 1), (1, 0), (1, 1), (1, 2)]
    assert dialog.list.currentRow() == 2                    # row 0 is the version
    QTest.keyClick(dialog, Qt.Key.Key_Right)                # a key doesn't close it by accident
    assert dialog.isVisible() and dialog.place == (1, 2)
    dialog.next_btn.click()
    assert not dialog.isVisible() and dialog.result() == QDialog.DialogCode.Accepted


def test_back_goes_to_the_last_step_of_the_feature_before(dialog):
    dialog.list.setCurrentRow(2)
    assert dialog.place == (1, 0)
    dialog.back_btn.click()
    assert dialog.place == (0, 1)
    dialog.list.setCurrentRow(2)                            # chosen in the list: from its beginning
    assert dialog.place == (1, 0)


def test_arrows_change_the_step_in_the_list_too(dialog):
    dialog.list.setFocus()
    QTest.keyClick(dialog.list, Qt.Key.Key_Right)
    assert dialog.place == (0, 1)
    QTest.keyClick(dialog.list, Qt.Key.Key_Left)
    assert dialog.place == (0, 0)


@pytest.mark.parametrize("code, text", [("el", "α"), ("en", "a")])
def test_it_speaks_the_users_language(monkeypatch, code, text):
    QApplication.instance() or QApplication([])
    monkeypatch.setattr(lang, "code", code)
    d = TourDialog([("2.3.0", (ONE,))], dark=False)
    assert d.text.text() == text
    d.deleteLater()


def test_it_opens_as_a_window_that_can_be_closed(settings):
    """A window-modal dialog is a sheet on macOS: no title bar, no close button."""
    QApplication.instance() or QApplication([])
    w = MainWindow(load_config())
    w._autosave.timeout.disconnect()
    w.settings = settings                                   # not the user's
    w.show_tour(VERSIONS[:1])
    d = w.findChild(TourDialog)
    assert d.isVisible() and d.windowModality() == Qt.WindowModality.ApplicationModal
    d.close()
    w.deleteLater()     # not close(): closeEvent saves to the user's real settings
