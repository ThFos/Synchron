"""Working with the parts of a dub that has cuts: choosing, moving, deleting and joining them."""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from PySide6.QtCore import QObject, QPoint, Qt, Signal
from PySide6.QtWidgets import QFrame, QLabel, QMenu, QVBoxLayout

from synchron.core.cuts import Part, join_part, move_part, mute_part, place_parts
from synchron.i18n import tr

from .player import fmt_pos
from .widgets import Button, hint


@dataclass(frozen=True)
class Dub:
    """What the places of the parts depend on."""
    cuts: list[dict]
    offset_ms: float
    tempo: float
    duration: float | None

    def parts(self) -> list[Part]:
        return place_parts(self.cuts, self.tempo, self.duration)

    def at(self, dub_s: float) -> float:
        """Video time of a time of the cut dub."""
        return self.offset_ms / 1000.0 + dub_s / self.tempo


class PartEditor(QObject):
    """The chosen part of the waveform and what is done to it. ``dub()`` gives the present state; a change is
    announced with ``edited`` (cuts, offset)."""
    edited = Signal(object, float)
    chosen = Signal(int)            # -1: none
    refused = Signal(str)

    def __init__(self, canvas, dub: Callable[[], Dub], parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._canvas, self._dub = canvas, dub
        self.index = -1
        self._drag: tuple[Dub, bool] | None = None      # as it was at the press, everything after it too

    def show(self) -> None:
        """Draw the parts as they are now."""
        dub = self._dub()
        self._canvas.set_parts(dub.parts() if dub.cuts and dub.duration else [])
        if self.index > len(dub.cuts) or not dub.cuts:
            self.choose(-1)
        self.chosen.emit(self.index)

    def choose(self, index: int) -> None:
        self.index = index
        self._canvas.set_selected_part(index)
        self.chosen.emit(index)

    def part(self) -> Part | None:
        """The chosen one."""
        parts = self._dub().parts()
        return parts[self.index] if 0 <= self.index < len(parts) else None

    # -- the mouse
    def press(self, sec: float, with_rest: bool) -> bool:
        """The mouse went down at a time of the video. True if there is a part to move there."""
        index = self._canvas.part_at(sec)
        self._drag = None
        self.choose(-1 if index is None else index)
        part = self.part()
        if part is None or part.muted:
            return part is not None
        self._drag = self._dub(), with_rest
        return True

    def drag(self, delta_s: float, snap_s: float) -> None:
        """Move it that far from where it was at the press."""
        if self._drag is None:
            return
        dub, with_rest = self._drag
        self.edited.emit(*move_part(dub.cuts, dub.offset_ms, self.index, delta_s * 1000, dub.tempo, dub.duration,
                                    with_rest, snap_s * 1000))

    def show_menu(self, sec: float, where: QPoint) -> bool:
        index = self._canvas.part_at(sec)
        if index is None:
            return False
        self.choose(index)
        menu = QMenu(self._canvas)
        menu.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        menu.addAction(tr("part.restore" if self.part().muted else "part.delete"), self.toggle)
        if index:
            menu.addAction(tr("part.join"), self.join)
        menu.popup(where)
        return True

    # -- the chosen part
    def toggle(self) -> None:
        """Delete it (the others stay where they are), or bring it back."""
        part, dub = self.part(), self._dub()
        if part is None or not dub.cuts:
            return
        cuts = mute_part(dub.cuts, part.index, not part.muted, dub.tempo, dub.duration)
        if cuts is None:
            self.refused.emit(tr("part.no_room" if part.muted else "part.only_one"))
        else:
            self.edited.emit(cuts, dub.offset_ms)

    def delete(self) -> None:
        part = self.part()
        if part is not None and not part.muted:
            self.toggle()

    def join(self) -> None:
        dub = self._dub()
        if self.index > 0:
            index = self.index
            self.choose(index - 1)
            self.edited.emit(join_part(dub.cuts, index, dub.duration), dub.offset_ms)


class PartBox(QFrame):
    """The chosen part in the panel: where it is, what is covered, and buttons for it."""

    def __init__(self, editor: Callable[[], PartEditor], dub: Callable[[], Dub]) -> None:
        super().__init__()
        self.setObjectName("Suggest")
        self._editor, self._dub = editor, dub
        self.title = QLabel()
        self.note = hint()
        self.toggle_btn, self.join_btn = Button(), Button()
        self.toggle_btn.clicked.connect(lambda: self._editor().toggle())
        self.join_btn.clicked.connect(lambda: self._editor().join())
        lay = QVBoxLayout(self)
        for w in (self.title, self.note, self.toggle_btn, self.join_btn):   # side by side they are wider than the panel
            lay.addWidget(w)
        self.hide()

    def refresh(self) -> None:
        part, dub = self._editor().part(), self._dub()
        self.setVisible(part is not None and len(dub.cuts) > 0)
        if self.isHidden():
            return
        self.title.setText(tr("part.title", n=part.index + 1, a=fmt_pos(max(0.0, dub.at(part.start))),
                              b=fmt_pos(max(0.0, dub.at(part.stop)))))
        self.note.setText(part_note(part, dub))
        self.note.setVisible(bool(self.note.text()))
        self.toggle_btn.setText(tr("part.restore" if part.muted else "part.delete"))
        self.join_btn.setText(tr("part.join"))
        self.join_btn.setVisible(part.index > 0)


def part_note(part: Part, dub: Dub) -> str:
    """What the user should know about a part: it is deleted, or it and a neighbour overlap."""
    if part.muted:
        return tr("part.deleted")
    over = next((p for p in dub.parts()[part.index + 1:] if p.heard), None)
    lines = [(key, p.hidden / dub.tempo) for key, p in (("part.covered", part), ("part.covers", over)) if p]
    return "\n".join("⚠ " + tr(key, d=d) for key, d in lines if d >= 0.002)
