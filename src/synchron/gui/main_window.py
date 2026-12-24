"""Main application window: wires preview, waveform, controls and engine."""
from __future__ import annotations

import logging
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QAction, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QFileDialog, QHBoxLayout, QMainWindow, QMessageBox, QProgressBar,
    QPushButton, QSplitter, QVBoxLayout, QWidget,
)

from synchron.config import AppConfig
from synchron.core import sync_engine
from synchron.gui.help_dialog import HelpDialog
from synchron.core.ffmpeg_utils import FFmpegError, resolve_tools
from synchron.core.video_processor import Exporter, probe
from synchron.gui.controls import ControlPanel
from synchron.gui.player_widget import PreviewPlayer
from synchron.gui.waveform_widget import WaveformWidget
from synchron.gui.workers import ExportWorker, WaveformWorker, stop_jobs
from synchron.models import MediaInfo, SyncProfile
from synchron.persistence import project_store

log = logging.getLogger(__name__)


class MainWindow(QMainWindow):
    def __init__(self, config: AppConfig) -> None:
        super().__init__()
        self.setWindowTitle("Synchron — Video/Voice Sync")
        self.resize(1100, 720)
        self._config = config
        self._profile = SyncProfile()
        self._video_info: MediaInfo | None = None
        self._audio_duration = 0.0
        self._wf_worker: WaveformWorker | None = None
        self._wf_video_worker: WaveformWorker | None = None
        self._export_worker: ExportWorker | None = None

        self._tools = resolve_tools(config.ffmpeg_path, config.ffprobe_path)
        self._exporter = Exporter(self._tools, config.section("audio").get("stretch_backend", "auto"))

        self._build_ui()
        self._build_menu()

    # -- UI ------------------------------------------------------------------
    def _build_ui(self) -> None:
        self.player = PreviewPlayer()
        self.waveform = WaveformWidget()
        self.controls = ControlPanel()

        left = QWidget()
        lv = QVBoxLayout(left)
        lv.addWidget(self.player, 3)
        lv.addWidget(self.waveform, 1)

        right = QWidget()
        rv = QVBoxLayout(right)
        help_btn = QPushButton("? Help")
        help_btn.setFixedHeight(24)
        help_btn.setStyleSheet("font-size: 11px; color: #aaa;")
        help_btn.clicked.connect(self._show_help)
        help_row = QHBoxLayout()
        help_row.addStretch(1)
        help_row.addWidget(help_btn)
        rv.addLayout(help_row)
        rv.addWidget(self.controls, 1)
        self.export_btn = QPushButton("Export…")
        self.export_btn.clicked.connect(self._on_export)
        rv.addWidget(self.export_btn)

        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.addWidget(left)
        splitter.addWidget(right)
        splitter.setSizes([720, 380])

        central = QWidget()
        layout = QHBoxLayout(central)
        layout.addWidget(splitter)
        self.setCentralWidget(central)

        self.progress = QProgressBar()
        self.progress.setVisible(False)
        self.statusBar().addPermanentWidget(self.progress)
        self.statusBar().showMessage("Open a video and a dub to begin.")

        # live wiring
        self.controls.offsetChanged.connect(self.waveform.set_offset)
        self.controls.offsetChanged.connect(self.player.set_offset)
        self.controls.settingsChanged.connect(self._on_settings_changed)
        self.player.positionChanged.connect(self.waveform.set_playhead)
        self.waveform.offsetChanged.connect(self.controls.offset_spin.setValue)
        self.waveform.videoMuted.connect(self.player.set_video_muted)
        self.waveform.dubMuted.connect(self.player.set_dub_muted)
        self.waveform.gainChanged.connect(self.player.set_gain)
        # Apply initial mute state (video muted by default)
        self.player.set_video_muted(True)

    def _build_menu(self) -> None:
        m = self.menuBar().addMenu("&File")
        self._add(m, "Open &Video…",       self._open_video,       "Ctrl+O")
        self._add(m, "Open &Dub (MP3)…",   self._open_audio,       "Ctrl+Shift+O")
        m.addSeparator()
        self._add(m, "&Load Profile…",      self._load_profile,     "Ctrl+L")
        self._add(m, "&Save Profile…",      self._save_profile,     "Ctrl+S")
        m.addSeparator()
        self._add(m, "&Import Settings Preset…", self._import_preset, "Ctrl+Shift+I")
        self._add(m, "E&xport Settings Preset…", self._export_preset, "Ctrl+Shift+E")
        m.addSeparator()
        self._add(m, "E&xport…",            self._on_export,        "Ctrl+E")
        m.addSeparator()
        self._add(m, "&Quit",               self.close,             "Ctrl+Q")

        h = self.menuBar().addMenu("&Help")
        self._add(h, "&Help / Shortcuts",   self._show_help,        "F1")
        self._add(h, "&About",              self._show_help)

        self._register_shortcuts()

    def _add(self, menu, text: str, slot, shortcut: str = "") -> None:
        act = QAction(text, self)
        act.triggered.connect(slot)
        if shortcut:
            act.setShortcut(QKeySequence(shortcut))
        menu.addAction(act)

    def _register_shortcuts(self) -> None:
        def sc(key: str, slot) -> None:
            QShortcut(QKeySequence(key), self).activated.connect(slot)

        sc("Space",       self.player.toggle)
        sc("Left",        lambda: self.controls._nudge(-100))
        sc("Right",       lambda: self.controls._nudge(100))
        sc("Ctrl+Left",   lambda: self.controls._nudge(-1000))
        sc("Ctrl+Right",  lambda: self.controls._nudge(1000))
        sc("Shift+Left",  lambda: self.controls._nudge_frame(-1))
        sc("Shift+Right", lambda: self.controls._nudge_frame(1))

    # -- file actions --------------------------------------------------------
    def _open_video(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, "Open video", "", "Video (*.mp4 *.mkv *.mov *.avi);;All files (*)")
        if not path:
            return
        try:
            self._video_info = probe(self._tools, path)
        except FFmpegError as exc:
            return self._error("Probe failed", str(exc))
        self._profile.video_path = path
        self.controls.set_video_fps(self._video_info.fps)
        self._reload_preview()
        if self._video_info.has_audio:
            self._load_video_waveform(path)
        else:
            self.waveform.clear_video_waveform()
        self.statusBar().showMessage(
            f"Video: {Path(path).name}  {self._video_info.width}×{self._video_info.height} "
            f"@ {self._video_info.fps:g}fps")

    def _open_audio(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, "Open dub", "", "Audio (*.mp3 *.wav *.aac *.m4a);;All files (*)")
        if not path:
            return
        self._profile.audio_path = path
        self._reload_preview()
        self._load_dub_waveform(path)

    def _on_settings_changed(self) -> None:
        """Called on every control change; pushes offset + tempo to preview and waveform."""
        s = self.controls.sync_settings()
        plan = sync_engine.build_plan(s)
        # Order matters: set tempo first (changes position mapping), then offset.
        self.player.set_keep_pitch(s.preserve_pitch)     # the preview's pitch follows the export's
        self.player.set_tempo(plan.tempo)
        self.player.set_offset(s.offset_ms)
        self.waveform.set_tempo(plan.tempo)
        self.waveform.set_offset(s.offset_ms)

    def _reload_preview(self) -> None:
        self.player.load(self._profile.video_path, self._profile.audio_path)

    def _waveform_params(self) -> tuple[int, int]:
        a = self._config.section("audio")
        return int(a.get("waveform_sample_rate", 8000)), int(a.get("waveform_peaks", 4000))

    def _load_dub_waveform(self, path: str) -> None:
        sr, n = self._waveform_params()
        self._wf_worker = WaveformWorker(self._tools, path, sr, n)
        self._wf_worker.done.connect(self._on_dub_waveform)
        self._wf_worker.failed.connect(self._on_dub_waveform_failed)
        self.waveform.start_loading("dub")
        self._wf_worker.start()
        self.statusBar().showMessage("Decoding dub waveform…")

    def _load_video_waveform(self, path: str) -> None:
        sr, n = self._waveform_params()
        self._wf_video_worker = WaveformWorker(self._tools, path, sr, n)
        self._wf_video_worker.done.connect(self._on_video_waveform)
        # Non-fatal: video may have no audio stream.
        self._wf_video_worker.failed.connect(self._on_video_waveform_failed)
        self.waveform.start_loading("video")
        self._wf_video_worker.start()

    def _on_dub_waveform(self, peaks, duration: float) -> None:
        self._audio_duration = duration
        self.waveform.set_dub_waveform(peaks, duration)
        self.waveform.set_offset(self.controls.offset_spin.value())
        self.statusBar().showMessage(f"Dub: {Path(self._profile.audio_path).name}  {duration:.1f}s")

    def _on_video_waveform(self, peaks, duration: float) -> None:
        self.waveform.set_video_waveform(peaks, duration)

    def _on_dub_waveform_failed(self, err: str) -> None:
        self.waveform.clear_dub_waveform()
        self._error("Dub waveform failed", err)

    def _on_video_waveform_failed(self, err: str) -> None:
        self.waveform.clear_video_waveform()
        log.warning("Video waveform unavailable: %s", err)

    # -- profiles ------------------------------------------------------------
    def _collect_profile(self) -> SyncProfile:
        # keep what this window has no controls for (cuts, copy-only) so a re-save doesn't drop it
        cuts, copy_only = self._profile.sync.cuts, self._profile.export.copy_offset_only
        self._profile.sync = self.controls.sync_settings()
        self._profile.export = self.controls.export_settings()
        self._profile.sync.cuts = [dict(c) for c in cuts]
        self._profile.export.copy_offset_only = copy_only
        return self._profile

    def _save_profile(self) -> None:
        path, _ = QFileDialog.getSaveFileName(
            self, "Save profile", "", f"Synchron Project (*{project_store.FILE_SUFFIX})")
        if not path:
            return
        project_store.save_profile(self._collect_profile(), path)
        self.statusBar().showMessage(f"Saved profile: {Path(path).name}")

    def _load_profile(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, "Load profile", "", f"Synchron Project (*{project_store.FILE_SUFFIX})")
        if not path:
            return
        self._profile = project_store.load_profile(path)
        self.controls.load_settings(self._profile.sync, self._profile.export)
        if self._profile.video_path:
            try:
                self._video_info = probe(self._tools, self._profile.video_path)
            except FFmpegError:
                self._video_info = None
        self._reload_preview()
        if self._video_info and self._video_info.has_audio:
            self._load_video_waveform(self._profile.video_path)
        else:
            self.waveform.clear_video_waveform()
        if self._profile.audio_path:
            self._load_dub_waveform(self._profile.audio_path)
        self.statusBar().showMessage(f"Loaded profile: {Path(path).name}")

    # -- presets (settings only, no file paths) ------------------------------
    def _export_preset(self) -> None:
        path, _ = QFileDialog.getSaveFileName(
            self, "Export settings preset", "",
            f"Synchron Preset (*{project_store.PRESET_SUFFIX})")
        if not path:
            return
        sync = self.controls.sync_settings()
        export = self.controls.export_settings()
        project_store.save_preset(sync, export, path, name=Path(path).stem)
        self.statusBar().showMessage(f"Exported preset: {Path(path).name}")

    def _import_preset(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, "Import settings preset", "",
            f"Synchron Preset (*{project_store.PRESET_SUFFIX})")
        if not path:
            return
        try:
            sync, export, name = project_store.load_preset(path)
        except Exception as exc:
            return self._error("Import failed", str(exc))
        self.controls.load_settings(sync, export)
        self.statusBar().showMessage(f"Imported preset '{name}' from {Path(path).name}")

    # -- export --------------------------------------------------------------
    def _on_export(self) -> None:
        profile = self._collect_profile()
        if not profile.video_path or not profile.audio_path:
            return self._error("Cannot export", "Load both a video and a dub first.")
        suffix = f".{profile.export.container}"
        path, _ = QFileDialog.getSaveFileName(
            self, "Export", "", f"Media (*{suffix})")
        if not path:
            return
        if not path.endswith(suffix):
            path += suffix

        self.player.stop()
        self.progress.setVisible(True)
        self.progress.setValue(0)
        self.export_btn.setEnabled(False)
        total = self._video_info.duration if self._video_info else 0.0

        self._export_worker = ExportWorker(self._exporter, profile, path, total)
        self._export_worker.progress.connect(lambda f: self.progress.setValue(int(f * 100)))
        self._export_worker.done.connect(self._on_export_done)
        self._export_worker.failed.connect(self._on_export_failed)
        self._export_worker.start()
        self.statusBar().showMessage("Exporting…")

    def _on_export_done(self, output: str) -> None:
        self.progress.setVisible(False)
        self.export_btn.setEnabled(True)
        self.statusBar().showMessage(f"Exported: {output}")
        QMessageBox.information(self, "Export complete", f"Saved:\n{output}")

    def _on_export_failed(self, err: str) -> None:
        self.progress.setVisible(False)
        self.export_btn.setEnabled(True)
        self._error("Export failed", err)

    # -- misc ----------------------------------------------------------------
    def _show_help(self) -> None:
        HelpDialog(self).exec()

    def _error(self, title: str, msg: str) -> None:
        log.error("%s: %s", title, msg)
        QMessageBox.critical(self, title, msg)

    def closeEvent(self, event) -> None:  # noqa: N802
        self.player.stop()
        stop_jobs([self._wf_worker, self._wf_video_worker])   # don't wait for a long waveform decode
        super().closeEvent(event)
