"""What the windows that work through a list of files share: the list, the thread, progress, stopping, closing."""
from __future__ import annotations

import logging
from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import QSize, Qt, QThread, Signal
from PySide6.QtWidgets import (QDialog, QFileDialog, QGridLayout, QHeaderView, QLabel, QMessageBox, QProgressBar,
                               QStyledItemDelegate, QTreeWidget, QTreeWidgetItem)

from synchron.core.video_processor import Exporter
from synchron.i18n import tr

from .style import color
from .widgets import Button

log = logging.getLogger(__name__)


def free_name(path: str) -> str:
    """``path``, or "name (2).ext" etc. if it exists: never overwrite anything."""
    p, n = Path(path), 2
    while p.exists():
        p, n = Path(path).with_stem(f"{Path(path).stem} ({n})"), n + 1
    return str(p)


class BatchWorker(QThread):
    """Makes one file for each job, one after the other. If one fails, the rest continue."""

    progress = Signal(int, float)          # row, 0..1
    finished_file = Signal(int, str)       # row, "" = done, else the error

    def __init__(self, exporter: Exporter, jobs: list[tuple[int, object]]):
        super().__init__()
        self._exporter, self._jobs = exporter, jobs      # the exporter runs ffmpeg with progress, and can stop it
        self._stopped = False

    def output(self, job) -> str:
        raise NotImplementedError

    def make(self, job, out: str, progress: Callable[[float], None]) -> None:
        raise NotImplementedError

    def stop(self) -> None:
        self._stopped = True
        self._exporter.cancel()

    def run(self) -> None:
        for row, job in self._jobs:
            self.progress.emit(row, 0.0)
            out = free_name(self.output(job))
            try:
                self.make(job, out, lambda f, r=row: self.progress.emit(r, f))
                self.finished_file.emit(row, "")
            except Exception as exc:  # noqa: BLE001
                Path(out).unlink(missing_ok=True)       # unfinished
                if self._stopped:
                    return
                log.exception("Failed: %s", out)
                self.finished_file.emit(row, str(exc))


class FileDelegate(QStyledItemDelegate):
    """A file's name and, under it, what will happen (``Qt.UserRole``): both shortened to fit."""

    def initStyleOption(self, option, index) -> None:  # noqa: N802
        super().initStyleOption(option, index)
        option.text = ""                       # the background only: paint() writes the two lines

    def sizeHint(self, option, index) -> QSize:  # noqa: N802
        return QSize(200, 2 * option.fontMetrics.height() + 14)

    def paint(self, p, option, index) -> None:
        super().paint(p, option, index)
        r, h = option.rect.adjusted(8, 6, -8, -6), option.fontMetrics.height()
        for i, (role, tone, elide) in enumerate(((Qt.ItemDataRole.DisplayRole, "text", Qt.TextElideMode.ElideMiddle),
                                                 (Qt.ItemDataRole.UserRole, "muted", Qt.TextElideMode.ElideRight))):
            p.setPen(color(tone))
            p.drawText(r.x(), r.y() + i * (h + 2), r.width(), h, Qt.AlignmentFlag.AlignVCenter,
                       option.fontMetrics.elidedText(index.data(role) or "", elide, r.width()))


