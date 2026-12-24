"""New features, explained step by step with pictures: opens by itself once after an update, and from Help.

A feature that needs showing gets an entry in ``TOURS`` and its pictures in packaging/tools/make_tour_images.py.
"""
from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import QEvent, QPointF, QRectF, QSettings, QSize, Qt
from PySide6.QtGui import QKeySequence, QPainterPath, QPixmap, QShortcut
from PySide6.QtWidgets import (QDialog, QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QSizePolicy, QVBoxLayout,
                               QWidget)

from synchron.gui.anim import Transition
from synchron.i18n import lang, tr
from synchron.updater import CURRENT_VERSION, is_newer

from .style import color
from .widgets import Button, hint, painter

IMAGES = Path(__file__).with_name("images") / "tour"
SCALE = 1.5                     # pixels of a picture per pixel of the window it shows
SEEN_KEY = "tour/seen_version"
_BEFORE_TOURS = "2.2.0"         # the last version that didn't note which one was seen
_USED_KEY = "geometry"          # written when the window closes: there only if Synchron was used before


@dataclass(frozen=True, slots=True)
class Step:
    image: str                  # images/tour/<image>_<language>_<light or dark>.png
    text: tuple[str, str]       # Greek, English


@dataclass(frozen=True, slots=True)
class Feature:
    title: tuple[str, str]
    steps: tuple[Step, ...]


