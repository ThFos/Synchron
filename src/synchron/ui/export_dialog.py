"""The window with the export settings, what it says about them, and remembering them for the next export."""
from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass, replace
from pathlib import Path

from PySide6.QtCore import QSettings, Qt
from PySide6.QtWidgets import (QComboBox, QDialog, QFileDialog, QFormLayout, QHBoxLayout, QLabel, QLineEdit,
                               QSizePolicy, QSpinBox, QVBoxLayout)

from synchron.core import codecs as ext
from synchron.i18n import IS_MAC, IS_WIN, tr
from synchron.models import AudioPlan, ExportSettings, SyncProfile

from .widgets import Button, ComboBox, Switch, hint

DUB_LANGS = ("gre", "eng", "fre", "ger", "ita", "spa", "tur", "und")   # ISO 639-2 codes
VIDEO_FILES = ("mp4", "mkv")
_WIDTH = 480


# ---------------------------------------------------------------------- remembering
def _usable(ex: ExportSettings, sound: bool) -> ExportSettings:
    """``ex`` with only choices that are offered here (it may come from another computer or an old project)."""
    files = tuple(ext.SOUND_FILES) if sound else VIDEO_FILES
    # files from the original app always say "aac" (it had no choice) -> auto
    return replace(ex, container=ex.container if ex.container in files else files[0],
                   audio_codec=ex.audio_codec if ex.audio_codec in {c.key for c in _codecs()} else "auto",
                   dub_language=ex.dub_language or "und")


def video_settings(ex: ExportSettings) -> ExportSettings:
    return _usable(ex, sound=False)


def _key(sound: bool) -> str:
    return "export/sound" if sound else "export/video"


def last_choice(settings: QSettings, sound: bool = False) -> ExportSettings:
    """What was chosen at the last export of this kind."""
    try:
        ex = ExportSettings.from_dict(json.loads(str(settings.value(_key(sound), "{}"))))
    except (ValueError, AttributeError):        # damaged: start again
        ex = ExportSettings()
    return _usable(ex, sound)


def remember_choice(settings: QSettings, ex: ExportSettings, sound: bool = False) -> None:
    settings.setValue(_key(sound), json.dumps(ex.to_dict()))


# ---------------------------------------------------------------------- what will happen
@dataclass
class Outcome:
    text: str               # what happens to the dub
    warning: str = ""
    possible: bool = True


def _how_encode(c: ext.Codec, br: str | None) -> str:
    s = tr("how.encode", codec=c.short, br=(f" {br}" if br else tr("how.lossless")))
    return s + tr("how.apple_br") if c.apple and br else s


def outcome(ex: ExportSettings, plan: AudioPlan, profile: SyncProfile, cuts_on: bool, ffprobe: str) -> Outcome:
    """What the export will do with these settings, from the same functions the export itself uses."""
    d = ext.audio_decision(profile.audio_path, ex, plan, cuts_on, ffprobe, track=profile.audio_track)
    text = (ext.describe_audio(d.info) or tr("files.dub")) + "  →  "
    if d.mode == "copy":
        text += tr("how.copy", ms=plan.offset_ms)
    else:
        text += _how_encode(d.codec, d.bitrate)
        reason = {"speed": tr("how.because_speed"), "cuts": tr("how.because_cuts"),
                  "offset": tr("how.because_offset"), "unknown": tr("how.because_unknown"),
                  "container": tr("how.because_container", c=ex.container.upper())}.get(d.why)
        if reason and not (d.why == "container" and ex.audio_codec != "auto"):
            text += " — " + reason
    video = ext.video_problem(profile.video_path, ex, ffprobe)
    if video:
        return Outcome(text, tr("warn.video_mp4", v=video.upper()), possible=False)
    if d.mode == "refused":
        return Outcome(text, tr("warn.no_mp4", c=d.codec.short), possible=False)
    if d.mode == "encode" and ext.is_mp4(ex.container) and d.codec.mp4 == "exp":
        return Outcome(text, tr("warn.exp_mp4", c=d.codec.short))
    if d.mode == "encode" and d.info:
        channels, (_, out_ch) = d.info.get("channels") or 0, ext.channel_plan(d.codec, d.info)
        if out_ch and out_ch < channels:
            alt = "AAC, Opus, FLAC" if channels > 6 else "AAC, E-AC3, AC3, Opus, FLAC"
            return Outcome(text, tr("warn.downmix", c=d.codec.short, max=ext.layout_name(out_ch),
                                    src=ext.layout_name(channels), alt=alt))
    return Outcome(text)


