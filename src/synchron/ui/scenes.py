"""Compare the scenes or the sound of the video and the dub: the jobs, their box and what applying a result sets."""
from __future__ import annotations

import logging
from dataclasses import replace
from functools import partial

from PySide6.QtCore import QSignalBlocker, Qt, QThread, Signal
from PySide6.QtWidgets import (QCheckBox, QFrame, QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QProgressBar,
                               QSizePolicy, QVBoxLayout)

from synchron.core.auto_sync import compare_both
from synchron.core.scene_match import Difference, NoMatch, SceneMatch, compare_scenes, fps_pair
from synchron.core.sound_match import compare_sound
from synchron.core.sync_engine import build_plan
from synchron.i18n import tr
from synchron.models import SyncSettings

from .dub_picture import Hold
from .player import fmt_dur, fmt_pos
from .widgets import Button, hint

log = logging.getLogger(__name__)

_PAST_CUT_S = 0.3           # look this much after a difference starts: its place is known to 0.1 s


def matched_settings(sync: SyncSettings, match: SceneMatch, video_fps: float) -> SyncSettings:
    """``sync`` with the speed, offset and cuts that ``match`` found. They belong together, so they replace
    the ones that were there."""
    pair = fps_pair(match.tempo, video_fps)
    plain = pair is None and abs(match.tempo - 1) >= 1e-4       # a speed no fps difference explains
    video, dub = pair or (sync.video_fps, sync.audio_fps)
    return replace(sync, offset_ms=round(match.offset_ms, 1), cuts=match.cuts(), locked_start=None,
                   enable_fps_conversion=pair is not None, video_fps=video, audio_fps=dub,
                   enable_time_stretch=plain, stretch_factor=match.tempo if plain else 1.0)


def chosen_settings(sync: SyncSettings, match: SceneMatch, chosen: list[Difference], video_fps: float,
                    again: bool) -> SyncSettings:
    """``sync`` with ``match``, cutting only the ``chosen`` differences.

    ``again``: it was applied before, so what was changed by hand since then stays, unless the speed or the offset
    is no longer the one found."""
    new = matched_settings(sync, replace(match, differences=chosen), video_fps)
    if (not again or abs(build_plan(sync).tempo - build_plan(new).tempo) > 1e-6
            or abs(sync.offset_ms - new.offset_ms) >= 0.1):
        return new
    found = {c["src"] for c in match.cuts()}
    wanted = {c["src"]: c for c in new.cuts}
    kept = [c for c in sync.cuts if c["src"] not in found or c["src"] in wanted]
    there = {c["src"] for c in kept}
    cuts = kept + [c for src, c in wanted.items() if src not in there]
    return replace(sync, cuts=sorted(cuts, key=lambda c: c["src"]))


def _length(sec: float) -> str:
    return fmt_dur(sec) if sec >= 60 else f"{sec:.{1 if sec >= 1 else 2}f} s"


def summary(match: SceneMatch) -> str:
    """The offset, and the cuts and the speed if there are any to set."""
    n, speed = len(match.differences), match.tempo * 100
    parts = [tr("scene.offset", off=match.offset_ms / 1000)]
    if n:
        parts.append(tr("scene.cut" if n == 1 else "scene.cuts", n=n))
    if abs(speed - 100) >= 0.005:
        parts.append(tr("scene.speed", speed=f"{speed:.{1 if abs(speed - 100) >= 0.05 else 2}f}"))
    return " · ".join(parts)


def result_lines(match: SceneMatch) -> list[tuple[Hold, str, Difference | None]]:
    """[(what to show, text, the difference that can be cut)] for the list of results, in video order.

    Both pictures go straight on from the difference, so one shows the scene that the other lacks."""
    out = []
    for d in match.differences:
        key = "scene.only_video" if d.gap_s > 0 else "scene.only_dub"
        out.append((Hold(d.video_s, d.dub_s, match.tempo, abs(d.gap_s)),
                    tr(key, at=fmt_pos(d.video_s), d=_length(abs(d.gap_s))), d))
    for ln in match.other_speed:
        out.append((Hold(ln.first, ln.dub_at(ln.first), ln.tempo, ln.last - ln.first),
                    tr("scene.other_speed", a=fmt_pos(ln.first), b=fmt_pos(ln.last),
                       pct=(ln.tempo / match.tempo - 1) * 100), None))
    return sorted(out, key=lambda x: x[0].video_s)


def look_at(hold: Hold) -> float:
    """The video second to show for a result."""
    return hold.video_s + min(_PAST_CUT_S, hold.length / 2)


