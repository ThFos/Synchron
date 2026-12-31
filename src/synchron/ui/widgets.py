"""Small reusable widgets of the window."""
from __future__ import annotations

from PySide6.QtCore import QEvent, QPoint, QPointF, QRect, QRectF, QSettings, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import (QAbstractButton, QApplication, QCheckBox, QComboBox, QDoubleSpinBox, QFrame,
                               QHBoxLayout, QLabel, QMenu, QPushButton, QSizePolicy, QSpinBox, QToolButton,
                               QVBoxLayout, QWidget)

from synchron.gui.anim import Transition

from . import icons
from .style import color

_settings = QSettings("Synchron", "Synchron")
_WRAP = Qt.TextFlag.TextWordWrap | Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter


def _with_alpha(c: QColor, alpha: float) -> QColor:
    c = QColor(c)
    c.setAlphaF(max(0.0, min(1.0, alpha)))
    return c


def painter(widget) -> QPainter:
    p = QPainter(widget)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setPen(Qt.PenStyle.NoPen)
    return p


# ---------------------------------------------------------------------- buttons
class _HoverFade:
    """Mixin for buttons: a light tint that fades in under the mouse (stylesheets can only switch at once)."""

    radius = 8

    def __init__(self, *args, **kw):
        super().__init__(*args, **kw)
        self._hover = Transition(self, self.update)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def enterEvent(self, e) -> None:  # noqa: N802
        self._hover.go(1)
        super().enterEvent(e)

    def leaveEvent(self, e) -> None:  # noqa: N802
        self._hover.go(0)
        super().leaveEvent(e)

    def paintEvent(self, e) -> None:  # noqa: N802
        super().paintEvent(e)
        if self._hover.value and self.isEnabled():
            p = painter(self)
            p.setBrush(_with_alpha(color("text"), 0.07 * self._hover.value))
            p.drawRoundedRect(self.rect(), self.radius, self.radius)
            p.end()


class Button(_HoverFade, QPushButton):
    pass


class ToolButton(_HoverFade, QToolButton):
    """A toolbar button, optionally for an action."""

    def __init__(self, action=None, text: bool = True):
        super().__init__()
        self.setIconSize(QSize(icons.GRID, icons.GRID))
        self.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon if text
                                else Qt.ToolButtonStyle.ToolButtonIconOnly)
        if action is not None:
            self.setDefaultAction(action)


class ExportButton(_HoverFade, QPushButton):
    """The main button. While exporting it is its own progress bar."""

    radius = 10
    joined = Qt.Edge(0)             # the side where another button continues this one

    def __init__(self):
        super().__init__()
        self.setMinimumHeight(46)
        self._busy = False
        self._done = Transition(self, self.update, ms=300)

    def set_progress(self, fraction: float | None) -> None:
        """Fill the button up to ``fraction`` (0..1); None: not exporting."""
        self._busy = fraction is not None
        self._done.go(fraction or 0.0, animate=bool(fraction))
        self.update()

    def paintEvent(self, e) -> None:  # noqa: N802
        p = painter(self)
        r = QRectF(self.rect())
        if self.joined == Qt.Edge.RightEdge:        # round corners outside the widget: not seen
            r.setRight(r.right() + self.radius)
        elif self.joined == Qt.Edge.LeftEdge:
            r.setLeft(r.left() - self.radius)
        shown = self.isEnabled() or self._busy
        p.setBrush(_with_alpha(color("accent"), 1.0 if shown else 0.45))
        p.drawRoundedRect(r, self.radius, self.radius)
        if self._busy:
            p.setClipRect(QRectF(0, 0, r.width() * self._done.value, r.height()))
            p.setBrush(QColor("#0b7f77"))
            p.drawRoundedRect(r, self.radius, self.radius)
            p.setClipping(False)
        elif self.isEnabled():
            p.setBrush(QColor(0, 0, 0, 60 if self.isDown() else round(28 * self._hover.value)))
            p.drawRoundedRect(r, self.radius, self.radius)
        if self.hasFocus():
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(QColor("white"), 2))
            p.drawRoundedRect(QRectF(self.rect()).adjusted(4, 4, -4, -4), self.radius - 4, self.radius - 4)
        self._paint_name(p)
        p.end()

    def _paint_name(self, p: QPainter) -> None:
        f = QFont(self.font())
        f.setPixelSize(15)
        f.setWeight(QFont.Weight.DemiBold)
        p.setFont(f)
        p.setPen(QColor("white"))
        p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, self.text())