# ---------------------------------------------------------------------- the window
def _codecs() -> list[ext.Codec]:
    """The encoders of this computer: CoreAudio exists only on macOS, Media Foundation only on Windows."""
    return [c for c in ext.CODECS if (IS_MAC or not c.apple) and (IS_WIN or not c.windows)]


def _combo(items: list[tuple[str, str]], chosen: str) -> QComboBox:
    box = ComboBox()
    for text, data in items:
        box.addItem(text, data)
    box.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
    box.setMinimumContentsLength(14)
    box.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
    box.setCurrentIndex(max(0, box.findData(chosen)))
    return box


class ExportDialog(QDialog):
    """Asks for the settings of an export, of the video or of only the ``sound``, starting from ``ex``.

    ``explain``: what happens with some settings (``outcome``)."""

    def __init__(self, ex: ExportSettings, sound: bool, explain: Callable[[ExportSettings], Outcome],
                 parent=None) -> None:
        super().__init__(parent)
        self._start, self._sound, self._explain = ex, sound, explain
        self.setWindowTitle(tr("exp.title_sound" if sound else "exp.title"))
        names = [(tr(f"sound.{f}"), f) for f in ext.SOUND_FILES] if sound else [(tr(f"exp.{f}"), f)
                                                                                 for f in VIDEO_FILES]
        self.container = _combo(names, ex.container)
        self.codec = self._codec_box(ex.audio_codec)
        langs = DUB_LANGS if ex.dub_language in DUB_LANGS else (*DUB_LANGS, ex.dub_language)    # e.g. "jpn": keep it
        self.dub_lang = _combo([(tr("dublang." + c) if c in DUB_LANGS else c, c) for c in langs], ex.dub_language)
        self.dub_lang.setToolTip(tr("exp.lang.tip"))
        self.bitrate = QLineEdit(ex.audio_bitrate)
        self.bitrate.setPlaceholderText(tr("exp.bitrate.auto"))
        self.bitrate.setToolTip(tr("exp.bitrate.tip"))
        self.copy = self._switch("exp.copy", ex.copy_offset_only, tr("exp.copy.tip"))
        self.keep = self._switch("exp.keep", ex.keep_original_audio)
        self.transcode = self._switch("exp.transcode", ex.transcode_video, tr("exp.transcode.tip"))
        self.hwaccel = _combo([(v, v) for v in (("auto", "videotoolbox", "none") if IS_MAC else
                                                ("auto", "nvenc", "qsv", "amf", "none"))], ex.hwaccel)
        self.quality = QSpinBox()
        self.quality.setRange(0, 51)
        self.quality.setValue(int(float(ex.video_quality)) if ex.video_quality.replace(".", "", 1).isdigit() else 20)
        self.quality.setToolTip(tr("exp.quality.tip"))
        self.info, self.warning = QLabel(), QLabel()
        self.info.setObjectName("Info")
        for label in (self.info, self.warning):
            label.setWordWrap(True)
        self.ok = Button(tr("exp.next"))
        self.ok.setDefault(True)
        self.ok.clicked.connect(self.accept)
        cancel = Button(tr("cut.cancel"))
        cancel.setAutoDefault(False)
        cancel.clicked.connect(self.reject)

        self._form = self._rows(("exp.container", self.container), ("exp.codec", self.codec),
                                ("exp.bitrate", self.bitrate), ("exp.lang", self.dub_lang))
        self._video_form = self._rows(("exp.hwaccel", self.hwaccel), ("exp.quality", self.quality))
        buttons = QHBoxLayout()
        buttons.addStretch(1)
        buttons.addWidget(cancel)
        buttons.addWidget(self.ok)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, 18, 20, 18)
        lay.setSpacing(12)
        lay.addLayout(self._form)
        for w in (self.copy, self.keep, self.transcode):
            lay.addWidget(w)
        lay.addLayout(self._video_form)
        for w in (self.info, self.warning, hint(tr("exp.remembered"))):
            lay.addWidget(w)
        lay.addStretch(1)
        lay.addLayout(buttons)
        self.setFixedWidth(_WIDTH)

        for box in (self.container, self.codec, self.dub_lang, self.hwaccel):
            box.currentIndexChanged.connect(self._refresh)
        for switch in (self.copy, self.keep, self.transcode):
            switch.toggled.connect(self._refresh)
        self.bitrate.editingFinished.connect(self._refresh)
        self.quality.valueChanged.connect(self._refresh)
        self._refresh()

    @staticmethod
    def _switch(key: str, on: bool, tip: str = "") -> Switch:
        s = Switch(tr(key))
        s.setToolTip(tip)
        s.setChecked(on)
        return s

    @staticmethod
    def _codec_box(chosen: str) -> QComboBox:
        box, family = _combo([(tr("exp.auto"), "auto")], "auto"), None
        for c in _codecs():
            if c.family != family:
                box.insertSeparator(box.count())
                family = c.family
            box.addItem(c.label, c.key)
        box.setMaxVisibleItems(box.count())
        box.setCurrentIndex(max(0, box.findData(chosen)))
        return box

    @staticmethod
    def _rows(*rows) -> QFormLayout:
        form = QFormLayout()
        form.setLabelAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        for key, widget in rows:
            form.addRow(QLabel(tr(key)), widget)
        return form

    def settings(self) -> ExportSettings:
        return replace(self._start, container=self.container.currentData(), audio_codec=self.codec.currentData(),
                       audio_bitrate=self.bitrate.text().strip(), keep_original_audio=self.keep.isChecked(),
                       transcode_video=self.transcode.isChecked(), hwaccel=self.hwaccel.currentData(),
                       video_quality=str(self.quality.value()), copy_offset_only=self.copy.isChecked(),
                       dub_language=self.dub_lang.currentData())

    def _refresh(self, *_) -> None:
        """Show only the settings that count with the ones chosen, and what will happen."""
        ex = self.settings()
        only = ext.SOUND_FILES.get(ex.container)            # the one codec of a WAV or MP3
        codec = ext.BY_KEY.get(only or ex.audio_codec)
        self._form.setRowVisible(self.codec, not only)
        self._form.setRowVisible(self.dub_lang, not only)
        self._form.setRowVisible(self.bitrate, codec is not None and not codec.lossless)
        self.copy.setVisible(codec is not None and not only)
        self.keep.setVisible(not self._sound)
        self.transcode.setVisible(not self._sound)
        for w in (self.hwaccel, self.quality):
            self._video_form.setRowVisible(w, not self._sound and ex.transcode_video)
        result = self._explain(ex)
        self.info.setText(result.text)
        self.warning.setVisible(bool(result.warning))
        self.warning.setText("⚠ " + result.warning)
        self.warning.setObjectName("Warn" if result.possible else "Error")
        self.warning.style().unpolish(self.warning)
        self.warning.style().polish(self.warning)
        self.ok.setEnabled(result.possible)
        self.layout().activate()
        self.setFixedHeight(self.layout().totalHeightForWidth(_WIDTH))


def ask_settings(ex: ExportSettings, sound: bool, explain: Callable[[ExportSettings], Outcome],
                 parent=None) -> ExportSettings | None:
    """The settings chosen; None if cancelled."""
    dialog = ExportDialog(ex, sound, explain, parent)
    chosen = dialog.settings() if dialog.exec() else None
    dialog.deleteLater()
    return chosen


# ---------------------------------------------------------------------- the file
def ask_file(parent, video_path: str, container: str) -> str:
    """Where to save; empty if cancelled."""
    video, suffix = Path(video_path), "." + container
    default = video.with_name(f"{video.stem} [{tr('dlg.export_suffix')}]{suffix}")
    path, _ = QFileDialog.getSaveFileName(parent, tr("dlg.export_title"), str(default),
                                          f"{container.upper()} (*{suffix})")
    return path + suffix if path and not path.lower().endswith(suffix) else path


def is_same_file(a: str, b: str) -> bool:
    try:
        return Path(a).samefile(b)
    except OSError:             # not there (yet)
        return False