class SceneMatchWorker(QThread):
    """Reads and compares the two videos in the background."""
    running_text, no_match_text = "scene.comparing", "scene.no_match"
    progress = Signal(float)
    reader = Signal(str)        # the one that reads now
    done = Signal(object)
    failed = Signal(str)

    def __init__(self, ffmpeg: str, video: str, dub: str, video_s: float, dub_s: float, dub_delay: float,
                 reader: str, starts: tuple[float, float] = (0.0, 0.0)):
        super().__init__()
        self._reader, self._starts = reader, starts
        self.args = (ffmpeg, video, dub, video_s, dub_s, dub_delay)
        self._cancelled = False

    def compare(self) -> SceneMatch:
        return compare_scenes(*self.args, on_progress=self.progress.emit, cancelled=lambda: self._cancelled,
                              reader=self._reader, on_reader=self.reader.emit, starts=self._starts)

    def run(self) -> None:
        try:
            match = self.compare()
        except NoMatch:
            if not self._cancelled:
                self.failed.emit(tr(self.no_match_text))
        except Exception as exc:  # noqa: BLE001
            if not self._cancelled:
                log.exception("Comparing failed")
                self.failed.emit(str(exc)[:400])
        else:
            if not self._cancelled:
                self.done.emit(match)

    def stop(self) -> None:
        self._cancelled = True


class SoundMatchWorker(SceneMatchWorker):
    """Reads and compares the two sounds. ``args``: those of ``compare_sound``."""
    running_text, no_match_text = "sound.comparing", "sound.no_match"

    def __init__(self, *args):
        QThread.__init__(self)
        self.args, self._cancelled = args, False

    def compare(self) -> SceneMatch:
        return compare_sound(*self.args, on_progress=self.progress.emit, cancelled=lambda: self._cancelled)


class AutoMatchWorker(SceneMatchWorker):
    """The sound first, then the scenes if they are needed. ``sound`` and ``scenes``: what the two workers above get,
    None if the files don't have it."""
    running_text, no_match_text = "sound.comparing", "auto.no_match"

    def __init__(self, sound: tuple | None, scenes: tuple | None, video_s: float, dub_s: float):
        QThread.__init__(self)
        self._parts = [SoundMatchWorker(*sound) if sound else None, SceneMatchWorker(*scenes) if scenes else None]
        self._seconds, self._cancelled = (video_s, dub_s), False
        for part in filter(None, self._parts):
            part.progress.connect(self.progress)
            part.reader.connect(self.reader)

    def _run_part(self, part: SceneMatchWorker) -> SceneMatch:
        if self._cancelled:
            raise NoMatch
        self.running_text = part.running_text
        self.progress.emit(0.0)
        return part.compare()

    def compare(self) -> SceneMatch:
        return compare_both(*(p and partial(self._run_part, p) for p in self._parts), *self._seconds)

    def stop(self) -> None:
        super().stop()
        for part in filter(None, self._parts):
            part.stop()


