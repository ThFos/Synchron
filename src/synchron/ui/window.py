"""Main window of the Mac UI: collapsible sections, Greek/English, projects."""
from __future__ import annotations

import copy
import json
import logging
import os
import subprocess
from dataclasses import replace
from pathlib import Path

from PySide6.QtCore import QEvent, QSettings, QStandardPaths, Qt, QTimer
from PySide6.QtGui import QAction, QActionGroup, QKeySequence, QRegularExpressionValidator, QShortcut
from PySide6.QtWidgets import (QAbstractItemView, QComboBox, QFileDialog,
                               QFormLayout, QFrame, QGridLayout, QHBoxLayout, QLabel, QListWidget,
                               QListWidgetItem, QMainWindow, QMenu, QMessageBox, QProgressBar,
                               QScrollArea, QSplitter, QStackedWidget, QToolBar,
                               QVBoxLayout, QWidget)

from synchron.core import codecs as ext
from synchron.core import sync_engine
from synchron.core.cuts import active_cuts, clipped_cuts, set_gap
from synchron.core.ffmpeg_utils import FFmpegError, resolve_tools
from synchron.core.scene_match import READERS
from synchron.core.video_processor import Exporter, probe, replaces_source
from synchron.gui.waveform_widget import WaveformWidget
from synchron.gui.workers import ExportWorker, stop_jobs
from synchron.logging_setup import log_dir
from synchron.models import STANDARD_FPS, ExportSettings, SyncProfile, SyncSettings
from synchron.persistence import project_store as ps

from .batch import BatchDialog
from .convert_dialog import ConvertDialog
from .cuts import (BlackDetectWorker, CutPreviewWorker, black_cuts, cleanup_previews, player_offset_ms, preview_path,
                   preview_plan, src_at_video)
from synchron.gui.hdwave import L1, HDWorker
from .dub_picture import DubPicture, DubPictureBar, DubPlace, Hold, USUAL_OPACITY, dub_place
from .export_dialog import (DUB_LANGS, ask_file, ask_settings, last_choice, outcome, remember_choice,
                            video_settings)
from .help import HelpDialog
from .icons import icon
from .parts import Dub, PartBox, PartEditor, part_note
from .player import Player, fmt_dur, fmt_pos
from .queue_dialog import QueueDialog
from .scenes import (AutoMatchWorker, SceneBox, SceneMatchWorker, SoundMatchWorker, chosen_settings,
                     look_at)
from .starts import StartLock, StartsBox, matching_offset_ms
from .style import color, use, wave_colors
from .theme import SCHEMES, Theme
from .tour import TOURS, TourDialog, take_unseen
from .timeline import TimelineFilter
from .updates import Updates
from synchron.i18n import IS_MAC, IS_WIN, LANGS, lang, relabel, tr
from .widgets import (Button, ComboBox, CutRow, ElidedLabel, ExportArrow, ExportButton, FadeAway, FileCard, Section,
                      ShiftSpin, Switch, ToolButton, WholeSpin, hint, set_label_icon)

log = logging.getLogger(__name__)

# the same rates (and values) as the classic interface, plus the common higher ones
FPS_VALUES = tuple(STANDARD_FPS) + (50.0, 59.94, 60.0)
FPS_NAMES = [f"{v:g}" for v in FPS_VALUES]
VIDEO_EXT = "*.mp4 *.mkv *.mov *.avi *.m4v *.ts *.m2ts *.webm *.wmv *.mpg *.mpeg"
DUB_EXT = ("*.mp3 *.wav *.aac *.m4a *.ac3 *.eac3 *.dts *.thd *.flac *.opus *.ogg *.mka *.wv *.tta "
           "*.mp2 *.aiff *.aif *.wma " + VIDEO_EXT)
MAX_RECENT = 8



def fps_value(text: str) -> float:
    t = (text or "").strip().replace(",", ".")
    try:
        v = float(t)
        return v if v > 0 else 25.0
    except ValueError:
        return 25.0


def fps_name(v: float) -> str:
    for n in FPS_NAMES:
        if abs(fps_value(n) - v) < 0.01:
            return n
    return f"{v:.3f}".rstrip("0").rstrip(".")


def reveal(path: str) -> None:
    if IS_MAC:
        subprocess.Popen(["open", "-R", path])
    elif IS_WIN:
        subprocess.Popen(f'explorer /select,"{os.path.normpath(path)}"')
    else:
        subprocess.Popen(["xdg-open", str(Path(path).parent)])


def open_file(path: str) -> None:
    if IS_WIN:
        os.startfile(path)  # noqa: S606
    else:
        subprocess.Popen(["open" if IS_MAC else "xdg-open", path])


def app_data_dir() -> Path:
    base = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.GenericDataLocation)
    d = Path(base or Path.home()) / "Synchron"
    d.mkdir(parents=True, exist_ok=True)
    return d