class ExportArrow(ExportButton):
    """The arrow that continues ``button``: opens a menu with other ways to export. Hidden while exporting."""

    joined = Qt.Edge.LeftEdge

    def __init__(self, button: ExportButton, menu: QMenu):
        super().__init__()
        self.setFixedWidth(44)
        self._button, self.menu_ = button, menu
        self.clicked.connect(self.open_menu)
        self.set_exporting(False)

    def set_exporting(self, on: bool) -> None:
        self.setVisible(not on)
        self._button.joined = Qt.Edge(0) if on else Qt.Edge.RightEdge
        self._button.update()

    def open_menu(self) -> None:
        """Above the button, which is at the bottom of the window."""
        size = self.menu_.sizeHint()
        self.menu_.popup(self.mapToGlobal(QPoint(self.width() - size.width(), -size.height() - 4)))

    def _paint_name(self, p: QPainter) -> None:
        at = self.rect().center() - QPoint(icons.GRID // 2 - 1, icons.GRID // 2 - 1)
        p.drawPixmap(at, icons.pixmap("down", QColor("white"), ratio=self.devicePixelRatioF()))


class Switch(QCheckBox):
    """A check box drawn as a sliding switch: the text on the left, the switch on the right."""

    W, H, GAP = 38, 22, 12

    def __init__(self, *args):
        super().__init__(*args)
        self.setAttribute(Qt.WidgetAttribute.WA_LayoutUsesWidgetRect)     # not macOS's margins for a check box
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        policy = QSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        policy.setHeightForWidth(True)
        self.setSizePolicy(policy)
        self._pos = Transition(self, self.update)
        self.toggled.connect(lambda on: self._pos.go(on))

    def show_state(self) -> None:
        """Move the knob after a change made with the signals blocked."""
        self._pos.go(self.isChecked())

    def heightForWidth(self, w: int) -> int:  # noqa: N802
        room = QRect(0, 0, max(40, w - self.W - self.GAP), 10000)
        return max(self.H, self.fontMetrics().boundingRect(room, _WRAP, self.text()).height()) + 6

    def hasHeightForWidth(self) -> bool:  # noqa: N802
        return True

    def sizeHint(self) -> QSize:  # noqa: N802
        w = self.fontMetrics().horizontalAdvance(self.text()) + self.GAP + self.W
        return QSize(w, self.H + 6)

    def minimumSizeHint(self) -> QSize:  # noqa: N802
        return QSize(150, self.H + 6)

    def hitButton(self, pos) -> bool:  # noqa: N802
        return self.rect().contains(pos)

    def paintEvent(self, e) -> None:  # noqa: N802
        p = painter(self)
        t, on = self._pos.value, self.isEnabled()
        track = QRectF(self.width() - self.W - 1, (self.height() - self.H) / 2, self.W, self.H)
        p.setOpacity(1.0 if on else 0.4)
        p.setBrush(color("off"))
        p.drawRoundedRect(track, self.H / 2, self.H / 2)
        p.setBrush(_with_alpha(color("accent"), t))
        p.drawRoundedRect(track, self.H / 2, self.H / 2)
        d = self.H - 6
        p.setBrush(QColor("white"))
        p.drawEllipse(QRectF(track.x() + 3 + t * (self.W - self.H), track.y() + 3, d, d))
        p.setOpacity(1.0)
        if self.hasFocus():
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(color("text"), 1.5))
            p.drawRoundedRect(track.adjusted(-0.5, -0.5, 0.5, 0.5), self.H / 2, self.H / 2)
        p.setPen(color("text" if on else "faint"))
        p.drawText(self.rect().adjusted(0, 0, -self.W - self.GAP, 0), _WRAP, self.text())
        p.end()