class BatchDialog(QDialog):
    """``title``, ``column`` (the name of the list) and ``asks`` (title, text, keep going): keys of i18n."""

    title = ""
    column = ""
    asks: tuple[str, str, str] = ("", "", "")

    def __init__(self, parent, start: str) -> None:
        super().__init__(parent)
        self._tr: list[tuple] = []
        self._t(self, self.title, "setWindowTitle")
        self._worker: BatchWorker | None = None
        self._folder = ""

        self.files = QTreeWidget()
        self.files.setColumnCount(2)
        self.files.setRootIsDecorated(False)
        self.files.setSelectionMode(QTreeWidget.SelectionMode.ExtendedSelection)
        self.files.setItemDelegateForColumn(0, FileDelegate(self.files))
        self.files.setMinimumHeight(200)
        self.files.header().setStretchLastSection(False)
        self.files.header().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.files.header().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        self.setAcceptDrops(True)
        self.remove = self._t(Button(), "conv.remove")
        self.remove.clicked.connect(self._remove)
        self.out_dir = Button()
        self.out_dir.clicked.connect(self._choose_folder)

        self.current, self.total = QProgressBar(), QProgressBar()
        self.current.setRange(0, 100)
        self.current_text, self.total_text = QLabel(), QLabel()
        self.start = self._t(Button(), start)
        self.start.setDefault(True)
        self.start.clicked.connect(self._start)
        self.cancel = self._t(Button(), "cut.cancel")
        self.cancel.clicked.connect(self._cancel)
        self.cancel.setEnabled(False)
        self.bottom = QGridLayout()
        self.bottom.setColumnStretch(1, 1)
        self.bottom.setColumnMinimumWidth(2, 56)
        for row, (key, bar, text) in enumerate((("conv.current", self.current, self.current_text),
                                                ("conv.total", self.total, self.total_text))):
            self.bottom.addWidget(self._t(QLabel(), key), row, 0)
            self.bottom.addWidget(bar, row, 1, Qt.AlignmentFlag.AlignVCenter)
            self.bottom.addWidget(text, row, 2)
        self.bottom.addWidget(self.cancel, 0, 3, 2, 1)
        self.bottom.addWidget(self.start, 0, 4, 2, 1)

    # -- of each window --------------------------------------------------------------------------
    def _add(self, paths) -> None:
        raise NotImplementedError

    def _forget(self, row: int) -> None:
        raise NotImplementedError

    def _refresh(self) -> None:
        raise NotImplementedError

    def _new_worker(self) -> BatchWorker:
        raise NotImplementedError

    # -- texts -----------------------------------------------------------------------------------
    def _t(self, obj, key: str, method: str = "setText"):
        self._tr.append((obj, key, method))
        return obj

    def retranslate(self) -> None:
        """Every text in the current language (the window stays open while Synchron is used)."""
        for obj, key, method in self._tr:
            getattr(obj, method)(tr(key))
        self.files.setHeaderLabels([tr(self.column), tr("conv.col.status")])
        self.out_dir.setText(self._folder or tr("conv.out.next_to"))
        self._refresh()

    # -- files -----------------------------------------------------------------------------------
    def dragEnterEvent(self, e) -> None:  # noqa: N802
        if e.mimeData().hasUrls():
            e.acceptProposedAction()

    def dropEvent(self, e) -> None:  # noqa: N802
        self._add([u.toLocalFile() for u in e.mimeData().urls() if u.isLocalFile()])

    def _add_row(self, path: str) -> None:
        self.files.addTopLevelItem(QTreeWidgetItem([Path(path).name, ""]))

    def _set_plan(self, row: int, text: str, tip: str) -> None:
        self.files.topLevelItem(row).setData(0, Qt.ItemDataRole.UserRole, text)
        self.files.topLevelItem(row).setToolTip(0, tip)

    def _remove(self) -> None:
        for item in self.files.selectedItems():
            row = self.files.indexOfTopLevelItem(item)
            self._forget(row)
            self.files.takeTopLevelItem(row)
        self._refresh()

    def _choose_folder(self) -> None:
        self._folder = QFileDialog.getExistingDirectory(self, tr("conv.out")) or ""
        self.out_dir.setText(self._folder or tr("conv.out.next_to"))
        self._refresh()

    # -- running ---------------------------------------------------------------------------------
    def _start(self) -> None:
        self._worker = self._new_worker()
        jobs = self._worker._jobs
        self._done, self._failed, self._count = 0, [], len(jobs)
        self.total.setRange(0, 100 * len(jobs))
        self._show_progress(jobs[0][0], 0)
        self._worker.progress.connect(self._show_progress)
        self._worker.finished_file.connect(self._file_done)
        self._worker.finished.connect(self._all_done)
        self.start.setEnabled(False)
        self.remove.setEnabled(False)       # the worker reports by row
        self.cancel.setEnabled(True)
        self._worker.start()

    def _show_progress(self, row: int, fraction: float) -> None:
        percent, item = int(fraction * 100), self.files.topLevelItem(row)
        if not item.text(1).endswith("%"):         # the next file: keep it in view
            self.files.scrollToItem(item)
        item.setText(1, f"{percent}%")
        self.current.setValue(percent)
        self.current_text.setText(f"{percent}%")
        self.total.setValue(100 * self._done + percent)
        self.total_text.setText(f"{self._done} / {self._count}")

    def _file_done(self, row: int, error: str) -> None:
        item = self.files.topLevelItem(row)
        item.setText(1, "✓" if not error else "✗ " + error.splitlines()[0][:80])
        item.setToolTip(1, error)
        self._done += 1
        if error:
            self._failed.append(f"{item.text(0)}: {error.splitlines()[0]}")
        self.total.setValue(100 * self._done)
        self.total_text.setText(f"{self._done} / {self._count}")

    def _idle(self) -> None:
        self._worker = None
        for i in range(self.files.topLevelItemCount()):
            if self.files.topLevelItem(i).text(1).endswith("%"):
                self.files.topLevelItem(i).setText(1, "")          # stopped in the middle
        self.remove.setEnabled(True)
        self.cancel.setEnabled(False)
        self._refresh()

    def _all_done(self) -> None:
        self._idle()
        summary = tr("conv.summary", ok=self._done - len(self._failed), failed=len(self._failed))
        QMessageBox.information(self, tr(self.title), "\n\n".join([summary, *self._failed]))

    def _cancel(self) -> None:
        if self._worker:
            self._worker.stop()

    def _ask_stop(self) -> bool:
        title, text, keep_going = (tr(k) for k in self.asks)
        box = QMessageBox(QMessageBox.Icon.Warning, title, title, parent=self)
        box.setInformativeText(text)
        stop = box.addButton(tr("ask.quit_export.stop"), QMessageBox.ButtonRole.DestructiveRole)
        keep = box.addButton(keep_going, QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(keep)
        box.exec()
        return box.clickedButton() is stop

    def confirm_stop(self) -> bool:
        """Closing while it works: ask, and if confirmed stop it. False: it goes on."""
        if self._worker and not self._ask_stop():
            return False
        if self._worker:                                         # it may have ended during the question
            self._worker.finished.disconnect(self._all_done)     # no summary
            self._cancel()
            self._worker.wait()
            self._idle()
        return True

    def reject(self) -> None:
        """Esc or the window's X."""
        if self.confirm_stop():
            super().reject()