class SceneBox(QFrame):
    """Progress, then the differences found: which of them to cut, and a button that applies them.

    They stay after applying, to choose others without comparing again. Without any, the box closes."""
    showRequested = Signal(object)      # a Hold
    applyRequested = Signal(object, list, bool)     # the match, the differences to cut, applied before?
    runningChanged = Signal(bool)

    def __init__(self) -> None:
        super().__init__()
        self.setObjectName("Suggest")
        self.match: SceneMatch | None = None
        self._worker: SceneMatchWorker | None = None
        self._percent = 0
        self._reader = "auto"
        self._error = ""
        self._skipped: list[Difference] = []    # not to be cut
        self._applied = False
        self._on_text = False
        self.label = QLabel()
        self.label.setWordWrap(True)
        self.bar = QProgressBar()
        self.bar.setRange(0, 100)
        self.list = QListWidget()
        self.list.setMinimumHeight(1)       # else Qt keeps room for about three lines
        self.list.setMaximumHeight(170)
        self.list.setSizeAdjustPolicy(QListWidget.SizeAdjustPolicy.AdjustToContents)     # no empty lines
        self.list.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Maximum)
        self.list.itemPressed.connect(self._on_pressed)     # not sent for the tick box
        self.list.itemClicked.connect(self._on_clicked)
        self.list.itemActivated.connect(self._show)     # Enter
        self.list.itemChanged.connect(self._on_ticked)
        self.all = QCheckBox()
        self.all.clicked.connect(self._on_all)
        self.note = hint()
        self.close_btn = Button()
        self.close_btn.clicked.connect(self.clear)
        self.apply_btn = Button()
        self.apply_btn.clicked.connect(self._apply)
        row = QHBoxLayout()
        row.addStretch(1)
        row.addWidget(self.close_btn)
        row.addWidget(self.apply_btn)
        lay = QVBoxLayout(self)
        for w in (self.label, self.bar, self.all, self.list, self.note):
            lay.addWidget(w)
        lay.addLayout(row)
        self.setVisible(False)
        self.refresh()

    def watch(self, worker: SceneMatchWorker) -> None:
        """Show the progress and the result of ``worker``; an earlier one is ignored from now on."""
        self.clear()
        self._worker = worker
        # bound methods: they run in the window's thread
        worker.progress.connect(self._on_progress)
        worker.reader.connect(self._on_reader)
        worker.done.connect(self._on_done)
        worker.failed.connect(self._on_failed)
        self._percent, self._reader = 0, "auto"
        self.setVisible(True)
        self.runningChanged.emit(True)
        self.refresh()

    def running(self) -> bool:
        return self._worker is not None

    def running_auto(self) -> bool:
        return isinstance(self._worker, AutoMatchWorker)

    def reads_pictures(self) -> bool:
        return self.running() and not isinstance(self._worker, SoundMatchWorker)

    def clear(self) -> None:
        """Stop and forget everything (cancelled, or another file was chosen)."""
        if self._worker is not None:
            self._worker.stop()
            self._worker = None
            self.runningChanged.emit(False)
        self.match, self._error = None, ""
        self.setVisible(False)

    def _on_progress(self, f: float) -> None:
        if self.sender() is self._worker:
            self._percent = int(f * 100)
            self.bar.setValue(self._percent)
            self._show_running()

    def _on_reader(self, name: str) -> None:
        if self.sender() is self._worker:
            self._reader = name
            self._show_running()

    def _show_running(self) -> None:
        self.label.setText(tr(self._worker.running_text, p=self._percent, how=tr("scene.reader." + self._reader)))

    def _on_done(self, match: SceneMatch) -> None:
        if self.sender() is self._worker:
            self._finish(match, "")

    def _on_failed(self, error: str) -> None:
        if self.sender() is self._worker:
            self._finish(None, error)

    def _finish(self, match: SceneMatch | None, error: str) -> None:
        self._worker = None
        self.match, self._error, self._skipped, self._applied = match, error, [], False
        self.runningChanged.emit(False)
        self.refresh()

    def _apply(self) -> None:
        again, self._applied = self._applied, True
        chosen = [d for d in self.match.differences if d not in self._skipped]
        self.applyRequested.emit(self.match, chosen, again)
        if not self.list.count():
            self.clear()                # nothing to choose from

    def _show(self, item: QListWidgetItem) -> None:
        self.showRequested.emit(item.data(Qt.ItemDataRole.UserRole)[0])

    def _on_pressed(self, _item: QListWidgetItem) -> None:
        self._on_text = True

    def _on_clicked(self, item: QListWidgetItem) -> None:
        """A click on the text shows the scenes; one on the tick box only ticks."""
        on_text, self._on_text = self._on_text, False
        if on_text:
            self._show(item)

    def _on_ticked(self, _item: QListWidgetItem) -> None:
        items = [self.list.item(i) for i in range(self.list.count())]
        self._skipped = [d for it in items if (d := it.data(Qt.ItemDataRole.UserRole)[1]) is not None
                         and it.checkState() == Qt.CheckState.Unchecked]
        self._refresh_choice()

    def _on_all(self) -> None:
        """All of them; none if all were ticked."""
        self._skipped = [] if self._skipped else list(self.match.differences)
        self.refresh()

    def _refresh_choice(self) -> None:
        """The "all" box and the note, from what is ticked."""
        count = len(self.match.differences) if self.match else 0
        cut = count - len(self._skipped)
        self.all.setVisible(count > 1)
        self.all.setText(tr("scene.all", k=cut, n=count))
        self.all.setCheckState(Qt.CheckState.Checked if cut == count else
                               Qt.CheckState.PartiallyChecked if cut else Qt.CheckState.Unchecked)
        self.note.setVisible(cut < count)
        self.note.setText(tr("scene.skipped"))

    def refresh(self) -> None:
        running, m = self._worker is not None, self.match
        self.label.setToolTip(tr("scene.matched.tip", p=m.matched * 100) if m else "")
        self.bar.setVisible(running)
        self.bar.setValue(self._percent)
        self.apply_btn.setVisible(m is not None)
        self.apply_btn.setText(tr("scene.apply"))
        self.apply_btn.setToolTip(tr("scene.apply.tip"))
        self.close_btn.setVisible(m is None)
        self.close_btn.setText(tr("cut.cancel") if running else "OK")
        blocked = QSignalBlocker(self.list)
        self.list.clear()
        for hold, text, difference in result_lines(m) if m else []:
            it = QListWidgetItem(text)
            it.setData(Qt.ItemDataRole.UserRole, (hold, difference))
            if difference is not None:
                it.setFlags(it.flags() | Qt.ItemFlag.ItemIsUserCheckable)
                it.setCheckState(Qt.CheckState.Unchecked if difference in self._skipped else Qt.CheckState.Checked)
            self.list.addItem(it)
        blocked.unblock()
        self.list.setVisible(self.list.count() > 0)
        self._refresh_choice()
        if running:
            self._show_running()
        elif m:
            text = summary(m)
            if m.by_scenes is not None:
                scenes = round(m.by_scenes * 100)
                text += "\n" + tr("auto.used", sound=100 - scenes, scenes=scenes)
            self.label.setText(text + ("\n" + tr("scene.other_speed.note") if m.other_speed else ""))
        else:
            self.label.setText(self._error)
