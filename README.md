# Synchron — Video/Voice Sync

**English** · [Ελληνικά](README.el.md)

[![CI](https://github.com/JimChr-R4GN4R/Synchron/actions/workflows/ci.yml/badge.svg)](https://github.com/JimChr-R4GN4R/Synchron/actions/workflows/ci.yml)
[![Export matrix](https://github.com/JimChr-R4GN4R/Synchron/actions/workflows/matrix.yml/badge.svg)](https://github.com/JimChr-R4GN4R/Synchron/actions/workflows/matrix.yml)

Desktop app (Windows and macOS) to synchronize a video with an external dubbing track and export a new file using the dubbed audio.

## Features

- Interface in Greek and English with collapsible sections, drag & drop, projects (save, recent, automatic
  resume) and undo / redo. The original single-window interface is still there: `synchron --classic`
- Timeline: click to jump, scrub, Shift + wheel to scroll, drag the dub to change the offset (with a lock),
  sharp waveform at every zoom level
- Cuts in the dub for long pauses, with automatic black-screen detection
- Sound comparison: finds the speed, the offset and the cuts from the music and the effects, whatever the languages are
- Scene comparison when the dub is a video too: finds the speed, the offset and the scenes only one of them has
- The dub's own video can be shown in the corner of the preview, or see-through over the original
- Audio codec choice: "same as the dub" or a specific encoder (AAC incl. Apple CoreAudio on macOS and Windows
  Media Foundation on Windows, HE-AAC, E-AC3, AC3, DTS, TrueHD, MP3, MP2, Opus, Vorbis, FLAC, ALAC, WavPack,
  TTA, PCM); automatic fallback if an encoder refuses
- When only the offset changes, the dub is copied without re-encoding (like a delay in MKVToolNix)
- 5.1 / 7.1 dubs: every channel stays in place; a proper 5.1 / stereo when a codec can't hold them all
- The dub can be almost any audio or video file (mp3, aac, ac3, eac3, dts, truehd, flac, wav, aiff, opus,
  ogg, wma, mka, mp4, mkv, ts, avi, ...)
- All original audio tracks and the subtitles are kept; video re-encoding falls back to the CPU if the GPU
  encoder can't open
- Manual offset (±ms) with ±10 / ±100 ms nudges and frame stepping
- FPS conversion (23.976 / 24 / 25 / 29.97 / 30) with automatic tempo calculation
- Pitch-preserving time-stretch (Rubberband, auto-fallback to FFmpeg `atempo`)
- A/V preview with live offset, cuts and speed, without audio stutter, plus a speaker / headphone delay setting
- Waveform display with draggable offset marker
- Save/load sync profiles (`.synchronproj`)
- Export to MP4/MKV, replace audio or keep original as a 2nd track, optional HW-accelerated transcode
- Export only the synced dub, without the video (MKA)

## Download (Windows / macOS)

Ready-to-run packages with everything included (Python, Qt and FFmpeg): nothing else to install.
Get the latest version from **[Releases](https://github.com/JimChr-R4GN4R/Synchron/releases/latest)**, under *Assets*.

### Windows (64-bit, Windows 10 or 11)

1. Download `Synchron-<version>-Windows.zip`.
2. Unzip it anywhere, e.g. in Documents (right-click → *Extract All…*). Keep `Synchron.exe` next to the
   `runtime` folder.
3. Double-click `Synchron.exe`.
4. The first time, Windows may show *"Windows protected your PC"*, because the program is not digitally
   signed: click **More info** → **Run anyway**. This is needed only once.

For a desktop shortcut, or to pin it to the taskbar / Start, right-click `Synchron.exe` itself (on Windows 11
under *Show more options*), not the button of the open window.
If it does not start, send the file `%LOCALAPPDATA%\Synchron\launcher.log`.

### macOS (Apple Silicon: M1 or newer, macOS 14 Sonoma or newer)

1. Download `Synchron-<version>-Mac-AppleSilicon.zip` and open it (Safari unzips it by itself): you get
   `Synchron.app`.
2. Drag `Synchron.app` into the **Applications** folder.
3. The app is not signed by Apple, so macOS blocks it the first time. This is needed only once:
   - **macOS 15 Sequoia or newer:** open the app once and close the warning (*Done*). Then open
     **System Settings → Privacy & Security**, scroll down, click **Open Anyway** next to Synchron and confirm.
   - **macOS 14 Sonoma:** right-click (or Control-click) `Synchron.app` → **Open**, then **Open** again.

   If macOS says the app *"is damaged and can't be opened"*, run this in Terminal and open it again:
   `xattr -dr com.apple.quarantine /Applications/Synchron.app`

Intel Macs: there is no package; run Synchron from source (below).
If it does not start, send the file `~/Library/Logs/Synchron-launcher.log`.

### Updating

Synchron checks for a new version at startup (at most once a day; it can be turned off in the **Help** menu),
or any time from **Help → Check for updates…**. To update, download the new zip and replace the old folder
(Windows) or the app in Applications (Mac). Your settings and projects are kept.

### Reporting a problem

Choose **Help → Open log folder** and attach `synchron.log` to your
[issue](https://github.com/JimChr-R4GN4R/Synchron/issues). Nothing is sent automatically. The log contains the names and
folders of your files, so look through it first and remove what you don't want others to see.

## Run from source (Python)

### Requirements

- Python 3.12+
- FFmpeg + FFprobe on `PATH` (or set paths in config)

### Install

```bash
pip install -e .            # core
pip install -e ".[hq]"      # + Rubberband high-quality stretch
```

### Run

```bash
synchron                # via entry point
python -m synchron      # or as a module
synchron --classic      # the original single-window interface
```

To build the portable Windows / macOS packages yourself, see [BUILD.md](BUILD.md).

## Configuration

Defaults: `config/default_config.toml`. Override per-user at the platform config dir
(`<AppConfigLocation>/synchron/config.toml`), e.g. to set FFmpeg paths, logging level,
waveform resolution, stretch backend, and export defaults.

## Layout

```
src/synchron/
  app.py  __main__.py  config.py  logging_setup.py  models.py  i18n.py (Greek / English texts)
  core/      ffmpeg_utils.py  sync_engine.py  audio_processor.py  video_processor.py
             codecs.py      audio codecs, copy-or-encode decision, channels, cuts, kept tracks
  persistence/ project_store.py
  gui/       main_window.py  controls.py  player_widget.py  waveform_widget.py  workers.py  hdwave.py
  ui/        main.py  window.py  widgets.py  timeline.py  cuts.py  help.py   (the new interface)
packaging/   mac/ windows/ tools/ launch.py   (portable packages, see BUILD.md)
tests/       test_sync_engine.py · matrix/ (real exports of every file / codec / mode combination)
```

## Sync math

- `frames → ms = frames * 1000 / fps`
- FPS tempo = `video_fps / audio_fps` (pitch corrected; e.g. 25→24 fps ≈ 0.96×)
- `+offset` delays the dub (`adelay`); `−offset` trims its head (`atrim`)

## Tests

```bash
pytest                                                    # unit tests
bash tests/matrix/make_media.sh /tmp/matrix/media         # test media (43 dubs, 16 videos)
python tests/matrix/run_matrix.py src /tmp/matrix/media /tmp/matrix/out   # ~1000 real exports, checks timing ±25 ms
python tests/matrix/run_files.py src /tmp/matrix/media    # waveform, preview, window, black-screen detection
```

## License

[PolyForm Noncommercial 1.0.0](LICENSE.md): you may use, change and share Synchron for any **noncommercial** purpose.
Whoever shares it, changed or not, must include the license and its `Required Notice` line (the attribution).
For commercial use, ask for permission first. Python, Qt / PySide6, FFmpeg and the other included components keep
their own licenses.

## Credits

Synchron by **JimChr-R4GN4R**. Mac / Windows version, new interface and export features by **fotis16961**.