class MainWindow(QMainWindow):
    def __init__(self, config):
        super().__init__()
        self.config = config
        self.settings = QSettings("Synchron", "Synchron")
        self.tools = None
        try:
            self.tools = resolve_tools(config.ffmpeg_path, config.ffprobe_path)
        except FFmpegError as exc:
            log.error("FFmpeg not found: %s", exc)
        audio_cfg = config.section("audio") or {}
        self.exporter = Exporter(self.tools, stretch_backend=audio_cfg.get("stretch_backend", "auto")) \
            if self.tools else None
        self._export = last_choice(self.settings)
        self.wf_rate = int(audio_cfg.get("waveform_sample_rate", 8000))

        self.profile = SyncProfile(name="")
        self.project_path: str | None = None
        self.video_info = None
        self.dub_info = None
        self.dub_detail = None
        self._loading = False
        self._workers: list = []
        self._export_worker = None
        self._tr: list = []
        self.cuts: list[dict] = []
        self._cut_rows: list = []
        self._dub_hd = None
        self._wave_loads: dict = {}      # lane -> the worker reading its waveform; older ones are ignored
        self._preview_token = 0
        self._preview_audio = None
        self._preview_tempo = 1.0
        self._last_tempo = 1.0
        self.dub_tracks: list[dict] = []
        self.video_tracks: list[dict] = []
        self._start_lock = StartLock()
        self._last_keep_pitch = True
        self._black_worker = None
        self._blacks: list[list] = []   # black screens found: in the video, in the dub
        self._convert: ConvertDialog | None = None
        self._queue: QueueDialog | None = None
        self._preview_worker = None
        self._hist: list[dict] = []
        self._hist_i = -1
        self._restoring = False
        self._hist_timer = QTimer(self)
        self._hist_timer.setSingleShot(True)
        self._hist_timer.setInterval(450)
        self._hist_timer.timeout.connect(self._hist_push)
        self._preview_timer = QTimer(self)
        self._preview_timer.setSingleShot(True)
        self._preview_timer.setInterval(700)
        self._preview_timer.timeout.connect(self._render_preview)

        self.theme = Theme(self.settings, self)
        self._fading = None              # the old look, while the theme changes
        self.setStyleSheet(use(self.theme.dark))
        self.setAcceptDrops(True)
        self.updates = Updates(self, self._start_worker)   # update check: startup + Help menu
        self._build_actions()
        self._build_menus()
        self._build_toolbar()
        self._build_central()
        self._build_shortcuts()
        self.statusBar().setSizeGripEnabled(False)

        self._autosave = QTimer(self)
        self._autosave.setSingleShot(True)
        self._autosave.setInterval(1500)
        self._autosave.timeout.connect(self._save_session)

        lang.changed.connect(self._on_language)
        self.theme.aboutToChange.connect(self._keep_old_look)
        self.theme.changed.connect(self._on_theme)
        self._set_icons()
        self._ready = True
        self.retranslate()
        self._restore_geometry()
        self._update_pages()
        self._on_change(mark=False)
        self.setWindowModified(False)
        self.statusBar().showMessage(tr("status.ready"))
        self._hist_reset()
        if not self.tools:
            QTimer.singleShot(300, lambda: self._error(tr("err.ffmpeg")))

    # ------------------------------------------------------------------ helpers
    def _start_worker(self, w) -> None:
        """Start a background thread, keeping it referenced until it finishes (dropping a running QThread
        aborts the app)."""
        w.finished.connect(lambda: self._workers.remove(w) if w in self._workers else None)
        self._workers.append(w)
        w.start()

    @property
    def _ffprobe(self) -> str:
        return self.tools.ffprobe if self.tools else "ffprobe"

    def _lost_start(self, path: str, stream: str) -> float:
        return ext.lost_start(path, self._ffprobe, stream)

    def _t(self, obj, key: str, method: str = "setText"):
        self._tr.append((obj, key, method))
        return obj

    def _error(self, msg: str) -> None:
        QMessageBox.warning(self, tr("err.title"), msg)

    # ------------------------------------------------------------------ UI build
    def _build_actions(self) -> None:
        self._icons: list = []          # (action, icon name): drawn again when the theme changes

        def act(key, icon, slot, shortcut=None, tip=None):
            a = QAction("", self)
            if icon is not None:
                self._icons.append((a, icon))
            a.triggered.connect(slot)
            if shortcut:
                a.setShortcut(QKeySequence(shortcut))
            self._t(a, key)
            if tip:
                self._t(a, tip, "setToolTip")
            return a

        self.a_new = act("act.new", "new", self.new_project, "Ctrl+N", "act.new.tip")
        self.a_open = act("act.open", "open", self.open_project_dialog, "Ctrl+O", "act.open.tip")
        self.a_save = act("act.save", "save", self.save_project, "Ctrl+S", "act.save.tip")
        self.a_save_as = act("menu.save_as", None, self.save_project_as, "Ctrl+Shift+S")
        self.a_undo = act("act.undo", "undo", self.undo, None, "act.undo.tip")
        self.a_undo.setShortcuts(QKeySequence.keyBindings(QKeySequence.StandardKey.Undo))
        self.a_redo = act("act.redo", "redo", self.redo, None, "act.redo.tip")
        redo_keys, seen = [], set()
        for k in (QKeySequence.keyBindings(QKeySequence.StandardKey.Redo)
                  + [QKeySequence("Ctrl+Shift+Z"), QKeySequence("Ctrl+Y")]):
            if k.toString() not in seen:
                seen.add(k.toString())
                redo_keys.append(k)
        self.a_redo.setShortcuts(redo_keys)
        self.a_video = act("act.video", "film", self.choose_video, "Ctrl+1", "act.video.tip")
        self.a_dub = act("act.dub", "mic", self.choose_dub, "Ctrl+2", "act.dub.tip")
        self.a_export = act("act.export", "export", self.export, "Ctrl+E", "act.export.tip")
        self.a_export_sound = act("act.export_sound", "mic", self.export_sound, "Ctrl+Shift+E", "act.export_sound.tip")
        self.a_help = act("act.help", "help", lambda: self.show_help(0), "Ctrl+?")
        self.a_about = act("menu.about", None, lambda: self.show_help(2))
        self.a_whatsnew = act("menu.whatsnew", None, lambda: self.show_help(3))
        self.a_tour = act("menu.tour", None, lambda: self.show_tour(TOURS))
        self.a_updates = act("menu.updates", None, lambda: self.updates.check_now())
        self.a_updates_auto = act("menu.updates_auto", None, lambda on: self.updates.set_enabled(on))
        self.a_updates_auto.setCheckable(True)
        self.a_updates_auto.setChecked(self.updates.enabled)
        self.a_log = act("menu.log", None, lambda: open_file(str(log_dir())))
        self.a_about.setMenuRole(QAction.MenuRole.AboutRole)
        self.a_preset_save = act("menu.preset_save", None, self.save_preset)
        self.a_preset_load = act("menu.preset_load", None, self.load_preset)
        self.a_expand = act("menu.expand_all", None, lambda: self._all_sections(True))
        self.a_collapse = act("menu.collapse_all", None, lambda: self._all_sections(False))
        self.a_convert = act("act.convert", None, self.open_convert)
        self.a_queue = act("act.queue", None, self.open_queue)

    def _set_icons(self) -> None:
        for a, name in self._icons:
            a.setIcon(icon(name, color("text")))
        self.theme_btn.setIcon(icon("sun" if self.theme.dark else "moon", color("text")))   # what a click switches to
        for card in (self.video_card, self.dub_card):
            card.refresh_icon()
        for label, name, tone in self.welcome_icons:
            set_label_icon(label, name, tone, 48)
        self.player.refresh()
        self._set_wave_look()

    def _set_wave_look(self) -> None:
        self.waveform.set_look(wave_colors(), icon("volume", color("text")), icon("muted", color("muted")))

    def _build_menus(self) -> None:
        mb = self.menuBar()
        self.m_file = self._t(mb.addMenu(""), "menu.file", "setTitle")
        for a in (self.a_new, self.a_open):
            self.m_file.addAction(a)
        self.m_recent = self._t(self.m_file.addMenu(""), "menu.recent", "setTitle")
        self.m_recent.aboutToShow.connect(self._fill_recent_menu)
        self.m_file.addSeparator()
        for a in (self.a_save, self.a_save_as):
            self.m_file.addAction(a)
        self.m_file.addSeparator()
        for a in (self.a_video, self.a_dub):
            self.m_file.addAction(a)
        self.m_file.addSeparator()
        for a in (self.a_preset_save, self.a_preset_load):
            self.m_file.addAction(a)
        self.m_file.addSeparator()
        self.m_file.addAction(self.a_export)
        self.m_file.addAction(self.a_export_sound)
        self.m_edit = self._t(mb.addMenu(""), "menu.edit", "setTitle")
        self.m_edit.addAction(self.a_undo)
        self.m_edit.addAction(self.a_redo)
        self.m_edit.addSeparator()
        self.m_reader = self._t(self.m_edit.addMenu(""), "menu.reader", "setTitle")
        self._reader_actions = QActionGroup(self)
        for choice in READERS:
            a = self._t(QAction("", self._reader_actions), "menu.reader." + choice)
            a.setCheckable(True)
            a.setChecked(choice == self.settings.value("scene_reader", "auto"))
            a.triggered.connect(lambda _=False, c=choice: self._set_scene_reader(c))
            self.m_reader.addAction(a)
        self.m_view = self._t(mb.addMenu(""), "menu.view", "setTitle")
        self.m_view.addAction(self.a_expand)
        self.m_view.addAction(self.a_collapse)
        self.m_view.addSeparator()
        self.m_lang = self._t(self.m_view.addMenu(""), "menu.language", "setTitle")
        self._lang_actions = {}
        for code, name in LANGS.items():
            a = QAction(name, self)
            a.setCheckable(True)
            a.triggered.connect(lambda _=False, c=code: lang.set(c))
            self.m_lang.addAction(a)
            self._lang_actions[code] = a
        self.m_theme = self._t(self.m_view.addMenu(""), "menu.theme", "setTitle")
        self._theme_actions = {}
        for choice in SCHEMES:
            a = self._t(QAction("", self), "menu.theme." + choice)
            a.setCheckable(True)
            a.triggered.connect(lambda _=False, c=choice: self.theme.set(c))
            self.m_theme.addAction(a)
            self._theme_actions[choice] = a
        self.m_tools = self._t(mb.addMenu(""), "menu.tools", "setTitle")
        self.m_tools.addAction(self.a_convert)
        self.m_tools.addAction(self.a_queue)
        self.m_help = self._t(mb.addMenu(""), "menu.help", "setTitle")
        self.m_help.addAction(self.a_help)
        self.m_help.addAction(self.a_whatsnew)
        self.m_help.addAction(self.a_tour)
        self.m_help.addSeparator()
        self.m_help.addAction(self.a_updates)
        self.m_help.addAction(self.a_updates_auto)
        self.m_help.addSeparator()
        self.m_help.addAction(self.a_log)
        self.m_help.addAction(self.a_about)

    def _build_toolbar(self) -> None:
        tb = QToolBar()
        tb.setMovable(False)
        self.addToolBar(tb)
        for a in (self.a_new, self.a_open, self.a_save):
            tb.addWidget(ToolButton(a))
        tb.addSeparator()
        for a in (self.a_undo, self.a_redo):
            tb.addWidget(ToolButton(a, text=False))
        self.project_lbl = ElidedLabel()
        self.project_lbl.setObjectName("Project")
        tb.addWidget(self.project_lbl)
        self.theme_btn = ToolButton(text=False)
        self.theme_btn.clicked.connect(self.theme.toggle)
        tb.addWidget(self.theme_btn)
        self.lang_combo = ComboBox()
        self.lang_combo.setObjectName("Language")
        for code, name in LANGS.items():
            self.lang_combo.addItem(name, code)
        self.lang_combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToContents)
        self.lang_combo.currentIndexChanged.connect(lambda _: lang.set(self.lang_combo.currentData()))
        tb.addWidget(self.lang_combo)
        tb.addWidget(ToolButton(self.a_help, text=False))

    def _build_central(self) -> None:
        # Left: welcome page or editor (player + waveform)
        self.player = Player()
        editor = QSplitter(Qt.Orientation.Vertical)
        editor.setHandleWidth(12)
        editor.setContentsMargins(14, 14, 6, 10)
        editor.addWidget(self._build_picture())
        self.editor_split = editor
        self.waveform = None
        self._new_waveform()
        editor.setStretchFactor(0, 3)
        editor.setSizes([600, 300])
        self.pages = QStackedWidget()
        self.pages.addWidget(self._build_welcome())
        self.pages.addWidget(editor)

        # Right: panel with collapsible sections
        panel = QWidget()
        panel.setObjectName("Panel")
        pv = QVBoxLayout(panel)
        pv.setContentsMargins(6, 14, 8, 6)
        pv.setSpacing(10)
        self.sections: list[Section] = []
        pv.addWidget(self._build_files_section())
        pv.addWidget(self._build_offset_section())
        pv.addWidget(self._build_speed_section())
        pv.addWidget(self._build_cuts_section())
        pv.addWidget(self._build_summary_section())
        pv.addStretch(1)
        scroll = QScrollArea()
        scroll.setWidget(panel)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.export_btn = self._t(ExportButton(), "exp.button")
        self.export_btn.clicked.connect(self.export)
        more = QMenu(self)
        more.addAction(self.a_export_sound)
        self.export_arrow = self._t(ExportArrow(self.export_btn, more), "exp.more", "setToolTip")
        self._t(self.export_arrow, "exp.more", "setAccessibleName")
        right = QWidget()
        rv = QVBoxLayout(right)
        rv.setContentsMargins(0, 0, 0, 10)
        rv.addWidget(scroll, 1)
        btn_row = QHBoxLayout()
        btn_row.setContentsMargins(6, 2, 14, 0)
        btn_row.setSpacing(1)
        btn_row.addWidget(self.export_btn, 1)
        btn_row.addWidget(self.export_arrow)
        rv.addLayout(btn_row)
        right.setMinimumWidth(420)

        self.main_split = QSplitter(Qt.Orientation.Horizontal)
        self.main_split.addWidget(self.pages)
        self.main_split.addWidget(right)
        self.main_split.setStretchFactor(0, 1)
        self.main_split.setSizes([800, 440])
        self.main_split.setFocusPolicy(Qt.FocusPolicy.ClickFocus)   # a click outside a box ends the typing in it
        self.setCentralWidget(self.main_split)

        self.player.positionChanged.connect(self._on_position)
        self.player.set_video_muted(True)

    def _build_picture(self) -> QWidget:
        """The player, and under it the option to show the dub's own picture."""
        try:
            percent = int(self.settings.value("dub_picture_opacity", USUAL_OPACITY))
        except (TypeError, ValueError):
            percent = USUAL_OPACITY
        self._hold: Hold | None = None
        self.dub_bar = DubPictureBar(self.settings.value("dub_picture", "false") == "true", percent)
        self.dub_bar.toggled.connect(self._on_dub_picture)
        self.dub_bar.opacityChanged.connect(self._on_dub_opacity)
        self.player.view.set_opacity(self.dub_bar.slider.value() / 100)
        self.player.view.ffmpeg = self.tools.ffmpeg if self.tools else ""
        self.dub_picture = DubPicture(self.player._video, self.player.view, self._dub_place, self._start_worker,
                                      self.tools.ffmpeg if self.tools else "", self)
        box = QWidget()
        v = QVBoxLayout(box)
        v.setContentsMargins(0, 0, 0, 0)
        v.addWidget(self.player, 1)
        v.addWidget(self.dub_bar)
        return box

    def _new_waveform(self) -> None:
        """(Re)create the waveform widget — the original has no way to clear the dub lane."""
        sizes = self.editor_split.sizes()
        old = self.waveform
        w = WaveformWidget()
        self.parts = PartEditor(w.canvas, self._dub, parent=w)
        self.parts.edited.connect(self._set_cuts)
        self.parts.chosen.connect(lambda _i: self.part_box.refresh())
        self.parts.refused.connect(lambda text: self.statusBar().showMessage(text, 5000))
        self._timeline = TimelineFilter(w.canvas, self.seek_to, parent=w, parts=self.parts)
        w.canvas.installEventFilter(self._timeline)
        self._timeline.offset_locked = self.lock_btn.isChecked() if hasattr(self, "lock_btn") else False
        w.canvas.setToolTip(tr("wf.tip"))
        w.offsetChanged.connect(lambda ms: self.offset_spin.setValue(ms))
        w.videoMuted.connect(self.player.set_video_muted)
        w.dubMuted.connect(self.player.set_dub_muted)
        w.gainChanged.connect(self.player.set_gain)
        if old is not None:
            self.editor_split.replaceWidget(1, w)
            old.deleteLater()
            self.editor_split.setSizes(sizes)
        else:
            self.editor_split.addWidget(w)
        self.editor_split.setStretchFactor(1, 2)        # belongs to the widget: without it only the picture shrinks
        self.waveform = w
        self._set_wave_look()
        self.player.set_video_muted(True)
        self.player.set_dub_muted(False)
        for lane in w.gains:
            self.player.set_gain(lane, 0)

    def _build_welcome(self) -> QWidget:
        page = QWidget()
        outer = QVBoxLayout(page)
        outer.setContentsMargins(14, 14, 6, 10)
        box = QFrame()
        box.setObjectName("Welcome")
        v = QVBoxLayout(box)
        v.setContentsMargins(30, 30, 30, 30)
        v.setSpacing(12)
        pictures = QHBoxLayout()
        pictures.setSpacing(22)
        pictures.addStretch(1)
        self.welcome_icons = [(QLabel(), "film", "video"), (QLabel(), "mic", "dub")]
        for label, *_ in self.welcome_icons:
            pictures.addWidget(label)
        pictures.addStretch(1)
        title = self._t(QLabel(), "welcome.title")
        title.setObjectName("WelcomeTitle")
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        title.setWordWrap(True)
        sub = self._t(hint(), "welcome.sub")
        sub.setAlignment(Qt.AlignmentFlag.AlignCenter)
        row = QHBoxLayout()
        row.addStretch(1)
        for key, slot in (("welcome.pick_video", self.choose_video), ("welcome.pick_dub", self.choose_dub),
                          ("welcome.open_project", self.open_project_dialog)):
            b = self._t(Button(), key)
            b.setMinimumHeight(34)
            b.clicked.connect(slot)
            row.addWidget(b)
        row.addStretch(1)
        self.recent_title = self._t(QLabel(), "welcome.recent")
        rf = self.recent_title.font()
        rf.setBold(True)
        self.recent_title.setFont(rf)
        self.recent_list = QListWidget()
        self.recent_list.setMaximumHeight(170)
        self.recent_list.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.recent_list.itemActivated.connect(lambda it: self.open_project(it.data(Qt.ItemDataRole.UserRole)))
        v.addStretch(1)
        v.addLayout(pictures)
        v.addWidget(title)
        v.addWidget(sub)
        v.addSpacing(8)
        v.addLayout(row)
        v.addSpacing(16)
        v.addWidget(self.recent_title)
        v.addWidget(self.recent_list)
        v.addStretch(1)
        outer.addWidget(box)
        return page

    def _section(self, key: str, title_key: str, expanded=True, nested=False) -> Section:
        s = Section(key, "", expanded=expanded, nested=nested)
        self._t(s, title_key, "set_title")
        if not nested:
            self.sections.append(s)
        return s

    def _build_files_section(self) -> Section:
        s = self.files_section = self._section("files", "sec.files")
        self.video_card = FileCard("film", "video")
        self.video_card.chooseRequested.connect(self.choose_video)
        self.video_card.trackChosen.connect(self._choose_video_track)
        self._t(self.video_card.track, "files.video_track.tip", "setToolTip")
        self.dub_card = FileCard("mic", "dub")
        self.dub_card.chooseRequested.connect(self.choose_dub)
        self.dub_card.trackChosen.connect(self._choose_dub_track)
        self._t(self.dub_card.track, "files.track.tip", "setToolTip")
        s.add(self.video_card)
        s.add(self.dub_card)
        s.add(self._t(hint(), "files.drop_hint"))
        return s

    def _build_offset_section(self) -> Section:
        s = self.offset_section = self._section("offset", "sec.offset")
        self.offset_spin = ShiftSpin()
        self.offset_spin.setObjectName("Big")
        self.offset_spin.setRange(-36_000_000, 36_000_000)
        self.offset_spin.setDecimals(1)
        self.offset_spin.setSingleStep(1)
        self.offset_spin.setSuffix(" ms")
        self.offset_spin.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.offset_spin.setKeyboardTracking(False)
        self._t(self.offset_spin, "off.tip", "setToolTip")
        self.offset_spin.valueChanged.connect(lambda _: self._on_change())
        self.frames_lbl = hint()
        self.frames_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        s.add(self.offset_spin)
        s.add(self.frames_lbl)
        grid = QGridLayout()
        grid.setSpacing(6)
        for col in range(4):
            grid.setColumnStretch(col, 1)
        specs = [(0, 0, "−1 s", lambda: self.nudge_ms(-1000)), (0, 1, "−100 ms", lambda: self.nudge_ms(-100)),
                 (0, 2, None, lambda: self.nudge_frames(-1)),
                 (1, 0, "+1 s", lambda: self.nudge_ms(1000)), (1, 1, "+100 ms", lambda: self.nudge_ms(100)),
                 (1, 2, None, lambda: self.nudge_frames(1))]
        self._frame_btns = []
        for r, c, text, fn in specs:
            b = Button(text or "")
            b.setObjectName("Nudge")
            b.clicked.connect(fn)
            if text is None:
                self._t(b, "off.frame_back" if r == 0 else "off.frame_fwd")
            grid.addWidget(b, r, c)
        for extra, fn in (("−10 ms", lambda: self.nudge_ms(-10)), ("+10 ms", lambda: self.nudge_ms(10))):
            b = Button(extra)
            b.setObjectName("Nudge")
            b.clicked.connect(fn)
            grid.addWidget(b, 0 if extra.startswith("−") else 1, 3)
        s.add(grid)
        reset = self._t(Button(), "off.reset")
        reset.clicked.connect(lambda: self.offset_spin.setValue(0))
        self.lock_btn = self._t(Switch(), "off.lock")
        self._t(self.lock_btn, "off.lock.tip", "setToolTip")
        self.lock_btn.setChecked(str(self.settings.value("offset_locked", "false")).lower() == "true")
        self.lock_btn.toggled.connect(self._on_lock)
        row = QHBoxLayout()
        row.addWidget(self._t(hint(), "off.hint"), 1)
        row.addWidget(reset, 0, Qt.AlignmentFlag.AlignTop)
        s.add(row)
        self.starts = StartsBox()
        self.starts.matchRequested.connect(self._match_starts)
        self.starts.lockRequested.connect(self._lock_start)
        s.add(self.starts)
        s.add(self.lock_btn)
        pv = self._section("preview", "sec.preview", expanded=False, nested=True)
        self.latency = WholeSpin()
        self.latency.setRange(-500, 1000)
        self.latency.setSingleStep(10)
        self.latency.setSuffix(" ms")
        try:
            self.latency.setValue(int(self.settings.value("preview_latency_ms", 0)))
        except (TypeError, ValueError):
            pass
        self.latency.valueChanged.connect(self._on_latency)
        lf = QFormLayout()
        self.lbl_latency = self._t(QLabel(), "pv.latency")
        lf.addRow(self.lbl_latency, self.latency)
        pv.add(lf)
        pv.add(self._t(hint(), "pv.latency.hint"))
        s.add(pv)
        return s

    def _preview_offset(self, offset_ms: float) -> float:
        return player_offset_ms(offset_ms, self.latency.value() if hasattr(self, "latency") else 0,
                                (self.dub_detail or {}).get("delay") or 0.0, self._plan().tempo,
                                bool(self._preview_audio))

    def _on_latency(self, v: int) -> None:
        self.settings.setValue("preview_latency_ms", int(v))
        self.player.set_offset(self._preview_offset(self.offset_spin.value()))

    def _fps_combo(self) -> QComboBox:
        c = ComboBox()
        c.setEditable(True)
        c.setValidator(QRegularExpressionValidator(r"[1-9]\d{0,2}([.,]\d{0,3})?", c))    # anything else would count as 25
        c.lineEdit().setPlaceholderText("25")                                           # and so does an empty box
        c.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)      # Enter doesn't add what was typed to the list
        c.addItems(FPS_NAMES)
        c.setCurrentText("25")
        c.currentTextChanged.connect(lambda _: self._on_change())
        c.setMinimumWidth(90)
        # after the wheel, keys like C aren't typed in it (after setEditable, that sets it too on macOS)
        c.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        return c

    def _build_speed_section(self) -> Section:
        s = self.speed_section = self._section("speed", "sec.speed", expanded=False)
        self.suggest_box = QFrame()
        self.suggest_box.setObjectName("Suggest")
        sb = QVBoxLayout(self.suggest_box)
        self.suggest_lbl = QLabel()
        self.suggest_lbl.setWordWrap(True)
        self.suggest_btn = self._t(Button(), "fps.apply")
        self.suggest_btn.clicked.connect(self._apply_suggestion)
        sb.addWidget(self.suggest_lbl)
        r = QHBoxLayout()
        r.addStretch(1)
        r.addWidget(self.suggest_btn)
        sb.addLayout(r)
        self.suggest_box.setVisible(False)
        self._suggestion = None
        s.add(self.suggest_box)

        self.fps_enable = self._t(Switch(), "fps.enable")
        self.fps_enable.toggled.connect(lambda _: self._on_change())
        s.add(self.fps_enable)
        s.add(self._t(hint(), "fps.hint"))
        form = QFormLayout()
        form.setLabelAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        self.audio_fps = self._fps_combo()
        self.video_fps = self._fps_combo()
        self.lbl_audio_fps = self._t(QLabel(), "fps.audio")
        self.lbl_video_fps = self._t(QLabel(), "fps.video")
        form.addRow(self.lbl_audio_fps, self.audio_fps)
        form.addRow(self.lbl_video_fps, self.video_fps)
        s.add(form)
        self.fps_note = hint()          # where the dub's fps comes from
        s.add(self.fps_note)

        st = self._section("stretch", "sec.stretch", expanded=False, nested=True)
        self.str_enable = self._t(Switch(), "str.enable")
        self.str_enable.toggled.connect(lambda _: self._on_change())
        self.str_factor = ShiftSpin()
        self.str_factor.setRange(0.25, 4.0)
        self.str_factor.setDecimals(5)
        self.str_factor.setSingleStep(0.0001)
        self._t(self.str_factor, "str.factor.tip", "setToolTip")
        self.str_factor.setValue(1.0)
        self.str_factor.setKeyboardTracking(False)
        self.str_factor.valueChanged.connect(lambda _: self._on_change())
        self.str_pitch = self._t(Switch(), "str.pitch")
        self.str_pitch.setChecked(True)
        self.str_pitch.toggled.connect(lambda _: self._on_change())
        f2 = QFormLayout()
        self.lbl_factor = self._t(QLabel(), "str.factor")
        f2.addRow(self.lbl_factor, self.str_factor)
        st.add(self.str_enable)
        st.add(f2)
        st.add(self._t(hint(), "str.hint"))
        s.add(st)
        self.sub_stretch = st
        # applies to every speed change (fps correction and manual speed)
        s.add(self.str_pitch)
        s.add(self._t(hint(), "str.pitch.hint"))
        return s

    def _build_summary_section(self) -> Section:
        s = self._section("summary", "sec.summary")
        g = QGridLayout()
        g.setVerticalSpacing(4)
        self.sum_rows = {}
        for i, key in enumerate(("sum.tempo", "sum.offset", "sum.drift", "sum.cuts")):
            name = self._t(hint(), key)
            val = QLabel()
            val.setObjectName("SumValue")
            val.setAlignment(Qt.AlignmentFlag.AlignRight)
            g.addWidget(name, i, 0)
            g.addWidget(val, i, 1)
            self.sum_rows[key] = val
        s.add(g)
        return s

    def _build_shortcuts(self) -> None:
        def sc(key, fn):
            QShortcut(QKeySequence(key), self, activated=fn)
        sc("Space", self.player.toggle)
        sc("Left", lambda: self.nudge_ms(-100))
        sc("Right", lambda: self.nudge_ms(100))
        sc("Ctrl+Left", lambda: self.nudge_ms(-1000))
        sc("Ctrl+Right", lambda: self.nudge_ms(1000))
        sc("Shift+Left", lambda: self.nudge_frames(-1))
        sc("Shift+Right", lambda: self.nudge_frames(1))
        sc("C", self.cut_here)
        for key in ("Delete", "Backspace"):
            sc(key, lambda: self.parts.delete())
        sc("L", self.lock_btn.toggle)

    # ------------------------------------------------------------------ language
    def retranslate(self) -> None:
        for obj, key, method in self._tr:
            getattr(obj, method)(tr(key))
        self.lang_combo.blockSignals(True)
        self.lang_combo.setCurrentIndex(self.lang_combo.findData(lang.code))
        self.lang_combo.blockSignals(False)
        for code, a in self._lang_actions.items():
            a.setChecked(code == lang.code)
        self._update_theme_controls()
        self._update_cards()
        self.waveform.canvas.setToolTip(tr("wf.tip"))
        self.player.refresh()
        self.starts.refresh()
        self.scene_box.refresh()
        self.dub_bar.refresh()
        self._timeline.offset_locked = self.lock_btn.isChecked()
        self._fill_recent_list()
        self._update_title()
        for d in self._batch_windows():
            d.retranslate()
        self._on_change(mark=False)

    def _on_language(self, code: str) -> None:
        relabel(self.player)
        relabel(self.waveform)
        self.retranslate()

    # ------------------------------------------------------------------ theme
    def _keep_old_look(self) -> None:
        if self.isVisible() and self._fading is None:
            self._fading = FadeAway(self)

    def _on_theme(self) -> None:
        self.setStyleSheet("")          # widgets styled under the old theme keep its colours otherwise
        self.setStyleSheet(use(self.theme.dark))
        self._set_icons()
        self._update_theme_controls()
        if self._fading is not None:
            self._fading.start()
            self._fading = None

    def _update_theme_controls(self) -> None:
        tip = tr("theme.to_light" if self.theme.dark else "theme.to_dark")
        self.theme_btn.setToolTip(tip)
        self.theme_btn.setAccessibleName(tip)
        for choice, a in self._theme_actions.items():
            a.setChecked(choice == self.theme.choice)

    # ------------------------------------------------------------------ state
    def sync_settings(self) -> SyncSettings:
        return SyncSettings(
            offset_ms=float(self.offset_spin.value()),
            video_fps=fps_value(self.video_fps.currentText()),
            audio_fps=fps_value(self.audio_fps.currentText()),
            enable_fps_conversion=self.fps_enable.isChecked(),
            enable_time_stretch=self.str_enable.isChecked(),
            stretch_factor=float(self.str_factor.value()),
            preserve_pitch=self.str_pitch.isChecked(),
            cuts=[dict(c) for c in self.cuts],
            locked_start=self._start_lock.src)

    def export_settings(self) -> ExportSettings:
        return replace(self._export)

    def collect_profile(self) -> SyncProfile:
        p = self.profile
        p.sync = self.sync_settings()
        p.export = self.export_settings()
        return p

    def apply_settings(self, sync: SyncSettings, export: ExportSettings) -> None:
        self._loading = True
        try:
            self._start_lock.set(sync.locked_start)
            self.starts.set_locked(sync.locked_start is not None)
            self.offset_spin.setValue(sync.offset_ms)
            self.video_fps.setCurrentText(fps_name(sync.video_fps))
            self.audio_fps.setCurrentText(fps_name(sync.audio_fps))
            self.fps_enable.setChecked(sync.enable_fps_conversion)
            self.str_enable.setChecked(sync.enable_time_stretch)
            self.str_factor.setValue(sync.stretch_factor)
            self.str_pitch.setChecked(sync.preserve_pitch)
            self._export = video_settings(export)
        finally:
            self._loading = False
        self._on_change(mark=False)

    # ------------------------------------------------------------------ live update
    def _on_change(self, mark: bool = True) -> None:
        if not getattr(self, "_ready", False):
            return
        s = self.sync_settings()
        plan = sync_engine.build_plan(s)
        if self._loading:
            self._start_lock.forget()       # the settings are being filled in one by one
        else:
            offset = self._start_lock.follow(s.offset_ms, plan.tempo, self.cuts)
            if offset != s.offset_ms:       # a new speed with the starts locked
                self.offset_spin.blockSignals(True)
                self.offset_spin.setValue(offset)
                self.offset_spin.blockSignals(False)
                s = self.sync_settings()
                plan = sync_engine.build_plan(s)
        if abs(plan.tempo - self._last_tempo) > 1e-9:
            self._schedule_preview()
        self._last_tempo = plan.tempo
        self.player.set_keep_pitch(s.preserve_pitch)
        if s.preserve_pitch != self._last_keep_pitch:
            self._last_keep_pitch = s.preserve_pitch
            self._schedule_preview()
        self._update_cut_rows(plan)
        self.player.set_tempo(self._player_tempo(plan.tempo))
        self.player.set_offset(self._preview_offset(s.offset_ms))
        self.waveform.set_tempo(plan.tempo)
        self.waveform.set_offset(s.offset_ms)
        self.dub_picture.follow()
        for w in (self.audio_fps, self.video_fps, self.lbl_audio_fps, self.lbl_video_fps):
            w.setEnabled(self.fps_enable.isChecked())
        self.str_factor.setEnabled(self.str_enable.isChecked())
        self.str_pitch.setEnabled(self.str_enable.isChecked() or self.fps_enable.isChecked())
        vfps = s.video_fps
        frames = sync_engine.ms_to_frames(s.offset_ms, vfps)
        self.frames_lbl.setText(tr("off.frames", f=f"{frames:+.2f}", fps=fps_name(vfps)))
        self._update_summary(plan)
        self._update_notes()
        self._update_suggestion()
        self._update_export_buttons()
        if mark and not self._loading:
            self.setWindowModified(True)
            self._autosave.start()
            if not self._restoring:
                self._hist_timer.start()

    def _update_summary(self, plan) -> None:
        r = self.sum_rows
        if abs(plan.tempo - 1.0) < 1e-6:
            r["sum.tempo"].setText(tr("sum.unchanged"))
        else:
            r["sum.tempo"].setText(f"{plan.tempo:.5f}×  ({(plan.tempo - 1) * 100:+.2f}%)")
        r["sum.offset"].setText(f"{plan.offset_ms:+.1f} ms")
        dub = self.dub_info.duration if self.dub_info else 0
        if dub and abs(plan.tempo - 1.0) > 1e-6:
            drift = dub / plan.tempo - dub
            r["sum.drift"].setText(f"{drift:+.2f} s")
        else:
            r["sum.drift"].setText(tr("sum.none"))
        active = [c for c in self.cuts if abs(c["gap_ms"]) >= 0.5]
        r["sum.cuts"].setText(tr("sum.cuts_val", n=sum(c["src"] > 0 for c in self.cuts),
                                     t=sum(c["gap_ms"] for c in active) / 1000)
                              if self.cuts else tr("sum.none"))

    def _update_notes(self) -> None:
        """What each closed section says next to its title."""
        files = sum(bool(p) for p in (self.profile.video_path, self.profile.audio_path))
        self.files_section.set_note(tr("files.count", n=files))
        self.offset_section.set_note(self.sum_rows["sum.offset"].text())
        self.speed_section.set_note(self.sum_rows["sum.tempo"].text())
        self.cuts_section.set_note(self.sum_rows["sum.cuts"].text())

    # ------------------------------------------------------------------ fps suggestion
    def _real_video_fps(self) -> float:
        """What the user says while the correction is on, else what the file says."""
        if self.fps_enable.isChecked() or not self.video_info:
            return fps_value(self.video_fps.currentText())
        return self.video_info.fps or 25.0

    def _guess_dub_fps(self) -> str | None:
        """The dub's fps by comparing its length with the video's; None if they don't tell."""
        if not (self.video_info and self.dub_info):
            return None
        guess = sync_engine.guess_dub_fps(self._real_video_fps(), self.video_info.duration, self.dub_info.duration, FPS_VALUES)
        return fps_name(guess) if guess else None

    def _fill_dub_fps(self) -> None:
        """A new video or dub: start from the estimated fps, unless the correction is on (the user's choice)."""
        if self.video_info and not self.fps_enable.isChecked():
            self.audio_fps.setCurrentText(self._guess_dub_fps() or fps_name(self.video_info.fps))

    def _update_suggestion(self) -> None:
        guess, video = self._guess_dub_fps(), fps_name(self._real_video_fps())
        chosen = self.audio_fps.currentText()
        self._suggestion = None
        if guess and guess != video and not (self.fps_enable.isChecked() and chosen == guess):
            self._suggestion = (guess, video)
        self.suggest_box.setVisible(self._suggestion is not None)
        if self._suggestion:
            r = self.dub_info.duration / self.video_info.duration
            self.suggest_lbl.setText("💡 " + tr("fps.suggest", pct=(r - 1) * 100, a=guess, v=video))
        self.fps_note.setVisible(bool(self.video_info and self.dub_info) and guess in (None, chosen))
        self.fps_note.setText(tr("fps.guessed" if guess else "fps.unknown"))

    def _apply_suggestion(self) -> None:
        if self._suggestion:
            audio, video = self._suggestion         # a change below replaces the suggestion
            self.audio_fps.setCurrentText(audio)
            self.video_fps.setCurrentText(video)
            self.fps_enable.setChecked(True)

    # ------------------------------------------------------------------ timeline
    def seek_to(self, sec: float) -> None:
        self.player.seek_ms(int(max(0.0, sec) * 1000))
        self.waveform.set_playhead(max(0.0, sec))

    # the dub's picture
    def _dub_place(self, video_s: float) -> DubPlace | None:
        plan = self._plan()
        return dub_place(video_s, plan.offset_ms, plan.tempo, self.cuts,
                         (self.dub_detail or {}).get("delay") or 0.0, self._hold)

    def _update_dub_picture(self) -> None:
        """Offer the option when the dub is a video, and show its picture when it is on. An HDR video needs the same
        view for its colours."""
        there = bool(self.profile.video_path and self.dub_info and self.dub_info.has_video)
        self.dub_bar.setVisible(there)
        on = there and self.dub_bar.switch.isChecked()
        hdr = bool(self.profile.video_path and self.video_info and self.video_info.hdr)
        self.player.draw_in_view(on or hdr)
        self.dub_picture.show(self.profile.audio_path if on else "", on and self.dub_info.hdr)

    def _on_dub_picture(self, on: bool) -> None:
        self.settings.setValue("dub_picture", "true" if on else "false")
        self._update_dub_picture()

    def _on_dub_opacity(self, percent: int) -> None:
        self.settings.setValue("dub_picture_opacity", percent)
        self.player.view.set_opacity(percent / 100)

    def _show_difference(self, hold: Hold) -> None:
        """Show what the video and the dub have at a difference, next to each other."""
        self.dub_bar.switch.setChecked(True)
        self._hold = None
        at = look_at(hold)
        self.player.show_still(int(at * 1000))
        self.waveform.set_playhead(at)
        self._hold = hold                    # after the jump: the old position would drop it
        self.dub_picture.follow()

    def _on_position(self, sec: float) -> None:
        if self._hold and not self._hold.covers(sec):
            self._hold = None               # left the difference that was clicked
        self.waveform.set_playhead(sec)
        self._timeline.follow(sec)

    # ------------------------------------------------------------------ undo / redo
    def _snapshot(self) -> dict:
        return {"sync": self.sync_settings().to_dict()}       # includes the cuts

    def _hist_reset(self) -> None:
        self._hist_timer.stop()
        self._hist = [self._snapshot()]
        self._hist_i = 0
        self._hist_update_actions()

    def _hist_push(self) -> None:
        if self._restoring or self._hist_i < 0:
            return
        snap = self._snapshot()
        if snap == self._hist[self._hist_i]:
            return
        del self._hist[self._hist_i + 1:]
        self._hist.append(snap)
        if len(self._hist) > 300:
            del self._hist[0]
        self._hist_i = len(self._hist) - 1
        self._hist_update_actions()

    def _hist_flush(self) -> None:
        if self._hist_timer.isActive():
            self._hist_timer.stop()
            self._hist_push()

    def _hist_update_actions(self) -> None:
        self.a_undo.setEnabled(self._hist_i > 0)
        self.a_redo.setEnabled(0 <= self._hist_i < len(self._hist) - 1)

    def undo(self) -> None:
        self._hist_flush()
        if self._hist_i > 0:
            self._hist_i -= 1
            self._restore(self._hist[self._hist_i])
            self.statusBar().showMessage(tr("status.undo"), 2000)
        self._hist_update_actions()

    def redo(self) -> None:
        self._hist_flush()
        if self._hist_i < len(self._hist) - 1:
            self._hist_i += 1
            self._restore(self._hist[self._hist_i])
            self.statusBar().showMessage(tr("status.redo"), 2000)
        self._hist_update_actions()

    def _restore(self, snap: dict) -> None:
        self._restoring = True
        try:
            sync = SyncSettings.from_dict(snap["sync"])
            self.apply_settings(sync, self._export)
            cuts_changed = sync.cuts != self.cuts
            self.cuts = copy.deepcopy(sync.cuts)
            if cuts_changed:
                self._rebuild_cut_rows()
                self._schedule_preview()
            self._on_change()
        finally:
            self._restoring = False

    # ------------------------------------------------------------------ cuts
    def _build_cuts_section(self) -> Section:
        s = self._section("cuts", "sec.cuts", expanded=False)
        self.cuts_section = s
        s.add(self._t(hint(), "cut.hint"))
        self.cut_btn = self._t(Button(), "cut.here")
        self._t(self.cut_btn, "cut.here.tip", "setToolTip")
        self.cut_btn.clicked.connect(self.cut_here)
        self.detect_btn = self._t(Button(), "cut.detect")
        self._t(self.detect_btn, "cut.detect.tip", "setToolTip")
        self.detect_btn.clicked.connect(self.detect_black)
        self.sound_btn = self._t(Button(), "sound.compare")
        self._t(self.sound_btn, "sound.compare.tip", "setToolTip")
        self.sound_btn.clicked.connect(self.compare_sound)
        self.scenes_btn = self._t(Button(), "scene.compare")
        self._t(self.scenes_btn, "scene.compare.tip", "setToolTip")
        self.scenes_btn.clicked.connect(self.compare_scenes)
        grid = QGridLayout()
        for i, b in enumerate((self.cut_btn, self.detect_btn, self.sound_btn, self.scenes_btn)):
            grid.addWidget(b, i // 2, i % 2)
            grid.setColumnStretch(i % 2, 1)
        s.add(grid)
        self.auto_btn = self._t(Button(), "auto.compare")
        self._t(self.auto_btn, "auto.compare.tip", "setToolTip")
        self.auto_btn.clicked.connect(self.compare_auto)
        s.add(self.auto_btn)
        self.scene_box = SceneBox()
        self.scene_box.showRequested.connect(self._show_difference)
        self.scene_box.applyRequested.connect(self._apply_scenes)
        for b in (self.sound_btn, self.scenes_btn, self.auto_btn):
            self.scene_box.runningChanged.connect(lambda on, b=b: b.setEnabled(not on))
        s.add(self.scene_box)
        # black-screen results
        self.black_box = QFrame()
        self.black_box.setObjectName("Suggest")
        bv = QVBoxLayout(self.black_box)
        self.black_lbl = QLabel()
        self.black_lbl.setWordWrap(True)
        self.black_progress = QProgressBar()
        self.black_progress.setRange(0, 100)
        self.black_list = QListWidget()
        self.black_list.setMaximumHeight(150)
        self.black_list.itemDoubleClicked.connect(lambda it: self.seek_to(it.data(Qt.ItemDataRole.UserRole)[0]))
        br = QHBoxLayout()
        self.black_cancel = self._t(Button(), "cut.cancel")
        self.black_cancel.clicked.connect(self._cancel_black)
        self.black_add = self._t(Button(), "cut.add_selected")
        self.black_add.clicked.connect(self._add_black_cuts)
        br.addStretch(1)
        br.addWidget(self.black_cancel)
        br.addWidget(self.black_add)
        bv.addWidget(self.black_lbl)
        bv.addWidget(self.black_progress)
        bv.addWidget(self.black_list)
        bv.addLayout(br)
        self.black_box.setVisible(False)
        s.add(self.black_box)
        # list of cuts
        self.cut_list_widget = QWidget()
        self.cut_list_layout = QVBoxLayout(self.cut_list_widget)
        self.cut_list_layout.setContentsMargins(0, 0, 0, 0)
        self.cut_list_layout.setSpacing(4)
        s.add(self.cut_list_widget)
        self.cut_empty = self._t(hint(), "cut.none")
        s.add(self.cut_empty)
        self.part_box = PartBox(lambda: self.parts, self._dub)
        s.add(self.part_box)
        bottom = QHBoxLayout()
        self.cut_clear = self._t(Button(), "cut.clear")
        self.cut_clear.clicked.connect(self._clear_cuts)
        bottom.addStretch(1)
        bottom.addWidget(self.cut_clear)
        s.add(bottom)
        self.cut_drag_hint = hint()
        s.add(self.cut_drag_hint)
        self._rebuild_cut_rows()
        return s

    def _plan(self):
        return sync_engine.build_plan(self.sync_settings())

    def _playhead(self) -> float:
        return float(getattr(self.waveform.canvas, "_playhead", 0.0) or 0.0)

    def cut_here(self) -> None:
        if not self.profile.audio_path:
            self.statusBar().showMessage(tr("cut.need_dub"), 4000)
            return
        plan = self._plan()
        src = src_at_video(self.cuts, self._playhead(), plan.offset_ms, plan.tempo)
        self._add_cut(src, 0.0)

    def _add_cut(self, src: float, gap_ms: float, quiet: bool = False) -> bool:
        dur = self.dub_info.duration if self.dub_info else 0
        if src <= 0.05 or (dur and src >= dur - 0.05):
            return False
        if any(abs(c["src"] - src) < 0.2 for c in self.cuts if c["src"]):
            if not quiet:
                self.statusBar().showMessage(tr("cut.exists"), 4000)
            return False
        cut = {"src": round(src, 4), "gap_ms": round(gap_ms)}
        self._set_cuts(sorted([*self.cuts, cut], key=lambda c: c["src"]))
        self.parts.choose(next(p.index for p in self._dub().parts() if p.src == cut["src"]))
        return True

    def _dub(self) -> Dub:
        plan = self._plan()
        info = self.dub_info
        return Dub(self.cuts, plan.offset_ms, plan.tempo,
                   self._dub_hd.dur if self._dub_hd else info.duration if info else None)

    def _set_cuts(self, cuts: list[dict], offset_ms: float | None = None) -> None:
        self.cuts = cuts
        if offset_ms is not None and offset_ms != self.offset_spin.value():
            self.offset_spin.blockSignals(True)         # one change, with the cuts
            self.offset_spin.setValue(offset_ms)
            self.offset_spin.blockSignals(False)
        if len(self._dub().parts()) - 1 != len(self._cut_rows):
            self._rebuild_cut_rows()
        self._schedule_preview()
        self._on_change()

    def _clear_cuts(self) -> None:
        if self.cuts:
            self._set_cuts([])

    def _set_gap(self, i: int, ms: float) -> None:
        dub = self._dub()
        self._set_cuts(set_gap(self.cuts, i, ms, dub.tempo, dub.duration))

    def _choose_part(self, i: int) -> None:
        dub = self._dub()
        self.parts.choose(i)
        self.seek_to(dub.at(dub.parts()[i].start))

    def _join_part(self, i: int) -> None:
        self.parts.choose(i)
        self.parts.join()

    def _rebuild_cut_rows(self) -> None:
        if not hasattr(self, "cut_list_layout"):
            return
        while self.cut_list_layout.count():
            it = self.cut_list_layout.takeAt(0)
            if it.widget():
                it.widget().deleteLater()
        self._cut_rows = []
        self.waveform.canvas.light_part(-1)
        for part in self._dub().parts()[1:] if self.cuts else ():
            i = part.index
            roww = CutRow()
            roww.hovered.connect(lambda on, i=i: self.waveform.canvas.light_part(i if on else -1))
            grid = QGridLayout(roww)            # two lines: one would be wider than the panel
            grid.setContentsMargins(6, 4, 6, 4)
            grid.setSpacing(4)
            pos = Button()
            pos.setToolTip(tr("cut.goto"))
            pos.setFlat(True)
            pos.clicked.connect(lambda _=False, i=i: self._choose_part(i))
            spin = ShiftSpin()
            spin.setRange(-600000, 600000)
            spin.setDecimals(1)
            spin.setSingleStep(10)
            spin.setSuffix(" ms")
            spin.setPrefix(tr("cut.gap") + " ")
            spin.setKeyboardTracking(False)
            spin.valueChanged.connect(lambda v, i=i: self._set_gap(i, v))
            minus = Button("−100")
            plus = Button("+100")
            for b, d in ((minus, -100), (plus, 100)):
                b.setObjectName("Nudge")
                b.setMaximumWidth(48)
                b.clicked.connect(lambda _=False, sp=spin, d=d: sp.setValue(sp.value() + d))
            dele = Button("✕")
            dele.setToolTip(tr("part.join"))
            dele.setMaximumWidth(30)
            dele.clicked.connect(lambda _=False, i=i: self._join_part(i))
            grid.addWidget(pos, 0, 0, 1, 2, Qt.AlignmentFlag.AlignLeft)
            grid.addWidget(dele, 0, 2, Qt.AlignmentFlag.AlignRight)
            for column, widget in enumerate((spin, minus, plus)):
                grid.addWidget(widget, 1, column)
            grid.setColumnStretch(0, 1)
            self.cut_list_layout.addWidget(roww)
            self._cut_rows.append((pos, spin))
        self.cut_empty.setVisible(not self.cuts)
        self.cut_clear.setVisible(bool(self.cuts))
        if getattr(self, "_ready", False):
            self._update_cut_rows(self._plan())

    def _update_cut_rows(self, plan) -> None:
        if not hasattr(self, "cut_drag_hint"):
            return
        self.cut_drag_hint.setText(tr("cut.drag_hint", mod="⌥ Option" if IS_MAC else "Alt"))
        self.cut_drag_hint.setVisible(bool(self.cuts))
        self.cut_empty.setText(tr("cut.none"))
        dub = self._dub()
        clipped = clipped_cuts(self.cuts, plan.tempo, dub.duration)
        for part, (pos, spin) in zip(dub.parts()[1:], self._cut_rows):
            pos.setText(("✂ " if part.heard else "✕ ") + fmt_pos(max(0.0, dub.at(part.start))))
            note = tr("cut.clipped") if part.index in clipped else part_note(part, dub)
            if not spin.hasFocus() or abs(spin.value() - part.gap / plan.tempo * 1000) > 0.5:
                spin.blockSignals(True)
                spin.setValue(part.gap / plan.tempo * 1000)
                spin.blockSignals(False)
            spin.setPrefix(("⚠ " if note and not part.muted else "") + tr("cut.gap") + " ")
            spin.setToolTip(note)
        self.parts.show()

    # preview with cuts
    def _schedule_preview(self) -> None:
        self._preview_timer.start()

    def _stop_preview(self) -> None:
        if self._preview_worker:
            self._preview_worker.stop()

    def _render_preview(self) -> None:
        self._stop_preview()
        if not (self.tools and self.profile.audio_path):
            return
        plan = self._plan()
        pv = preview_plan(self.cuts, plan.tempo, plan.preserve_pitch, self.player.plays_speed_right())
        if not pv.render:
            # no cuts: the player plays the dub itself (speed via its playback rate)
            self._preview_token += 1
            if self._preview_audio:
                self._preview_audio = None
                self._preview_tempo = 1.0
                self.player.set_tempo(plan.tempo)
                self.player.set_offset(self._preview_offset(self.offset_spin.value()))
                self.player.swap_audio(self.profile.audio_path, self.profile.audio_track)
                cleanup_previews()
            return
        self._preview_token += 1
        out = preview_path(self._preview_token)
        w = CutPreviewWorker(self.tools.ffmpeg, self.profile.audio_path, self.cuts, plan.tempo, out,
                             self._preview_token, bake_speed=pv.bake_speed, track=self.profile.audio_track)
        w.done.connect(self._on_preview_ready)
        w.failed.connect(lambda err: self.statusBar().showMessage(err[:200], 8000))
        # keep every running thread referenced until it finishes: dropping a running QThread aborts the app
        self._preview_worker = w
        self.statusBar().showMessage(tr("status.preview_prep"), 4000)
        self._start_worker(w)

    def _on_preview_ready(self, path: str, token: int, tempo: float) -> None:
        if token != self._preview_token:
            return
        self._preview_audio = path
        self._preview_tempo = tempo
        self.player.set_offset(self._preview_offset(self.offset_spin.value()))
        same_video = bool(self.profile.video_path) and \
            self.player._video.source().toLocalFile() == self.profile.video_path
        if same_video:
            # swap only the dub audio: the picture keeps playing, no stop / restart
            self.player.set_tempo(self._player_tempo(self._plan().tempo))
            self.player.swap_audio(path)
        else:
            self._reload_preview_keep()
        cleanup_previews(keep=path)
        self.statusBar().showMessage(tr("status.preview_ready"), 3000)

    def _player_tempo(self, plan_tempo: float) -> float:
        """Speed for the player: the preview WAV already contains the speed it was rendered with."""
        if self._preview_audio:
            return plan_tempo / (self._preview_tempo or 1.0)
        return plan_tempo

    def _reload_preview_keep(self) -> None:
        pos = self._playhead()
        try:
            from PySide6.QtMultimedia import QMediaPlayer
            was_playing = self.player._video.playbackState() == QMediaPlayer.PlaybackState.PlayingState
        except Exception:
            was_playing = False
        self._reload_preview()

        def resume():
            if pos > 0:
                self.seek_to(pos)
            if was_playing:
                self.player.play()
        QTimer.singleShot(150, resume)

    # black screens
    def detect_black(self) -> None:
        if not (self.tools and self.profile.video_path and self.video_info):
            self._error(tr("cut.need_video"))
            return
        if self._black_worker and self._black_worker.isRunning():
            return
        self.black_box.setVisible(True)
        self.black_list.clear()
        self.black_list.setVisible(False)
        self.black_add.setVisible(False)
        self.black_cancel.setVisible(True)
        self.black_cancel.setText(tr("cut.cancel"))
        self.black_progress.setVisible(True)
        self.black_progress.setValue(0)
        self.black_lbl.setText(tr("cut.detecting", p=0))
        self.detect_btn.setEnabled(False)
        self._blacks = []
        self._search_black(self.profile.video_path, self.video_info.duration)

    def _search_black(self, path: str, seconds: float) -> None:
        """In the video, and then in the dub if it has a picture."""
        files, before = 1 + self._dub_has_picture(), len(self._blacks)
        w = BlackDetectWorker(self.tools.ffmpeg, path, seconds, start=self._lost_start(path, "v:0"))
        w.progress.connect(lambda f: (self.black_progress.setValue(int((before + f) / files * 100)),
                                      self.black_lbl.setText(tr("cut.detecting", p=int((before + f) / files * 100)))))
        w.done.connect(self._on_black_found)
        w.failed.connect(lambda err: (self._cancel_black(), self._error(err[:400])))
        self._black_worker = w
        self._start_worker(w)

    def _dub_has_picture(self) -> bool:
        return bool(self.profile.audio_path and self.dub_info and self.dub_info.has_video)

    def _on_black_found(self, found: list) -> None:
        if self.sender() is not self._black_worker or self.black_box.isHidden():
            return                              # cancelled meanwhile
        self._blacks.append(found)
        if len(self._blacks) == 1 and found and self._dub_has_picture():
            self._search_black(self.profile.audio_path, self.dub_info.duration)
        else:
            self._on_black_done(self._blacks[0])

    def _black_cuts(self, blacks: list) -> list:
        plan, delay = self._plan(), (self.dub_detail or {}).get("delay") or 0.0
        in_dub = [(a - delay, b - delay) for a, b in (self._blacks[1] if len(self._blacks) > 1 else [])]
        heard = (self._dub_hd.l1, self._dub_hd.rate / L1) if self._dub_hd else None
        return black_cuts(blacks, in_dub, self.cuts, plan.offset_ms, plan.tempo, heard)

    def _cancel_black(self) -> None:
        if self._black_worker and self._black_worker.isRunning():
            self._black_worker.stop()
        self.black_box.setVisible(False)
        self._black_finished()

    def _black_finished(self) -> None:
        self.detect_btn.setEnabled(True)
        self.black_progress.setVisible(False)
        self.black_cancel.setVisible(False)

    def _on_black_done(self, found: list) -> None:
        self._black_finished()
        dur = self.video_info.duration if self.video_info else 0
        inner = [(a, b) for a, b in found if a > 0.5 and (not dur or b < dur - 0.5)]
        self.black_list.clear()
        cuts = self._black_cuts(inner)
        for (a, b), cut, good in cuts:
            key = "cut.black_item" if cut["gap_ms"] else "cut.black_same" if good else "cut.black_sound"
            it = QListWidgetItem(tr(key, a=fmt_pos(a), b=fmt_pos(b), d=cut["gap_ms"] / 1000))
            it.setFlags(it.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            it.setCheckState(Qt.CheckState.Checked if good else Qt.CheckState.Unchecked)
            it.setData(Qt.ItemDataRole.UserRole, (a, b))
            self.black_list.addItem(it)
        has = bool(cuts)
        self.black_lbl.setText(tr("cut.found", n=len(cuts)) if has else
                               tr("cut.found_cut" if inner else "cut.found_none"))
        self.black_list.setVisible(has)
        rows = sum(self.black_list.sizeHintForRow(i) for i in range(self.black_list.count()))
        self.black_list.setFixedHeight(min(150, rows + 2 * self.black_list.frameWidth()))      # no empty lines
        self.black_add.setVisible(has)
        self.black_cancel.setVisible(True)
        self.black_cancel.setText(tr("ask.save.cancel") if has else "OK")

    def _add_black_cuts(self) -> None:
        if not self.profile.audio_path:
            self._error(tr("cut.need_dub"))
            return
        items = [self.black_list.item(i) for i in range(self.black_list.count())]
        blacks = [it.data(Qt.ItemDataRole.UserRole) for it in items if it.checkState() == Qt.CheckState.Checked]
        added = 0
        for _, cut, _ in self._black_cuts(blacks):
            if self._add_cut(cut["src"], cut["gap_ms"], quiet=True):
                added += 1
        self.black_box.setVisible(False)
        if added:
            self.cuts_section.set_expanded(True)

    # scenes
    def compare_scenes(self) -> None:
        if not (self.tools and self.video_info and self.dub_info):
            self._error(tr("err.need_both"))
            return
        if not (self.video_info.has_video and self.dub_info.has_video):
            self._error(tr("scene.need_pictures"))
            return
        self._compare(SceneMatchWorker(*self._scenes_job()))

    def compare_sound(self) -> None:
        if not (self.tools and self.video_info and self.dub_info):
            self._error(tr("err.need_both"))
            return
        if not self.video_info.has_audio:
            self._error(tr("sound.need_sound"))
            return
        self._compare(SoundMatchWorker(*self._sound_job()))

    def compare_auto(self) -> None:
        if not (self.tools and self.video_info and self.dub_info):
            self._error(tr("err.need_both"))
            return
        sound = self.video_info.has_audio
        scenes = self.video_info.has_video and self.dub_info.has_video
        if not (sound or scenes):
            self._error(tr("sound.need_sound"))
            return
        self._compare(AutoMatchWorker(self._sound_job() if sound else None, self._scenes_job() if scenes else None,
                                      self.video_info.duration, self.dub_info.duration))

    def _scenes_job(self) -> tuple:
        return (self.tools.ffmpeg, self.profile.video_path, self.profile.audio_path, self.video_info.duration,
                self.dub_info.duration, (self.dub_detail or {}).get("delay") or 0.0,
                self.settings.value("scene_reader", "auto"),
                (self._lost_start(self.profile.video_path, "v:0"), self._lost_start(self.profile.audio_path, "v:0")))

    def _sound_job(self) -> tuple:
        track = self.profile.video_audio_track
        return (self.tools.ffmpeg, self.profile.video_path, self.profile.audio_path, self.video_info.duration,
                self.dub_info.duration, track, self.profile.audio_track,
                self._lost_start(self.profile.video_path, f"a:{track}"))

    def _compare(self, worker: SceneMatchWorker) -> None:
        self.scene_box.watch(worker)
        self._start_worker(worker)

    def _set_scene_reader(self, choice: str) -> None:
        changed = choice != self.settings.value("scene_reader", "auto")
        self.settings.setValue("scene_reader", choice)
        if changed and self.scene_box.reads_pictures():
            again = self.compare_auto if self.scene_box.running_auto() else self.compare_scenes
            again()                             # with the new choice

    def _apply_scenes(self, match, chosen: list, again: bool) -> None:
        self._hold = None
        self._hist_flush()
        sync = chosen_settings(self.sync_settings(), match, chosen, self.video_info.fps, again)
        self._restore({"sync": sync.to_dict()})
        self._hist_push()               # one undo step

    def _on_lock(self, locked: bool) -> None:
        self.settings.setValue("offset_locked", "true" if locked else "false")
        self._timeline.offset_locked = locked

    # ------------------------------------------------------------------ starts
    def _match_starts(self) -> None:
        video, dub = self.starts.found["video"], self.starts.found["dub"]
        self.offset_spin.setValue(matching_offset_ms(video, dub, self.cuts, self._plan().tempo))
        self.starts.lock.setChecked(True)

    def _lock_start(self, on: bool) -> None:
        self._start_lock.set(self.starts.found.get("dub") if on else None)
        self.starts.refresh()
        self._on_change()

    def _new_file_starts(self, lane: str) -> None:
        """Another video or dub: its start isn't known yet, and the lock was about the previous one."""
        self.scene_box.clear()
        self._hold = None
        self.starts.clear(lane)
        if not self._loading:
            self._start_lock.set(None)
            self.starts.set_locked(False)

    # ------------------------------------------------------------------ nudges
    def nudge_ms(self, ms: float) -> None:
        self.offset_spin.setValue(self.offset_spin.value() + ms)

    def nudge_frames(self, n: int) -> None:
        self.nudge_ms(sync_engine.frames_to_ms(n, fps_value(self.video_fps.currentText())))

    def _all_sections(self, open_: bool) -> None:
        for s in self.sections:
            s.set_expanded(open_)

    # ------------------------------------------------------------------ media
    def _last_dir(self, key: str) -> str:
        default = Path.home() / ("Movies" if IS_MAC else "Videos")
        return str(self.settings.value(f"dir/{key}", str(default if default.exists() else Path.home())))

    def _remember_dir(self, key: str, path: str) -> None:
        self.settings.setValue(f"dir/{key}", str(Path(path).parent))

    def choose_video(self) -> None:
        flt = f"{tr('dlg.filter_video')} ({VIDEO_EXT});;{tr('dlg.filter_all')} (*)"
        path, _ = QFileDialog.getOpenFileName(self, tr("dlg.open_video"), self._last_dir("video"), flt)
        if path:
            self.set_video(path)

    def choose_dub(self) -> None:
        flt = f"{tr('dlg.filter_dub')} ({DUB_EXT});;{tr('dlg.filter_all')} (*)"
        start = self._last_dir("dub") if self.settings.contains("dir/dub") else self._last_dir("video")
        path, _ = QFileDialog.getOpenFileName(self, tr("dlg.open_dub"), start, flt)
        if path:
            self.set_dub(path)

    def _probe(self, path: str):
        if not self.tools:
            self._error(tr("err.ffmpeg"))
            return None
        ext.forget(path)            # the file may have changed since it was last read
        try:
            return probe(self.tools, path)
        except Exception as exc:  # FFmpegError or anything unexpected
            self._error(tr("err.probe", file=path, err=exc))
            return None

    def set_video(self, path: str, mark: bool = True, track: int | None = None) -> None:
        """``track``: which of its audio tracks the dub is compared with; None: the one ffmpeg takes by itself."""
        info = self._probe(path)
        if not info:
            return
        self._remember_dir("video", path)
        self._cancel_black()            # it was about the previous video
        self.video_info = info
        self._new_file_starts("video")
        self.profile.video_path = path
        self.video_tracks = ext.probe_video(path, self._ffprobe)["audio"]
        if track is None or track >= len(self.video_tracks):
            track = ext.main_track(self.video_tracks)
        self.profile.video_audio_track = track
        self.player.set_video_track(track)
        self.video_fps.setCurrentText(fps_name(info.fps))
        self._fill_dub_fps()
        if info.has_audio:
            self._load_waveform(path, video=True)
        else:
            self._stop_waveform("video")
            self.waveform.clear_video_waveform()
        self._reload_preview()
        self._update_cards()
        self._update_pages()
        self._on_change(mark=mark)
        if mark and not self._loading:
            self._hist_reset()

    def _choose_video_track(self, track: int) -> None:
        if track == self.profile.video_audio_track:
            return
        self.profile.video_audio_track = track
        self.player.set_video_track(track)
        self.starts.clear("video")
        self._load_waveform(self.profile.video_path, video=True)
        self._on_change()

    def _choose_dub_track(self, track: int) -> None:
        if track != self.profile.audio_track:
            self.set_dub(self.profile.audio_path, track=track)

    def set_dub(self, path: str, mark: bool = True, track: int | None = None) -> None:
        """``track``: which of the file's audio tracks; None: the one in the dub's language."""
        info = self._probe(path)
        if not info:
            return
        if not info.has_audio:
            self._error(tr("err.no_sound", file=path))
            return
        self._remember_dir("dub", path)
        self._cancel_black()            # it was about the previous dub
        if self.profile.audio_path and self.profile.audio_path != path and not self._loading:
            self.cuts = []           # cuts belong to the previous dub
            self._rebuild_cut_rows()
        self._preview_audio = None
        self.dub_info = info
        self._new_file_starts("dub")
        self._fill_dub_fps()
        self.dub_tracks = ext.probe_video(path, self._ffprobe)["audio"]
        if track is None or track >= len(self.dub_tracks):
            track = ext.dub_track(self.dub_tracks, self._export.dub_language)
        self.dub_detail = ext.probe_audio(path, self._ffprobe, track)
        self.profile.audio_path = path
        self.profile.audio_track = track
        self._preview_tempo = 1.0
        self._schedule_preview()
        self._load_waveform(path, video=False)
        self._reload_preview()
        self._update_cards()
        self._update_pages()
        self._on_change(mark=mark)
        if mark and not self._loading:
            self._hist_reset()

    def _stop_waveform(self, lane: str) -> None:
        """Another file (or none) is wanted: its reading would only slow the new one down."""
        if w := self._wave_loads.pop(lane, None):
            w.stop()

    def _load_waveform(self, path: str, video: bool) -> None:
        if not self.tools:
            return
        w = HDWorker(self.tools.ffmpeg, path, self.wf_rate, on_video_time=video,
                     track=self.profile.video_audio_track if video else self.profile.audio_track,
                     start=self._lost_start(path, f"a:{self.profile.video_audio_track}") if video else 0.0)
        lane = "video" if video else "dub"

        def on_done(hd):
            if self._wave_loads.get(lane) is not w:
                return                          # another file (or a new project) was chosen meanwhile
            self.starts.set_found(lane, hd.first_sound())
            if video:
                self.waveform.set_detail("video", hd)
                self.waveform.set_video_waveform(hd.api_peaks(20000), hd.dur)
            else:
                self._dub_hd = hd
                self.waveform.set_detail("dub", hd)
                self.waveform.set_dub_waveform(hd.api_peaks(20000), hd.dur)
                self._on_change(mark=False)

        def on_failed(err):
            if self._wave_loads.get(lane) is not w:
                return
            if video:
                self.waveform.clear_video_waveform()
            else:
                self.waveform.clear_dub_waveform()
            self.statusBar().showMessage(str(err)[:200], 8000)

        w.done.connect(on_done)
        w.failed.connect(on_failed)
        self._stop_waveform(lane)
        self._wave_loads[lane] = w
        if not video:
            self._dub_hd = None
        self.waveform.start_loading(lane)
        self.statusBar().showMessage(tr("files.loading"), 3000)
        self._start_worker(w)

    def _reload_preview(self) -> None:
        try:
            audio, track = self.profile.audio_path or "", self.profile.audio_track
            if self._preview_audio and os.path.exists(self._preview_audio):
                audio, track = self._preview_audio, 0
            else:
                self._preview_audio = None
            self.player.load(self.profile.video_path or "", audio, track)
        except Exception as exc:
            log.warning("Preview load failed: %s", exc)
        plan = sync_engine.build_plan(self.sync_settings())
        self.player.set_tempo(self._player_tempo(plan.tempo))
        self.player.set_offset(self._preview_offset(self.offset_spin.value()))

    def _update_cards(self) -> None:
        vc, dc = self.video_card, self.dub_card
        vc.title.setText(tr("files.video"))
        dc.title.setText(tr("files.dub"))
        v = self.video_info
        if self.profile.video_path and v:
            vc.set_name(Path(self.profile.video_path).name)
            parts = [fmt_dur(v.duration)]
            if v.width:
                parts.append(f"{v.width}×{v.height}")
            parts.append(f"{fps_name(v.fps)} fps")
            if not v.has_audio:
                parts.append(tr("files.no_audio"))
            vc.detail.setText(" · ".join(parts))
            vc.set_tracks([self._track_name(i, t) for i, t in enumerate(self.video_tracks)],
                          self.profile.video_audio_track)
            vc.button.setText(tr("files.change"))
        else:
            vc.name.setText(tr("files.none"))
            vc.detail.setText("")
            vc.set_tracks([], 0)
            vc.button.setText(tr("files.choose"))
        d = self.dub_info
        if self.profile.audio_path and d:
            dc.set_name(Path(self.profile.audio_path).name)
            parts = [fmt_dur(d.duration)]
            det = self.dub_detail
            if det:
                parts.append(ext.describe_audio(det))
                if det.get("channels") and det["channels"] <= 2:
                    parts.append(tr("files.channels", n=det["channels"]))
            dc.detail.setText(" · ".join(parts))
            dc.set_tracks([self._track_name(i, t) for i, t in enumerate(self.dub_tracks)], self.profile.audio_track)
            dc.button.setText(tr("files.change"))
        else:
            dc.name.setText(tr("files.none"))
            dc.detail.setText("")
            dc.set_tracks([], 0)
            dc.button.setText(tr("files.choose"))

    @staticmethod
    def _track_name(index: int, track: dict) -> str:
        """'2 · Greek · AC3 · 5.1 · Studio dub' in the list of a file with several audio tracks."""
        code = ext.language_code(track)
        parts = [str(index + 1), tr("dublang." + code) if code in DUB_LANGS else code, ext.describe_audio(track)]
        return " · ".join(p for p in (*parts, track["title"]) if p)

    def _update_pages(self) -> None:
        self._update_dub_picture()
        has = bool(self.profile.video_path or self.profile.audio_path)
        self.pages.setCurrentIndex(1 if has else 0)
        self._update_export_buttons()

    # ------------------------------------------------------------------ drag & drop
    def dragEnterEvent(self, e) -> None:
        if e.mimeData().hasUrls():
            e.acceptProposedAction()

    def dropEvent(self, e) -> None:
        paths = [u.toLocalFile() for u in e.mimeData().urls() if u.isLocalFile()]
        paths = [p for p in paths if os.path.isfile(p)]
        if not paths:
            return
        projects = [p for p in paths if p.endswith(ps.FILE_SUFFIX)]
        if projects:
            self.open_project(projects[0])
            return
        infos = [(p, self._probe(p)) for p in paths[:2]]
        infos = [(p, i) for p, i in infos if i]
        if len(infos) == 2:
            # the video is the one with pictures; if both have them, the one without sound; else the first
            (video, _), (dub, _) = sorted(infos, key=lambda f: (not f[1].has_video, f[1].has_audio))
            self.set_video(video)
            self.set_dub(dub)
            return
        for p, info in infos:
            if not info.has_video:
                self.set_dub(p)
            elif not self.profile.video_path:
                self.set_video(p)
            else:
                box = QMessageBox(self)
                box.setWindowTitle(tr("ask.drop.title"))
                box.setText(tr("ask.drop.title"))
                box.setInformativeText(tr("ask.drop.text", name=Path(p).name))
                b_dub = box.addButton(tr("ask.drop.dub"), QMessageBox.ButtonRole.AcceptRole)
                b_vid = box.addButton(tr("ask.drop.video"), QMessageBox.ButtonRole.ActionRole)
                box.addButton(tr("ask.save.cancel"), QMessageBox.ButtonRole.RejectRole)
                box.setDefaultButton(b_dub)
                box.exec()
                if box.clickedButton() is b_dub:
                    self.set_dub(p)
                elif box.clickedButton() is b_vid:
                    self.set_video(p)

    # ------------------------------------------------------------------ projects
    def _project_name(self) -> str:
        if self.project_path:
            return Path(self.project_path).stem
        if self.profile.video_path:
            return Path(self.profile.video_path).stem
        return tr("untitled")

    def _update_title(self) -> None:
        self.setWindowTitle(f"{self._project_name()}[*] — Synchron")
        self.project_lbl.setText(self._project_name() + (" · " + tr("edited") if self.isWindowModified() else ""))
        if self.project_path:
            self.setWindowFilePath(self.project_path)

    def changeEvent(self, e) -> None:
        super().changeEvent(e)
        if e.type() == QEvent.Type.ModifiedChange and getattr(self, "_ready", False):
            self._update_title()

    def _write_project(self, path: str, session: dict | None = None) -> None:
        """Save the project (cuts and every setting are part of the profile). ``session``: extra
        state kept only in the auto-saved session file (which project it was, unsaved changes)."""
        p = self.collect_profile()
        p.name = Path(path).stem
        ps.save_profile(p, path, session)

    def save_project(self) -> bool:
        if not self.project_path:
            return self.save_project_as()
        try:
            self._write_project(self.project_path)
        except Exception as exc:
            self._error(str(exc))
            return False
        self.setWindowModified(False)
        self._add_recent(self.project_path)
        self._update_title()
        self._save_session()
        self.statusBar().showMessage(tr("status.saved", name=Path(self.project_path).name), 5000)
        return True

    def save_project_as(self) -> bool:
        start = self.project_path or str(Path(self._last_dir("project")) / (self._project_name() + ps.FILE_SUFFIX))
        path, _ = QFileDialog.getSaveFileName(self, tr("menu.save_as"), start,
                                              f"{tr('dlg.filter_project')} (*{ps.FILE_SUFFIX})")
        if not path:
            return False
        if not path.endswith(ps.FILE_SUFFIX):
            path += ps.FILE_SUFFIX
        self._remember_dir("project", path)
        before, self.project_path = self.project_path, path
        if self.save_project():
            return True
        self.project_path = before
        return False

    def open_project_dialog(self) -> None:
        if not self._maybe_save():
            return
        path, _ = QFileDialog.getOpenFileName(self, tr("act.open.tip"), self._last_dir("project"),
                                              f"{tr('dlg.filter_project')} (*{ps.FILE_SUFFIX});;"
                                              f"{tr('dlg.filter_all')} (*)")
        if path:
            self._remember_dir("project", path)
            self.open_project(path, ask=False)

    def open_project(self, path: str, ask: bool = True, session: bool = False) -> bool:
        if ask and not self._maybe_save():
            return False
        try:
            prof = ps.load_profile(path)
            data = json.loads(Path(path).read_text(encoding="utf-8"))
        except Exception as exc:
            self._error(tr("err.probe", file=path, err=exc))
            return False
        session_info = data.get("session") or {}
        legacy = data.get("mac") or {}     # files saved by the earlier Mac/Windows builds
        session_info = session_info or {k: legacy[k] for k in ("project_path", "dirty") if k in legacy}
        self._reset(keep_session=True)
        self.profile = prof
        vpath, apath = prof.video_path, prof.audio_path
        self.profile.video_path = ""
        self.profile.audio_path = ""
        self.apply_settings(prof.sync, prof.export)
        self.cuts = sorted((dict(c) for c in prof.sync.cuts), key=lambda c: c["src"])
        self._rebuild_cut_rows()
        vpath = self._locate(vpath)
        apath = self._locate(apath)
        self._loading = True
        try:
            if vpath:
                self.set_video(vpath, mark=False, track=prof.video_audio_track)
            if apath:
                self.set_dub(apath, mark=False, track=prof.audio_track)
            # set_video may have reset fps fields from the file; restore the saved ones
            self.video_fps.setCurrentText(fps_name(prof.sync.video_fps))
            if prof.sync.enable_fps_conversion or prof.sync.audio_fps != prof.sync.video_fps:   # else: never chosen
                self.audio_fps.setCurrentText(fps_name(prof.sync.audio_fps))
            self.fps_enable.setChecked(prof.sync.enable_fps_conversion)
        finally:
            self._loading = False
        if session:
            self.project_path = session_info.get("project_path") or None
            if self.project_path and not os.path.exists(self.project_path):
                self.project_path = None
            dirty = bool(session_info.get("dirty", False))
        else:
            self.project_path = path
            self._add_recent(path)
            dirty = False
        self._on_change(mark=False)
        self.setWindowModified(dirty)
        self._update_title()
        self._update_pages()
        self._hist_reset()
        if not session:
            self.statusBar().showMessage(tr("status.loaded", name=Path(path).name), 5000)
            self._save_session()
        return True

    def _locate(self, path: str) -> str:
        if not path or os.path.exists(path):
            return path or ""
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Warning)
        box.setWindowTitle(tr("ask.missing.title"))
        box.setText(tr("ask.missing.text", path=path))
        b_loc = box.addButton(tr("ask.missing.locate"), QMessageBox.ButtonRole.AcceptRole)
        box.addButton(tr("ask.missing.skip"), QMessageBox.ButtonRole.RejectRole)
        box.exec()
        if box.clickedButton() is b_loc:
            new, _ = QFileDialog.getOpenFileName(self, tr("ask.missing.locate"), str(Path(path).parent),
                                                 f"*{Path(path).suffix};;{tr('dlg.filter_all')} (*)")
            return new or ""
        return ""

    def _reset(self, keep_session: bool = False) -> None:
        self.player.stop()
        self.profile = SyncProfile(name="")
        self.project_path = None
        self.video_info = self.dub_info = self.dub_detail = None
        self.cuts = []
        self._dub_hd = None
        self.starts.clear("video")
        self.starts.clear("dub")
        self._stop_waveform("video")
        self._stop_waveform("dub")
        self._preview_audio = None
        self._preview_token += 1        # a preview still being prepared belongs to the old project: ignore it
        self._stop_preview()
        if hasattr(self, "black_box"):
            self._cancel_black()
            self.scene_box.clear()
        self._rebuild_cut_rows()
        try:
            self.player.load("", "")
        except Exception:
            pass
        self._new_waveform()
        self.apply_settings(SyncSettings(), last_choice(self.settings))
        self.offset_spin.setValue(0)
        self._update_cards()
        self._update_pages()
        self._update_title()
        self.setWindowModified(False)
        if not keep_session:
            self._clear_session()
        if hasattr(self, "_hist"):
            self._hist_reset()

    def open_convert(self) -> None:
        if not self.tools:
            self._error(tr("err.ffmpeg"))
            return
        if not self._convert:           # closing it only hides it: its list stays
            self._convert = ConvertDialog(self, self.tools, DUB_LANGS, DUB_EXT, self.settings)
        self._convert.show()
        self._convert.raise_()

    def open_queue(self) -> None:
        if not self.exporter:
            self._error(tr("err.ffmpeg"))
            return
        if not self._queue:
            self._queue = QueueDialog(self, self.tools, self.exporter._backend, lambda: (
                self.project_path or self.profile.video_path or tr("untitled"),
                copy.deepcopy(self.collect_profile())), self._exporting)
        self._queue.show()
        self._queue.raise_()

    def _batch_windows(self) -> list[BatchDialog]:
        return [d for d in (self._convert, self._queue) if d]

    def new_project(self) -> None:
        if not self._maybe_save():
            return
        self._reset()
        self.statusBar().showMessage(tr("status.ready"))

    def _maybe_save(self) -> bool:
        """Ask to save unsaved changes. Returns False if the user cancelled."""
        if not self.isWindowModified() or not (self.profile.video_path or self.profile.audio_path):
            return True
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Question)
        box.setWindowTitle(tr("ask.save.title"))
        box.setText(tr("ask.save.text", name=self._project_name()))
        b_yes = box.addButton(tr("ask.save.yes"), QMessageBox.ButtonRole.AcceptRole)
        b_no = box.addButton(tr("ask.save.no"), QMessageBox.ButtonRole.DestructiveRole)
        box.addButton(tr("ask.save.cancel"), QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(b_yes)
        box.exec()
        if box.clickedButton() is b_yes:
            return self.save_project()
        return box.clickedButton() is b_no

    # recent projects
    def _recent(self) -> list[str]:
        v = self.settings.value("recent", [])
        if isinstance(v, str):
            v = [v]
        return [p for p in (v or []) if p and os.path.exists(p)]

    def _add_recent(self, path: str) -> None:
        r = [p for p in self._recent() if p != path]
        r.insert(0, path)
        self.settings.setValue("recent", r[:MAX_RECENT])
        self._fill_recent_list()

    def _fill_recent_menu(self) -> None:
        self.m_recent.clear()
        r = self._recent()
        if not r:
            a = self.m_recent.addAction(tr("menu.recent.none"))
            a.setEnabled(False)
            return
        for p in r:
            a = self.m_recent.addAction(Path(p).stem)
            a.setToolTip(p)
            a.triggered.connect(lambda _=False, p=p: self.open_project(p))
        self.m_recent.addSeparator()
        self.m_recent.addAction(tr("menu.recent.clear"), lambda: (self.settings.setValue("recent", []),
                                                                  self._fill_recent_list()))

    def _fill_recent_list(self) -> None:
        if not hasattr(self, "recent_list"):
            return
        self.recent_list.clear()
        r = self._recent()
        self.recent_title.setVisible(bool(r))
        self.recent_list.setVisible(bool(r))
        for p in r:
            it = QListWidgetItem(f"📁  {Path(p).stem}")
            it.setToolTip(p)
            it.setData(Qt.ItemDataRole.UserRole, p)
            self.recent_list.addItem(it)

    # presets
    def save_preset(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self, tr("menu.preset_save"), self._last_dir("preset"),
                                              f"{tr('dlg.filter_preset')} (*{ps.PRESET_SUFFIX})")
        if not path:
            return
        if not path.endswith(ps.PRESET_SUFFIX):
            path += ps.PRESET_SUFFIX
        self._remember_dir("preset", path)
        sync = self.sync_settings()
        sync.cuts, sync.locked_start = [], None      # they belong to one dub file, not to a preset
        try:
            ps.save_preset(sync, self.export_settings(), path, Path(path).stem)
        except OSError as exc:
            self._error(str(exc))

    def load_preset(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, tr("menu.preset_load"), self._last_dir("preset"),
                                              f"{tr('dlg.filter_preset')} (*{ps.PRESET_SUFFIX});;"
                                              f"{tr('dlg.filter_all')} (*)")
        if not path:
            return
        try:
            sync, export, _name = ps.load_preset(path)
        except Exception as exc:
            self._error(str(exc))
            return
        self.apply_settings(sync, export)
        self._on_change()

    # session (auto-resume)
    def _session_file(self) -> Path:
        return app_data_dir() / ("session" + ps.FILE_SUFFIX)

    def _save_session(self) -> None:
        if not (self.profile.video_path or self.profile.audio_path):
            return
        try:
            self._write_project(str(self._session_file()),
                                {"project_path": self.project_path or "", "dirty": self.isWindowModified()})
        except Exception as exc:
            log.warning("Session save failed: %s", exc)

    def _clear_session(self) -> None:
        try:
            self._session_file().unlink(missing_ok=True)
        except Exception:
            pass

    def offer_resume(self) -> None:
        f = self._session_file()
        if not f.exists():
            return
        try:
            data = json.loads(f.read_text(encoding="utf-8"))
            prof = data.get("profile", {})
        except Exception:
            return
        paths = [p for p in (prof.get("video_path"), prof.get("audio_path")) if p]
        if not any(os.path.exists(p) for p in paths):
            return
        detail = "\n".join("• " + Path(p).name for p in paths)
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Question)
        box.setWindowTitle(tr("ask.resume.title"))
        box.setText(tr("ask.resume.text", detail=detail))
        b_yes = box.addButton(tr("ask.resume.yes"), QMessageBox.ButtonRole.AcceptRole)
        box.addButton(tr("ask.resume.no"), QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(b_yes)
        box.exec()
        if box.clickedButton() is b_yes:
            if self.open_project(str(f), ask=False, session=True):
                self.statusBar().showMessage(tr("status.resumed"), 6000)
        else:
            self._clear_session()

    # ------------------------------------------------------------------ export
    def _update_export_buttons(self) -> None:
        can = bool(self.profile.video_path and self.profile.audio_path) and not self._exporting()
        for x in (self.export_btn, self.export_arrow, self.a_export, self.a_export_sound):
            x.setEnabled(can)

    def _profile_to_export(self) -> SyncProfile | None:
        """The profile, if there is something to export now; else says why not."""
        if self._queue and self._queue.running():
            self._error(tr("err.one_export"))
            return None
        p = self.collect_profile()
        if p.video_path and p.audio_path and self.exporter:
            return p
        self._error(tr("err.ffmpeg" if p.video_path and p.audio_path else "err.need_both"))
        return None

    def export(self) -> None:
        self._export_with_settings(sound=False)

    def export_sound(self) -> None:
        """Only the dub's sound, as it would be in the video."""
        self._export_with_settings(sound=True)

    def _export_with_settings(self, sound: bool) -> None:
        """Ask for the settings, remember them for the next export, ask for the file and start."""
        p = self._profile_to_export()
        if not p:
            return
        plan, cuts_on = sync_engine.build_plan(p.sync), bool(active_cuts(self.cuts))
        before = last_choice(self.settings, sound=True) if sound else self._export
        ex = ask_settings(before, sound, lambda e: outcome(e, plan, p, cuts_on, self._ffprobe), self)
        if ex is None:
            return
        remember_choice(self.settings, ex, sound)
        if not sound and ex != self._export:
            self._export = ex
            self._on_change()                   # they are saved in the project too
        out = ask_file(self, p.video_path, ex.container)
        if out:
            self._start_export(replace(p, export=ex), out)

    def _start_export(self, p: SyncProfile, out: str) -> None:
        if replaces_source(p, out):
            self._error(tr("err.export_over"))
            return
        self.player.pause()                     # not stop(): that takes the picture away
        total = self.video_info.duration if self.video_info else 0.0
        w = ExportWorker(self.exporter, p, out, total)    # works on its own copy of the profile
        w.progress.connect(self._on_progress)
        w.done.connect(self._on_export_done)
        w.failed.connect(self._on_export_failed)
        self._export_worker = w
        self.export_arrow.set_exporting(True)
        self._on_progress(0)
        self._start_worker(w)
        self._update_export_buttons()

    def _exporting(self) -> bool:
        return self._export_worker is not None and self._export_worker.isRunning()

    def _on_progress(self, frac: float) -> None:
        pct = max(0, min(100, int(frac * 100)))
        self.export_btn.set_progress(frac)
        self.export_btn.setText(tr("status.exporting", p=pct))

    def _export_finished(self) -> None:
        self.export_btn.set_progress(None)
        self.export_btn.setText(tr("exp.button"))
        self.export_arrow.set_exporting(False)
        self.statusBar().clearMessage()
        self._export_worker = None
        self._update_export_buttons()

    def _on_export_done(self, out: str) -> None:
        self._export_finished()
        self.statusBar().showMessage(tr("status.exported", name=Path(out).name), 10000)
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Information)
        box.setWindowTitle(tr("done.title"))
        box.setText(tr("done.title"))
        notes = self.exporter.last_notes if self.exporter else {}
        note = notes.get("audio_fallback")
        vfb = notes.get("video_fallback")
        box.setInformativeText(tr("done.text", path=out) +
                               (tr("done.fallback", a=note[0], b=note[1], br=note[2]) if note else "") +
                               (tr("done.video_fallback", hw=vfb) if vfb else ""))
        b_show = box.addButton(tr("done.reveal" if IS_MAC else "done.reveal.win" if IS_WIN else "done.reveal.other"),
                               QMessageBox.ButtonRole.ActionRole)
        b_open = box.addButton(tr("done.play"), QMessageBox.ButtonRole.ActionRole)
        box.addButton(tr("done.ok"), QMessageBox.ButtonRole.AcceptRole)
        box.exec()
        if box.clickedButton() is b_show:
            reveal(out)
        elif box.clickedButton() is b_open:
            open_file(out)

    def _on_export_failed(self, err: str) -> None:
        self._export_finished()
        self.statusBar().clearMessage()
        if self.exporter and self.exporter._cancelled:
            return                              # stopped on purpose (window closing)
        self._error(tr("err.export", err=err))

    # ------------------------------------------------------------------ misc
    def show_help(self, tab: int = 0) -> None:
        HelpDialog(self, tab).show()

    def show_tour(self, tours) -> None:
        TourDialog(tours, self.theme.dark, self).show()

    def tour_after_update(self) -> None:
        """The new features, the first time a new version starts."""
        tours = take_unseen(self.settings)
        if tours:
            self.show_tour(tours)

    def _restore_geometry(self) -> None:
        g = self.settings.value("geometry")
        if g:
            self.restoreGeometry(g)
        else:
            self.resize(1280, 800)
        for key, split in (("split/main", self.main_split), ("split/editor", self.editor_split)):
            s = self.settings.value(key)
            if s:
                split.restoreState(s)

    def _confirm_stop_export(self) -> bool:
        """Closing while exporting: ask, and if confirmed stop ffmpeg, which deletes the unfinished file."""
        if not self._exporting():
            return True
        w = self._export_worker
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Warning)
        box.setWindowTitle(tr("ask.quit_export.title"))
        box.setText(tr("ask.quit_export.title"))
        box.setInformativeText(tr("ask.quit_export.text", name=Path(w.output).name))
        b_stop = box.addButton(tr("ask.quit_export.stop"), QMessageBox.ButtonRole.DestructiveRole)
        b_wait = box.addButton(tr("ask.quit_export.wait"), QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(b_wait)
        box.exec()
        if box.clickedButton() is not b_stop:
            return False
        self.exporter.cancel()
        w.wait(15000)
        return True

    def closeEvent(self, event) -> None:
        if (not self._confirm_stop_export() or not all(d.confirm_stop() for d in self._batch_windows())
                or not self._maybe_save()):
            event.ignore()
            return
        self._save_session()
        self.settings.setValue("geometry", self.saveGeometry())
        self.settings.setValue("split/main", self.main_split.saveState())
        self.settings.setValue("split/editor", self.editor_split.saveState())
        self.player.stop()
        if self._black_worker:
            self._black_worker.stop()
        for d in self._batch_windows():
            d.reject()
        self.scene_box.clear()
        self.dub_picture.show("")
        stop_jobs(self._workers)     # the export was stopped above
        cleanup_previews()
        super().closeEvent(event)
