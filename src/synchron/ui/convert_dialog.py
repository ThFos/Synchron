"""Tools → Batch audio conversion: the window and the thread that converts the files one by one."""
from __future__ import annotations

import dataclasses
import json
from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import QSettings
from PySide6.QtWidgets import (QFileDialog, QFormLayout, QHBoxLayout, QLabel, QLineEdit, QRadioButton,
                               QVBoxLayout)

from synchron.core import codecs, convert
from synchron.core.ffmpeg_utils import FFmpegError, encoder_failed
from synchron.core.video_processor import Exporter
from synchron.i18n import IS_MAC, IS_WIN, tr

from .batch import BatchDialog, BatchWorker
from .widgets import Button, ComboBox, Section, Switch, hint

_KEY = "convert"


def last_choice(settings: QSettings) -> convert.ConvertSettings:
    """What was chosen at the last conversion."""
    try:
        saved = json.loads(str(settings.value(_KEY, "{}")))
        s = convert.ConvertSettings(**{f.name: saved[f.name] for f in dataclasses.fields(convert.ConvertSettings)
                                       if f.name in saved})
    except (ValueError, TypeError):        # damaged: start again
        s = convert.ConvertSettings()
    return s if Path(s.out_dir).is_dir() else dataclasses.replace(s, out_dir="")      # e.g. a disk that is not there


def remember_choice(settings: QSettings, s: convert.ConvertSettings) -> None:
    settings.setValue(_KEY, json.dumps(dataclasses.asdict(s)))


class ConvertWorker(BatchWorker):
    def __init__(self, tools, jobs: list[tuple[int, convert.Media]], settings: convert.ConvertSettings):
        super().__init__(Exporter(tools), jobs)
        self._tools, self._settings = tools, settings

    def output(self, job: convert.Media) -> str:
        return convert.output_path(job, self._settings, convert.plan(job, self._settings)[1])

    def make(self, job: convert.Media, out: str, progress: Callable[[float], None]) -> None:
        c = codecs.BY_KEY[self._settings.codec]
        fallback = "alac" if c.key == "alac-at" else "aac-forced"   # if an Apple / Windows encoder refuses
        used = [f"a:{t.index}" for t, _ in convert.plan(job, self._settings)[0]]
        late = codecs.lost_start(job.path, self._tools.ffprobe, *used)
        for key in (c.key, fallback):
            try:
                settings = dataclasses.replace(self._settings, codec=key)
                cmd = convert.command(self._tools.ffmpeg, job, settings, out, late)
                return self._exporter._run_with_progress(cmd, progress, job.duration,
                                                         job.size if self._settings.with_picture else 0)
            except FFmpegError as exc:
                if key == fallback or not (c.apple or c.windows) or not encoder_failed(exc.details, (c.encoder,)):
                    raise