# Newest first. "next" is renamed at a release, together with the one in help.CHANGELOG.
TOURS: list[tuple[str, tuple[Feature, ...]]] = [
    ("2.3.0", (
        Feature(("Κομμάτια της μεταγλώττισης", "The dub in parts"), (
            Step("parts_1", (
                "Πήγαινε στο σημείο που θέλεις και πάτησε <b>Κόψιμο εδώ</b> ή το πλήκτρο <b>C</b>. Η κυματομορφή της "
                "μεταγλώττισης χωρίζεται σε αριθμημένα κομμάτια.",
                "Go to the point you want and press <b>Cut here</b> or the <b>C</b> key. The dub's waveform is split "
                "into numbered parts.")),
            Step("parts_2", (
                "<b>Σύρε</b> ένα κομμάτι: μετακινείται μόνο αυτό. Με <b>Alt</b> (Option στο Mac) μετακινούνται και όλα "
                "τα επόμενα.",
                "<b>Drag</b> a part to move only that one. With <b>Alt</b> (Option on the Mac), everything after it "
                "moves too.")),
            Step("parts_3", (
                "Οι <b>πορτοκαλί ρίγες</b> δείχνουν ότι ένα κομμάτι έπεσε πάνω στο επόμενο, και για πόσο. Εκεί "
                "ακούγεται το προηγούμενο κομμάτι.",
                "<b>Orange stripes</b> show that a part lies over the next one, and for how long. The earlier part is "
                "heard there.")),
            Step("parts_4", (
                "<b>Delete</b> ή δεξί κλικ διαγράφει ένα κομμάτι και τα άλλα μένουν στη θέση τους. Μένει ένα "
                "περίγραμμα, για να το επαναφέρεις όποτε θέλεις.",
                "<b>Delete</b> or a right click deletes a part, and the others stay where they are. An outline stays, "
                "so you can bring it back whenever you want.")))),
        Feature(("Σύγκριση σκηνών", "Compare scenes"), (
            Step("scenes_1", (
                "Διάλεξε μεταγλώττιση που είναι και αυτή βίντεο, π.χ. εγγραφή από την τηλεόραση. Στα «Κοψίματα» πάτησε "
                "<b>Σύγκριση σκηνών</b>.",
                "Choose a dub that is a video too, e.g. a TV recording. Under “Cuts”, press <b>Compare scenes</b>.")),
            Step("scenes_2", (
                "Το Synchron συγκρίνει τις εικόνες και βρίσκει την ταχύτητα, τη μετατόπιση και τις σκηνές που έχει "
                "<b>μόνο το ένα</b> από τα δύο.",
                "Synchron compares the pictures and finds the speed, the offset and the scenes that <b>only one</b> "
                "of the two has.")),
            Step("scenes_3", (
                "Κάνε κλικ σε μια διαφορά για να δεις τις δύο σκηνές μαζί: το βίντεο, και στη γωνία τη μεταγλώττιση.",
                "Click a difference to see both scenes together: the video, and the dub in the corner.")),
            Step("scenes_4", (
                "Διάλεξε ποιες σκηνές θα κοπούν, ή όλες, και πάτησε <b>Εφαρμογή</b>: η ταχύτητα, η μετατόπιση και τα "
                "κοψίματα μπαίνουν μόνα τους. Η λίστα μένει, για να διαλέξεις κι άλλες μετά.",
                "Tick the scenes to cut, or all of them, and press <b>Apply</b>: the speed, the offset and the cuts "
                "are set for you. The list stays, so you can choose others later.")))),
        Feature(("Εικόνα της μεταγλώττισης", "The dub's video"), (
            Step("dubpic_1", (
                "Άνοιξε την <b>Εικόνα της μεταγλώττισης</b> κάτω από το βίντεο. Το βίντεό της φαίνεται στη γωνία, "
                "πάντα στο σημείο που ταιριάζει.",
                "Turn on <b>Show the dub's video</b> under the video. It appears in the corner, always at the "
                "matching place.")),
            Step("dubpic_2", (
                "Κάνε κλικ στη μικρή εικόνα: μπαίνει διάφανη μπροστά από το αρχικό, με όση <b>αδιαφάνεια</b> θέλεις. "
                "Αν τα βλέπεις διπλά, όπως εδώ, ο συγχρονισμός δεν είναι ακόμη σωστός.",
                "Click the small picture to lay it see-through over the original, with the <b>opacity</b> you want. "
                "If you see double, as here, the sync isn't right yet.")))),
        Feature(("Κομμάτι ήχου της μεταγλώττισης", "The dub's audio track"), (
            Step("track_1", (
                "Έχει το αρχείο της μεταγλώττισης <b>πολλά κομμάτια ήχου</b>; Διάλεξε από τη λίστα στα «Αρχεία» ποιο "
                "είναι η μεταγλώττιση. Αρχικά είναι αυτό στη γλώσσα της.",
                "Does the dub's file have <b>several audio tracks</b>? Choose which one is the dub from the list under "
                "“Files”. At first it is the one in the dub's language.")),)),
        Feature(("Εξαγωγή", "Export"), (
            Step("export_1", (
                "Πάτησε <b>Εξαγωγή</b> και διάλεξε μορφή, ήχο και γλώσσα. Από κάτω γράφει τι ακριβώς θα γίνει. Οι "
                "επιλογές σου <b>μένουν για την επόμενη φορά</b>.",
                "Press <b>Export</b> and choose the format, audio and language. The line below says exactly what will "
                "happen. Your choices are <b>kept for the next time</b>.")),
            Step("sound_1", (
                "Πάτησε το <b>βέλος</b> δίπλα στην Εξαγωγή και διάλεξε <b>Μόνο ο ήχος της μεταγλώττισης</b>. Σώζεται "
                "όπως θα ήταν μέσα στο βίντεο, σε WAV, MP3 ή MKA.",
                "Press the <b>arrow</b> next to Export and choose <b>Only the dub's sound</b>. It is saved as it would "
                "be in the video, as WAV, MP3 or MKA.")),)),
        Feature(("Ενημερώσεις", "Updates"), (
            Step("notice_1", (
                "Όταν βγει <b>νέα έκδοση</b>, το λέει κάτω στο παράθυρο σε κάθε άνοιγμα, μέχρι να την κατεβάσεις ή να "
                "πατήσεις <b>Παράλειψη</b>.",
                "When there is a <b>new version</b>, the bottom of the window says so at every start, until you "
                "download it or press <b>Skip</b>.")),
            Step("tour_1", (
                "Μετά από κάθε ενημέρωση, αυτό το παράθυρο δείχνει τι καινούριο υπάρχει. Το ανοίγεις ξανά από "
                "<b>Βοήθεια → Νέες λειτουργίες με εικόνες</b>.",
                "After every update, this window shows what is new. Open it again from <b>Help → New features in "
                "pictures</b>.")))),
    )),
    ("2.2.0", (
        Feature(("Νέα εμφάνιση", "New look"), (
            Step("look_1", (
                "Οι ρυθμίσεις είναι δεξιά, σε <b>κάρτες</b> που ανοίγουν και κλείνουν με ένα κλικ. Μια κλειστή κάρτα "
                "δείχνει την τιμή της.",
                "The settings are on the right, in <b>cards</b> that open and close with a click. A closed card shows "
                "its value.")),
            Step("theme_1", (
                "Αυτό το κουμπί αλλάζει ανάμεσα σε <b>φωτεινή και σκούρα εμφάνιση</b>. Από το Προβολή → Εμφάνιση "
                "μπορεί να ακολουθεί το σύστημα.",
                "This button switches between the <b>light and the dark theme</b>. View → Theme can also make it "
                "follow the system.")))),
        Feature(("Ταχύτητα / fps", "Speed / fps"), (
            Step("fps_1", (
                "Διάλεξε τα <b>fps της μεταγλώττισης</b> και του βίντεο από τις λίστες. Αν φαίνονται από τη "
                "διάρκεια των δύο αρχείων, είναι ήδη συμπληρωμένα.",
                "Choose the <b>dub's fps</b> and the video's from the lists. If the length of the two "
                "files shows them, they are already filled in.")),)),
        Feature(("Ταίριασμα των ενάρξεων", "Match the starts"), (
            Step("starts_1", (
                "Το Synchron βρίσκει πού ακούγεται ο πρώτος ήχος στο βίντεο και στη μεταγλώττιση. Με το <b>Ταίριασμα "
                "των ενάρξεων</b> ξεκινούν μαζί.",
                "Synchron finds where the first sound is in the video and in the dub. <b>Match the starts</b> makes "
                "them begin together.")),
            Step("starts_2", (
                "Ανάβει μόνο του και το <b>Κλείδωμα της έναρξης</b>: η αρχή μένει ταιριασμένη, ακόμη κι αν αλλάξεις "
                "μετά την ταχύτητα ή τα fps.",
                "<b>Lock the start</b> turns on by itself too: the beginning stays matched, even if you change the "
                "speed or the fps afterwards.")))),
    )),
]


