"""Tools → Export queue: several projects, exported one after the other, each with its own settings."""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from PySide6.QtWidgets import QFileDialog, QHBoxLayout, QLabel, QMessageBox, QVBoxLayout

from synchron.core import codecs, sync_engine
from synchron.core.cuts import active_cuts
from synchron.core.video_processor import Exporter, probe
from synchron.i18n import tr
from synchron.models import SyncProfile
from synchron.persistence import project_store as ps

from .batch import BatchDialog, BatchWorker
from .export_dialog import outcome, video_settings
from .widgets import Button


@dataclass
class Job:
    source: str                 # the project's file, or its video if it isn't saved
    profile: SyncProfile
    done: bool = False


def output_path(p: SyncProfile, folder: str) -> str:
    """In ``folder``, or next to the video if it is empty; named as the Export button suggests."""
    video = Path(p.video_path)
    return str((Path(folder) if folder else video.parent)
               / f"{video.stem} [{tr('dlg.export_suffix')}].{p.export.container}")


class QueueWorker(BatchWorker):
    def __init__(self, tools, backend: str, jobs: list[tuple[int, Job]], folder: str):
        super().__init__(Exporter(tools, backend), jobs)
        self._tools, self._folder = tools, folder

    def output(self, job: Job) -> str:
        return output_path(job.profile, self._folder)

    def make(self, job: Job, out: str, progress: Callable[[float], None]) -> None:
        # not Exporter.export(): that forgets a stop() that came between two projects
        codecs.export(self._exporter, job.profile, out, progress, probe(self._tools, job.profile.video_path).duration)


class QueueDialog(BatchDialog):
    title = "queue.title"
    column = "queue.col.project"
    asks = ("ask.quit_export.title", "queue.ask_stop.text", "ask.quit_export.wait")

    def __init__(self, parent, tools, backend: str, open_project: Callable[[], tuple[str, SyncProfile]],
                 exporting: Callable[[], bool]) -> None:
        super().__init__(parent, "queue.start")
        self.resize(900, 560)
        self._tools, self._backend, self._open_project, self._exporting = tools, backend, open_project, exporting
        self._jobs: list[Job] = []
        add, add_open = (self._t(Button(), k) for k in ("queue.add", "queue.add_open"))
        add.clicked.connect(self._add_files)
        add_open.clicked.connect(self._add_open)

        top = QHBoxLayout()
        for b in (add, add_open, self.remove):
            top.addWidget(b)
        top.addStretch()
        where = QHBoxLayout()
        where.addWidget(self._t(QLabel(), "conv.out"))
        where.addWidget(self.out_dir, 1)
        lay = QVBoxLayout(self)
        lay.addLayout(top)
        lay.addWidget(self.files, 1)
        lay.addLayout(where)
        lay.addLayout(self.bottom)
        self.retranslate()

    # -- projects --------------------------------------------------------------------------------
    def _add_files(self) -> None:
        paths, _ = QFileDialog.getOpenFileNames(self, tr("queue.add"), "",
                                                f"{tr('dlg.filter_project')} (*{ps.FILE_SUFFIX})")
        self._add(paths)

    def _add(self, paths) -> None:
        for path in paths:
            if Path(path).suffix.lower() != ps.FILE_SUFFIX:
                continue
            try:
                self._put(path, ps.load_profile(path))
            except (OSError, ValueError, TypeError, AttributeError) as exc:      # not readable, or not a project
                QMessageBox.warning(self, tr("queue.title"), tr("err.probe", file=path, err=exc))
        self._refresh()

    def _add_open(self) -> None:
        self._put(*self._open_project())
        self._refresh()

    def _put(self, source: str, profile: SyncProfile) -> None:
        """At the end of the list, or in its place if it is there: it may have changed since."""
        for path in (profile.video_path, profile.audio_path):
            codecs.forget(path)
        profile.export = video_settings(profile.export)
        saved = source != profile.video_path        # else its dub is needed too, to tell it from another one
        row = next((i for i, j in enumerate(self._jobs) if j.source == source
                    and (saved or j.profile.audio_path == profile.audio_path)), None)
        if row is None:
            self._jobs.append(Job(source, profile))
            self._add_row(source)
        elif self._worker is None:
            self._jobs[row] = Job(source, profile)
            self.files.topLevelItem(row).setText(1, "")

    def _forget(self, row: int) -> None:
        del self._jobs[row]

    def _plan(self, p: SyncProfile) -> tuple[str, bool]:
        """(what will happen, whether it can be exported)"""
        for path, kind in ((p.video_path, "files.video"), (p.audio_path, "files.dub")):
            if not Path(path).is_file():
                return tr("queue.missing", kind=tr(kind), path=path or "—"), False
        ffprobe = self._tools.ffprobe
        if not (codecs.probe_video(p.video_path, ffprobe)["vcodec"]
                and codecs.probe_audio(p.audio_path, ffprobe, p.audio_track)):
            return tr("queue.unreadable"), False
        o = outcome(p.export, sync_engine.build_plan(p.sync), p, bool(active_cuts(p.sync.cuts)), ffprobe)
        warning = f"⚠ {o.warning}  " if o.warning else ""
        return f"{warning}{p.export.container.upper()}: {o.text}", o.possible

    def _waiting(self) -> list[tuple[int, Job]]:
        return [(i, j) for i, j in enumerate(self._jobs) if not j.done and self._plan(j.profile)[1]]

    def _left_out(self) -> list[str]:
        plans = [(j.source, *self._plan(j.profile)) for j in self._jobs if not j.done]
        return [f"{Path(source).name}: {text}" for source, text, possible in plans if not possible]

    def _refresh(self) -> None:
        for i, j in enumerate(self._jobs):
            text, possible = self._plan(j.profile)
            where = ["", output_path(j.profile, self._folder)] if possible else []
            self._set_plan(i, text, "\n".join([j.source, "", text, *where]))
        self.start.setEnabled(self._worker is None and bool(self._waiting()))

    # -- running ---------------------------------------------------------------------------------
    def running(self) -> bool:
        return self._worker is not None

    def _start(self) -> None:
        if self._exporting():
            QMessageBox.warning(self, tr(self.title), tr("err.one_export"))
            return
        super()._start()

    def _new_worker(self, jobs: list[tuple[int, Job]]) -> QueueWorker:
        return QueueWorker(self._tools, self._backend, jobs, self._folder)

    def _file_done(self, row: int, error: str) -> None:
        self._jobs[row].done = not error
        super()._file_done(row, error)