class ConvertDialog(BatchDialog):
    title = "conv.title"
    column = "conv.col.file"
    asks = ("conv.ask_stop.title", "conv.ask_stop.text", "conv.ask_stop.keep")

    def __init__(self, parent, tools, langs: tuple[str, ...], media_ext: str, settings: QSettings) -> None:
        super().__init__(parent, "conv.start")
        self.resize(900, 700)
        self._tools, self._ext, self._settings = tools, media_ext, settings
        self._media: list[convert.Media] = []
        self._made: dict[str, convert.ConvertSettings] = {}      # file -> the settings it was converted with
        add, add_dir = (self._t(Button(), k) for k in ("conv.add", "conv.add_dir"))
        add.clicked.connect(self._add_files)
        add_dir.clicked.connect(self._add_folder)

        self.with_picture = self._t(QRadioButton(), "conv.with_picture")
        self.audio_only = self._t(QRadioButton(), "conv.audio_only")
        self.codec = ComboBox()
        for c in codecs.CODECS:
            if not (c.apple and not IS_MAC or c.windows and not IS_WIN):
                self.codec.addItem(c.label, c.key)
        self.bitrate = QLineEdit()
        self._t(self.bitrate, "conv.bitrate.auto", "setPlaceholderText")
        self.language = ComboBox()
        for code in ("", *langs):
            self.language.addItem("", code)
        self.channels = ComboBox()
        self.keep = self._t(Switch(), "conv.keep")
        self._choose(last_choice(settings))
        for w in (self.with_picture, self.audio_only, self.keep):
            w.toggled.connect(self._refresh)
        self.codec.currentIndexChanged.connect(self._fill_channels)
        for w in (self.codec, self.language, self.channels):
            w.currentIndexChanged.connect(self._refresh)
        self.bitrate.editingFinished.connect(self._refresh)

        form = QFormLayout()
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)   # macOS: not at hint size
        mode = QHBoxLayout()
        mode.addWidget(self.with_picture)
        mode.addWidget(self.audio_only)
        mode.addStretch()
        form.addRow(self._t(QLabel(), "conv.output"), mode)
        form.addRow(self._t(QLabel(), "exp.codec"), self.codec)
        form.addRow(self._t(QLabel(), "conv.lang"), self.language)
        form.addRow("", self._t(hint(), "conv.lang.hint"))
        form.addRow("", self.keep)
        form.addRow(self._t(QLabel(), "conv.out"), self.out_dir)
        adv = self._t(Section("convert_advanced", expanded=False, nested=True), "conv.advanced", "set_title")
        adv_form = QFormLayout()
        adv_form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        adv_form.addRow(self._t(QLabel(), "exp.bitrate"), self.bitrate)
        adv_form.addRow(self._t(QLabel(), "conv.ch"), self.channels)
        adv_form.addRow("", self._t(hint(), "conv.ch.hint"))
        adv.add(adv_form)

        top = QHBoxLayout()
        for b in (add, add_dir, self.remove):
            top.addWidget(b)
        top.addStretch()
        lay = QVBoxLayout(self)
        lay.addLayout(top)
        lay.addWidget(self.files, 1)
        lay.addLayout(form)
        lay.addWidget(adv)
        lay.addLayout(self.bottom)
        self.retranslate()

    def retranslate(self) -> None:
        for i in range(self.language.count()):
            code = self.language.itemData(i)
            self.language.setItemText(i, tr("dublang." + code) if code else tr("conv.lang.all"))
        super().retranslate()

    # -- files -----------------------------------------------------------------------------------
    def _add_files(self) -> None:
        paths, _ = QFileDialog.getOpenFileNames(self, tr("conv.add"), "", f"{tr('dlg.filter_all')} ({self._ext})")
        self._add(paths)

    def _add_folder(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, tr("conv.add_dir"))
        if folder:
            pats = self._ext.split()
            self._add(sorted(str(p) for p in Path(folder).iterdir() if any(p.match(x) for x in pats)))

    def _add(self, paths) -> None:
        known = {m.path for m in self._media}
        for p in paths:
            if p in known or Path(p).is_dir():
                continue
            m = convert.probe(p, self._tools.ffprobe)
            if m is None or not m.tracks:
                continue                          # not media, or no audio to convert
            self._media.append(m)
            self._add_row(p)
        self._refresh()

    def _forget(self, row: int) -> None:
        self._made.pop(self._media.pop(row).path, None)

    # -- settings and the plan per file ----------------------------------------------------------
    def settings(self) -> convert.ConvertSettings:
        return convert.ConvertSettings(codec=self.codec.currentData(), bitrate=self.bitrate.text().strip(),
                                       language=self.language.currentData(),
                                       with_picture=self.with_picture.isChecked(),
                                       keep_original=self.keep.isChecked(), out_dir=self._folder,
                                       channels=self.channels.currentData())

    def _choose(self, s: convert.ConvertSettings) -> None:
        codec = self.codec.findData(s.codec)            # another system may not have it
        self.codec.setCurrentIndex(codec if codec >= 0 else self.codec.findData(convert.ConvertSettings().codec))
        self._fill_channels()
        self.channels.setCurrentIndex(max(0, self.channels.findData(s.channels)))
        self.language.setCurrentIndex(max(0, self.language.findData(s.language)))
        (self.with_picture if s.with_picture else self.audio_only).setChecked(True)
        self.keep.setChecked(s.keep_original)
        self.bitrate.setText(s.bitrate)
        self._folder = s.out_dir

    def _waiting(self) -> list[tuple[int, convert.Media]]:
        """The files with something to convert that hasn't been done with these settings."""
        s = self.settings()
        return [(i, m) for i, m in enumerate(self._media) if convert.plan(m, s)[0] and self._made.get(m.path) != s]

    def _fill_channels(self) -> None:
        """What the codec takes. The choice stays if it can; the most channels stay the most."""
        n = self.channels.currentData() if self.channels.currentIndex() > 0 else None
        self.channels.blockSignals(True)
        self.channels.clear()
        for ch in convert.channel_choices(self.codec.currentData()):
            self.channels.addItem(codecs.layout_name(ch).capitalize(), ch)
        self.channels.setCurrentIndex(max(0, self.channels.findData(n)))
        self.channels.blockSignals(False)

    def _refresh(self) -> None:
        self.keep.setEnabled(self.with_picture.isChecked())
        s = self.settings()
        short = codecs.BY_KEY[s.codec].short
        for i, m in enumerate(self._media):
            tracks, suffix = convert.plan(m, s)
            conv = {t.index: br for t, br in tracks}
            parts = []
            for t in m.tracks:          # every track, in the file's order
                br = conv.get(t.index, "")
                source = f"{t.language} {codecs.describe_audio(vars(t))}"
                if not tracks:
                    parts.append(source)
                elif t.index not in conv:
                    parts.append(f"{source}: " + tr("conv.stays" if s.with_picture else "conv.left_out"))
                elif br == "copy":
                    parts.append(f"{source}: " + tr("conv.copy", c=short))
                else:
                    ch = convert.channels_out(t, s)
                    ch = codecs.channel_plan(codecs.BY_KEY[s.codec], {"channels": ch})[1]
                    parts.append(f"{source} → {short} {br or ''}".strip()
                                 + f" {codecs.layout_name(ch)}"
                                 + (tr("conv.keeps") if s.with_picture and s.keep_original else ""))
            if tracks:
                parts[0] = f"{suffix[1:].upper()}: {parts[0]}"
            else:
                parts.append(tr("conv.no_track"))
            where = ["", convert.output_path(m, s, suffix)] if tracks else []
            self._set_plan(i, "  |  ".join(parts), "\n".join([m.path, "", *parts, *where]))
            item, made = self.files.topLevelItem(i), self._made.get(m.path) == s
            if made or item.text(1) == "✓":
                item.setText(1, "✓" if made else "")
        self.start.setEnabled(self._worker is None and bool(self._waiting()))

    # -- running ---------------------------------------------------------------------------------
    def _new_worker(self, jobs: list[tuple[int, convert.Media]]) -> ConvertWorker:
        s = self.settings()
        remember_choice(self._settings, s)
        return ConvertWorker(self._tools, jobs, s)

    def _file_done(self, row: int, error: str) -> None:
        super()._file_done(row, error)
        if not error:
            self._made[self._media[row].path] = self._worker._settings