# ---------------------------------------------------------------------- sections
class _Header(QAbstractButton):
    """The clickable title of a section: an arrow that turns, the title and, when closed, a short note."""

    def __init__(self, nested: bool):
        super().__init__()
        self._nested = nested
        self.open = 1.0           # 0 closed .. 1 open, follows the fold
        self.note = ""
        self.setCheckable(True)
        self.setFixedHeight(30 if nested else 44)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        f = QFont(self.font())
        f.setWeight(QFont.Weight.DemiBold)
        if not nested:
            f.setPointSizeF(f.pointSizeF() + 0.5)
        self.setFont(f)

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(self.fontMetrics().horizontalAdvance(self.text()) + 60, self.height())

    def paintEvent(self, e) -> None:  # noqa: N802
        p = painter(self)
        left = 4 if self._nested else 14
        mid = self.height() / 2
        if self.hasFocus():
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(color("accent"), 1.5))
            p.drawRoundedRect(QRectF(self.rect()).adjusted(2, 2, -2, -2), 9, 9)
        p.save()
        p.translate(left + 6, mid)
        p.rotate(90 * self.open)
        p.setPen(QPen(color("muted"), 1.7, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap,
                      Qt.PenJoinStyle.RoundJoin))
        p.drawPolyline(QPolygonF([QPointF(-2.2, -4.5), QPointF(2.3, 0), QPointF(-2.2, 4.5)]))
        p.restore()
        x = left + 22
        p.setPen(color("text"))
        p.drawText(QRect(x, 0, self.width() - x, self.height()), Qt.AlignmentFlag.AlignVCenter, self.text())
        x += self.fontMetrics().horizontalAdvance(self.text()) + 14
        if self.note and self.open < 1:
            f = QFont(self.font())
            f.setWeight(QFont.Weight.Normal)
            p.setFont(f)
            p.setPen(_with_alpha(color("muted"), 1 - self.open))
            room = QRect(x, 0, self.width() - x - 14, self.height())
            note = p.fontMetrics().elidedText(self.note, Qt.TextElideMode.ElideRight, room.width())
            p.drawText(room, Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight, note)
        p.end()


class _Fold(QWidget):
    """Shows its body between closed (0) and open (1): the body keeps its size and is uncovered."""

    def __init__(self, body: QWidget):
        super().__init__()
        self.body = body
        self.open = 1.0
        body.setParent(self)
        body.installEventFilter(self)
        policy = QSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        policy.setHeightForWidth(True)
        self.setSizePolicy(policy)

    def set_open(self, value: float) -> None:
        self.open = value
        self.body.setVisible(value > 0)
        self.updateGeometry()

    def _full(self, w: int) -> int:
        lay = self.body.layout()
        return max(lay.totalHeightForWidth(w) if lay.hasHeightForWidth() else 0, lay.totalMinimumSize().height())

    def hasHeightForWidth(self) -> bool:  # noqa: N802
        return True

    def heightForWidth(self, w: int) -> int:  # noqa: N802
        return round(self._full(w) * self.open)

    def sizeHint(self) -> QSize:  # noqa: N802
        w = self.body.layout().totalSizeHint().width()
        return QSize(w, self.heightForWidth(self.width() or w))

    def minimumSizeHint(self) -> QSize:  # noqa: N802
        return QSize(self.body.layout().totalMinimumSize().width(), 0)

    def _place(self) -> None:
        self.body.setGeometry(0, 0, self.width(), self._full(self.width()))

    def resizeEvent(self, e) -> None:  # noqa: N802
        self._place()

    def eventFilter(self, obj, e) -> bool:  # noqa: N802
        if e.type() == QEvent.Type.LayoutRequest:      # something in the body changed its size
            self._place()
            self.updateGeometry()
        return False


