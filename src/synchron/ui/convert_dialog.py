"""Tools → Batch audio conversion: the window and the thread that converts the files one by one."""
from __future__ import annotations

import dataclasses
from collections.abc import Callable
from pathlib import Path

from PySide6.QtWidgets import (QComboBox, QFileDialog, QFormLayout, QHBoxLayout, QLabel, QLineEdit, QRadioButton,
                               QVBoxLayout)

from synchron.core import codecs, convert
from synchron.core.ffmpeg_utils import FFmpegError, encoder_failed
from synchron.core.video_processor import Exporter
from synchron.i18n import IS_MAC, IS_WIN, tr

from .batch import BatchDialog, BatchWorker
from .widgets import Button, Section, Switch, hint


class ConvertWorker(BatchWorker):
    def __init__(self, tools, jobs: list[tuple[int, convert.Media]], settings: convert.ConvertSettings):
        super().__init__(Exporter(tools), jobs)
        self._ffmpeg, self._settings = tools.ffmpeg, settings

    def output(self, job: convert.Media) -> str:
        return convert.output_path(job, self._settings, convert.plan(job, self._settings)[1])

    def make(self, job: convert.Media, out: str, progress: Callable[[float], None]) -> None:
        c = codecs.BY_KEY[self._settings.codec]
        fallback = "alac" if c.key == "alac-at" else "aac-forced"   # if an Apple / Windows encoder refuses
        for key in (c.key, fallback):
            try:
                cmd = convert.command(self._ffmpeg, job, dataclasses.replace(self._settings, codec=key), out)
                # the picture is copied: about as large as the source
                size = Path(job.path).stat().st_size if self._settings.with_picture and job.subs else 0
                return self._exporter._run_with_progress(cmd, progress, job.duration, size)
            except FFmpegError as exc:
                if key == fallback or not (c.apple or c.windows) or not encoder_failed(exc.details, (c.encoder,)):
                    raise


class ConvertDialog(BatchDialog):
    title = "conv.title"
    column = "conv.col.file"
    asks = ("conv.ask_stop.title", "conv.ask_stop.text", "conv.ask_stop.keep")

    def __init__(self, parent, tools, langs: tuple[str, ...], media_ext: str) -> None:
        super().__init__(parent, "conv.start")
        self.resize(900, 700)
        self._tools, self._ext = tools, media_ext
        self._media: list[convert.Media] = []
        add, add_dir = (self._t(Button(), k) for k in ("conv.add", "conv.add_dir"))
        add.clicked.connect(self._add_files)
        add_dir.clicked.connect(self._add_folder)

        self.with_picture = self._t(QRadioButton(), "conv.with_picture")
        self.audio_only = self._t(QRadioButton(), "conv.audio_only")
        self.with_picture.setChecked(True)
        self.codec = QComboBox()
        for c in codecs.CODECS:
            if not (c.apple and not IS_MAC or c.windows and not IS_WIN):
                self.codec.addItem(c.label, c.key)
        self.codec.setCurrentIndex(self.codec.findData("ac3"))
        self.bitrate = QLineEdit()
        self._t(self.bitrate, "conv.bitrate.auto", "setPlaceholderText")
        self.language = QComboBox()
        for code in ("", *langs):
            self.language.addItem("", code)
        self.channels = QComboBox()
        self._fill_channels()
        self.keep = self._t(Switch(), "conv.keep")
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
        del self._media[row]

    # -- settings and the plan per file ----------------------------------------------------------
    def settings(self) -> convert.ConvertSettings:
        return convert.ConvertSettings(codec=self.codec.currentData(), bitrate=self.bitrate.text().strip(),
                                       language=self.language.currentData(),
                                       with_picture=self.with_picture.isChecked(),
                                       keep_original=self.keep.isChecked(), out_dir=self._folder,
                                       channels=self.channels.currentData())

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
        self.start.setEnabled(any(convert.plan(m, s)[0] for m in self._media) and self._worker is None)

    def _new_worker(self) -> ConvertWorker:
        s = self.settings()
        return ConvertWorker(self._tools, [(i, m) for i, m in enumerate(self._media) if convert.plan(m, s)[0]], s)