def tours_since(seen: str, current: str = CURRENT_VERSION) -> list[tuple[str, tuple[Feature, ...]]]:
    """The tours of the versions after ``seen``, up to ``current``."""
    return [(v, f) for v, f in TOURS if v != "next" and is_newer(v, seen) and not is_newer(v, current)]


def take_unseen(settings: QSettings, current: str = CURRENT_VERSION) -> list[tuple[str, tuple[Feature, ...]]]:
    """What to show at this start, noting that it was seen: nothing on a new computer or the second time."""
    used_before = settings.contains(SEEN_KEY) or settings.contains(_USED_KEY)
    seen = str(settings.value(SEEN_KEY, _BEFORE_TOURS))
    if not settings.contains(SEEN_KEY) or is_newer(current, seen):
        settings.setValue(SEEN_KEY, current)
    return tours_since(seen, current) if used_before else []


def _text(pair: tuple[str, str]) -> str:
    return pair[0] if lang.code == "el" else pair[1]


def image_path(name: str, code: str, dark: bool) -> Path:
    return IMAGES / f"{name}_{code}_{'dark' if dark else 'light'}.png"


class _Picture(QWidget):
    """The picture of a step; the next one slides in from the side it is on."""

    def __init__(self) -> None:
        super().__init__()
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self._new, self._old, self._side = QPixmap(), QPixmap(), 1
        self._slide = Transition(self, self.update, 260, 1.0)

    def show_image(self, path: Path, side: int) -> None:
        self._old, self._new, self._side = self._new, QPixmap(str(path)), side
        self._slide.go(0.0, animate=False)
        self._slide.go(1.0, animate=not self._old.isNull())

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(620, 380)

    def paintEvent(self, e) -> None:  # noqa: N802
        p = painter(self)
        frame = QPainterPath()
        frame.addRoundedRect(QRectF(self.rect()), 12, 12)
        p.setClipPath(frame)
        p.fillRect(self.rect(), color("bg"))    # as around the pictures
        t, w = self._slide.value, self.width()
        if t < 1.0:
            self._draw(p, self._old, -self._side * t * w)
        self._draw(p, self._new, self._side * (1.0 - t) * w)
        p.setClipping(False)
        p.setPen(color("line"))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRoundedRect(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), 12, 12)
        p.end()

    def _draw(self, p, image: QPixmap, dx: float) -> None:
        if image.isNull():
            return
        room = QRectF(self.rect()).adjusted(4, 4, -4, -4)
        real = image.size().toSizeF() / SCALE
        size = real.scaled(room.size(), Qt.AspectRatioMode.KeepAspectRatio)
        if size.width() > real.width() * 1.2:       # a small part of the window isn't blown up
            size = real * 1.2
        r = QRectF(QPointF(), size)
        r.moveCenter(room.center() + QPointF(dx, 0))
        p.setRenderHint(p.RenderHint.SmoothPixmapTransform)
        p.drawPixmap(r, image, QRectF(image.rect()))


class _Dots(QWidget):
    """Which step of the feature is shown."""

    def __init__(self) -> None:
        super().__init__()
        self._count = self._at = 0
        self.setFixedHeight(12)

    def set_state(self, at: int, count: int) -> None:
        self._at, self._count = at, count
        self.setFixedWidth(max(1, count * 16))
        self.update()

    def paintEvent(self, e) -> None:  # noqa: N802
        p = painter(self)
        p.setPen(Qt.PenStyle.NoPen)
        for i in range(self._count):
            p.setBrush(color("accent" if i == self._at else "edge"))
            p.drawEllipse(QPointF(8 + i * 16, 6), 4, 4)
        p.end()