class Section(QFrame):
    """A collapsible card: a clickable header and a body that slides open."""

    toggled = Signal(bool)

    def __init__(self, key: str, title: str = "", expanded: bool = True, parent=None, nested: bool = False):
        super().__init__(parent)
        self._key = f"section/{key}"
        self.setObjectName("Section" if not nested else "SubSection")
        self.header = _Header(nested)
        self.body = QWidget()
        self.body_layout = QVBoxLayout(self.body)
        self.body_layout.setContentsMargins(*((14, 0, 14, 14) if not nested else (4, 2, 0, 6)))
        self.body_layout.setSpacing(10)
        self._fold = _Fold(self.body)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        lay.addWidget(self.header)
        lay.addWidget(self._fold)
        saved = _settings.value(self._key)
        open_ = expanded if saved is None else str(saved).lower() == "true"
        self._slide = Transition(self, self._on_slide, ms=220, value=float(open_))
        self._on_slide()
        self.header.setChecked(open_)
        self.header.toggled.connect(self._on_toggle)
        self.set_title(title)

    def set_title(self, title: str) -> None:
        self.header.setText(title)

    def set_note(self, note: str) -> None:
        """The value shown next to the title while the section is closed."""
        self.header.note = note
        self.header.setAccessibleDescription(note)
        self.header.update()

    def _on_slide(self) -> None:
        self.header.open = self._slide.value
        self.header.update()
        self._fold.set_open(self._slide.value)

    def _on_toggle(self, open_: bool) -> None:
        _settings.setValue(self._key, "true" if open_ else "false")
        self._slide.go(open_)
        self.toggled.emit(open_)

    def set_expanded(self, open_: bool) -> None:
        self.header.setChecked(open_)

    def add(self, w) -> None:
        if isinstance(w, QWidget):
            self.body_layout.addWidget(w)
        else:
            self.body_layout.addLayout(w)


class ComboBox(QComboBox):
    """A drop-down whose list is wide enough for its longest line (Qt forgets the room of the check mark).

    The wheel over it scrolls the panel, and doesn't choose another line."""

    def __init__(self) -> None:
        super().__init__()
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)     # after the wheel, keys like C aren't typed in it

    def wheelEvent(self, e) -> None:  # noqa: N802
        e.ignore()

    def showPopup(self) -> None:  # noqa: N802
        text = max((self.fontMetrics().horizontalAdvance(self.itemText(i)) for i in range(self.count())), default=0)
        self.view().setMinimumWidth(text + 3 * self.fontMetrics().height())
        super().showPopup()


class FileCard(QFrame):
    """Shows one chosen file (video or dub) with a button to choose/change it."""

    chooseRequested = Signal()
    trackChosen = Signal(int)

    def __init__(self, icon: str, tone: str, parent=None):
        super().__init__(parent)
        self._look = (icon, tone)
        self.icon = QLabel()
        self.icon.setFixedWidth(30)
        self.title = QLabel()
        tf = self.title.font()
        tf.setBold(True)
        self.title.setFont(tf)
        self.name = QLabel()
        self.name.setWordWrap(True)
        self.name.setMinimumWidth(1)        # a long name must not widen the whole panel
        self.detail = hint()
        self.track = ComboBox()             # only for a file with several audio tracks
        self.track.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.track.setMinimumContentsLength(8)
        self.track.activated.connect(self.trackChosen)
        self.track.hide()
        self.button = Button()
        self.button.clicked.connect(self.chooseRequested)
        text = QVBoxLayout()
        text.setSpacing(1)
        text.addWidget(self.title)
        text.addWidget(self.name)
        text.addWidget(self.detail)
        text.addWidget(self.track)
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 2, 0, 2)
        row.addWidget(self.icon, 0, Qt.AlignmentFlag.AlignTop)
        row.addLayout(text, 1)
        row.addWidget(self.button, 0, Qt.AlignmentFlag.AlignVCenter)

    def set_tracks(self, names: list[str], current: int) -> None:
        self.track.clear()
        self.track.addItems(names)
        self.track.setCurrentIndex(current)
        self.track.setVisible(len(names) > 1)

    def refresh_icon(self) -> None:
        set_label_icon(self.icon, *self._look, 20)

    def set_name(self, name: str) -> None:
        """Show a file name that can also continue on the next line after a dot or an underscore."""
        self.name.setText(name.replace(".", ".\u200b").replace("_", "_\u200b"))