class TourDialog(QDialog):
    def __init__(self, tours: Iterable[tuple[str, tuple[Feature, ...]]], dark: bool,
                 parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.setModal(True)             # with show(): open() makes it a sheet on macOS, without a close button
        self.setWindowTitle(tr("tour.title"))
        self.resize(940, 600)
        self._dark = dark
        self._step = 0
        self._shown = (0, 0)
        self.list = QListWidget()
        self.list.setFixedWidth(230)
        self.list.setWordWrap(True)
        self.list.setAccessibleName(tr("tour.title"))
        self._features: list[Feature] = []
        self._rows: list[int] = []              # the list's row of each feature (versions have rows too)
        for version, features in tours:
            head = QListWidgetItem(tr("tour.next") if version == "next" else f"Synchron {version}")
            head.setFlags(Qt.ItemFlag.NoItemFlags)
            head.setForeground(color("muted"))
            self.list.addItem(head)
            for f in features:
                self._rows.append(self.list.count())
                self._features.append(f)
                self.list.addItem(QListWidgetItem(_text(f.title)))
        self.picture = _Picture()
        self.count = hint()
        self.text = QLabel()
        self.text.setWordWrap(True)
        self.text.setTextFormat(Qt.TextFormat.RichText)
        self.text.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
        self.text.setMinimumHeight(self.text.fontMetrics().lineSpacing() * 3 + 4)       # the picture stays still
        self.dots = _Dots()
        self.back_btn, self.next_btn = Button(tr("tour.back")), Button()
        self.next_btn.setDefault(True)
        self.back_btn.setAutoDefault(False)
        self.back_btn.clicked.connect(lambda: self.move_by(-1))
        self.next_btn.clicked.connect(lambda: self.move_by(1))

        row = QHBoxLayout()
        row.addWidget(self.dots)
        row.addStretch(1)
        row.addWidget(self.back_btn)
        row.addWidget(self.next_btn)
        right = QVBoxLayout()
        right.setSpacing(10)
        right.addWidget(self.picture, 1)
        right.addWidget(self.count)
        right.addWidget(self.text)
        right.addLayout(row)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(16, 16, 16, 16)
        lay.setSpacing(16)
        lay.addWidget(self.list)
        lay.addLayout(right, 1)
        self.list.currentRowChanged.connect(self._on_row)
        self.list.installEventFilter(self)
        for key, by in ((Qt.Key.Key_Left, -1), (Qt.Key.Key_Right, 1)):
            QShortcut(QKeySequence(key), self, activated=lambda by=by: self.move_by(by, close=False))
        self.list.setCurrentRow(self._rows[0])
        self.next_btn.setFocus()

    @property
    def place(self) -> tuple[int, int]:
        """(feature, step) that is shown."""
        return self._shown

    def eventFilter(self, obj, e) -> bool:  # noqa: N802
        """Left / right change the step in the list too, instead of scrolling it."""
        if obj is self.list and e.type() == QEvent.Type.KeyPress and e.key() in (Qt.Key.Key_Left, Qt.Key.Key_Right):
            self.move_by(1 if e.key() == Qt.Key.Key_Right else -1, close=False)
            return True
        return super().eventFilter(obj, e)

    def move_by(self, by: int, close: bool = True) -> None:
        """One step on or back, into the next or previous feature at the end of this one."""
        feature, step = self._shown[0], self._shown[1] + by
        if step < 0:
            if feature == 0:
                return
            feature -= 1
            step = len(self._features[feature].steps) - 1
        elif step >= len(self._features[feature].steps):
            if feature == len(self._features) - 1:
                if close:
                    self.accept()
                return
            feature, step = feature + 1, 0
        self._step = step
        if feature == self._shown[0]:
            self._show(feature, step)
        else:
            self.list.setCurrentRow(self._rows[feature])        # shows it, see _on_row

    def _on_row(self, row: int) -> None:
        if row in self._rows:
            self._show(self._rows.index(row), self._step)
            self._step = 0                      # a feature that is clicked starts at its first step

    def _show(self, feature: int, step: int) -> None:
        side = 1 if (feature, step) >= self._shown else -1
        self._shown = (feature, step)
        steps = self._features[feature].steps
        s = steps[step]
        self.picture.show_image(image_path(s.image, lang.code, self._dark), side)
        self.count.setText(tr("tour.step", i=step + 1, n=len(steps)))
        self.text.setText(_text(s.text))
        self.dots.set_state(step, len(steps))
        self.back_btn.setEnabled((feature, step) != (0, 0))
        last = feature == len(self._features) - 1 and step == len(steps) - 1
        self.next_btn.setText(tr("tour.done" if last else "tour.next_step"))