# ---------------------------------------------------------------------- the rest
def set_label_icon(label: QLabel, name: str, tone: str, size: int = icons.GRID) -> None:
    label.setPixmap(icons.pixmap(name, color(tone), size, label.devicePixelRatioF()))


def hint(text: str = "") -> QLabel:
    lab = QLabel(text)
    lab.setObjectName("Hint")
    lab.setWordWrap(True)
    return lab


class ElidedLabel(QLabel):
    """A centred one-line label that takes the free space and shortens a long text instead of growing."""

    def __init__(self):
        super().__init__()
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(40, super().sizeHint().height())

    minimumSizeHint = sizeHint

    def paintEvent(self, e) -> None:  # noqa: N802
        p = QPainter(self)
        text = self.fontMetrics().elidedText(self.text(), Qt.TextElideMode.ElideMiddle, self.width())
        p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, text)
        p.end()


class FadeAway(QWidget):
    """A picture of the window as it was, laid over it and faded out: the new look fades in."""

    def __init__(self, window: QWidget):
        super().__init__(window)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self._picture = window.grab()
        self._left = Transition(self, self.update, ms=220, value=1.0)
        self._left.finished.connect(self.deleteLater)
        self.setGeometry(window.rect())
        self.show()
        self.raise_()

    def start(self) -> None:
        self._left.go(0)
        if self._left.value == 0:          # animations are off
            self.hide()
            self.deleteLater()

    def paintEvent(self, e) -> None:  # noqa: N802
        p = QPainter(self)
        p.setOpacity(self._left.value)
        p.drawPixmap(0, 0, self._picture)
        p.end()


class _ClickFirst:
    """A number that the wheel changes only after a click in it; else the wheel scrolls the panel."""

    def __init__(self) -> None:
        super().__init__()
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)     # the wheel alone doesn't count as a click

    def wheelEvent(self, e) -> None:  # noqa: N802
        if self.hasFocus():
            super().wheelEvent(e)
        else:
            e.ignore()


class WholeSpin(_ClickFirst, QSpinBox):
    pass


class ShiftSpin(_ClickFirst, QDoubleSpinBox):
    """Spin box whose arrows (keys, buttons, wheel) step 10 times more with Shift held.

    It takes both 1.5 and 1,5, whichever of the two the language writes."""

    def validate(self, text: str, pos: int):
        point = self.locale().decimalPoint()
        return super().validate(text.replace(".", point).replace(",", point), pos)

    def stepBy(self, steps: int) -> None:  # noqa: N802
        if QApplication.keyboardModifiers() & Qt.KeyboardModifier.ShiftModifier:
            steps *= 10
        super().stepBy(steps)


class CutRow(QFrame):
    """A row of the cut list that says when the mouse is over it (to light up its flag)."""
    hovered = Signal(bool)

    def __init__(self):
        super().__init__()
        self.setObjectName("CutRow")

    def enterEvent(self, e) -> None:  # noqa: N802
        self.hovered.emit(True)
        super().enterEvent(e)

    def leaveEvent(self, e) -> None:  # noqa: N802
        self.hovered.emit(False)
        super().leaveEvent(e)
