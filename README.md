# BANCUT

**English** · [Русский](README.ru.md) · [Downloads](https://github.com/TheDragon69/BANCUT/releases/tag/v0.5.0) · [Project handbook](MASTER.md)

BANCUT is a local video editor that detects profanity in Russian and English speech. It transcribes a video and marks words on a timeline. By default, it fades those words to silence and removes them from the exported subtitles.

You get one video and separate SRT and WebVTT subtitles. By default, FFmpeg copies the picture without re-encoding it. BANCUT adds no watermark or overlays. Graphics already in the video stay visible.

**BANCUT 0.5.0 opens in its own window.** Choose [Windows](#windows) or [Linux](#linux) to get started. Once the studio opens, [clean your first video](#clean-your-first-video).

### What’s new in 0.5.0

**Before upgrading**, close BANCUT and back up the entire [data directory](#files-and-privacy). Version 0.5.0 automatically converts the SQLite database on first launch. Restore the backup before returning to v0.4.0.

- **Import video** copies the file in checked chunks. Pause and select the same unchanged file with the same title and language to resume in the same local studio profile. Cancel discards the partial copy. After 100%, BANCUT verifies the saved bytes before analysis. Allow time for this final read.
- **Link original** opens a local file without copying it. Keep the drive connected. BANCUT checks file identity and hashes the original before analysis and export. Use **Relink original** for a moved, byte-identical file. Import changed footage as a new project.
- **Create 540p preview** makes a smaller playback copy with frequent keyframes. Switch between it and the original on the timeline. Export always uses the source. In **Transcript** or **Captions**, search all cues, enter a time, or focus the list and use arrows, Home, End and Enter to jump to a cue. Caption copy and download include every cue in the selected format, even during search.
- The queue shows position and stage estimates when available. Closing the desktop app pauses active analysis at a safe boundary and stops active exports and preview creation. Waiting jobs resume on restart. Restart cancelled exports manually. If space is tight, uncheck **Keep separate WAV files**. A temporary mix is still needed for quality checks. Large audio files use RF64, which requires a compatible player.
- **Delete export files** removes one entry and its internal files. Save As videos and linked originals stay on disk. **Clear Cache** deletes all projects and incomplete transfers but keeps downloaded models. Free-space estimates cannot predict every encoder or drive limit.
- Re-run automatic analysis to check for missed language changes at the ends of speech sections. Older automatic checkpoints may restart. Recognition can still miss or mistime words. Review the transcript and correct it before export.
- After export, review any warnings. The click check now gives the timestamp of the largest sample jump near a mute. Listen there and compare it with the original.

## Download v0.5.0

| System | Installer | Archive |
|---|---|---|
| Windows x64 | [EXE](https://github.com/TheDragon69/BANCUT/releases/download/v0.5.0/BANCUT-0.5.0-Windows-x64-Setup.exe) | [ZIP](https://github.com/TheDragon69/BANCUT/releases/download/v0.5.0/BANCUT-0.5.0-Windows-x64.zip) |
| Linux x64 | [DEB](https://github.com/TheDragon69/BANCUT/releases/download/v0.5.0/bancut_0.5.0-1_amd64.deb) | [tar.gz](https://github.com/TheDragon69/BANCUT/releases/download/v0.5.0/BANCUT-0.5.0-Linux.tar.gz) · [ZIP](https://github.com/TheDragon69/BANCUT/releases/download/v0.5.0/BANCUT-0.5.0-Linux.zip) |
| Linux ARM64 | [DEB](https://github.com/TheDragon69/BANCUT/releases/download/v0.5.0/bancut_0.5.0-1_arm64.deb) | [tar.gz](https://github.com/TheDragon69/BANCUT/releases/download/v0.5.0/BANCUT-0.5.0-Linux-arm64.tar.gz) · [ZIP](https://github.com/TheDragon69/BANCUT/releases/download/v0.5.0/BANCUT-0.5.0-Linux-arm64.zip) |

**First launch requires internet access.** The launcher sets up Python and its dependencies. The first transcription downloads the speech model. The Windows installer is unsigned. Your operating system may warn you or block installation.

### Windows

- **Installer.** Run `BANCUT-0.5.0-Windows-x64-Setup.exe`, then open **BANCUT** from Start.
- **ZIP.** Extract the whole folder to a writable location. Double-click **BANCUT.exe** inside it. Keep the application files together.

Both editions require Microsoft Edge WebView2 Runtime. Setup uses Python 3.12 and downloads missing uv and FFmpeg tools into `.bancut/`. If startup fails, check `.bancut/desktop.log` beside the executable.

### Linux

**ZIP or tar.gz.** Choose x64 for `x86_64` or ARM64 for `aarch64`. Run `uname -m` if unsure. On Ubuntu 24.04, install the system dependencies once.

```sh
sudo apt install bash curl unzip ca-certificates libgomp1 libx11-6 ffmpeg python3 python3-gi python3-gi-cairo gir1.2-gtk-3.0 gir1.2-webkit2-4.1 gstreamer1.0-libav gstreamer1.0-plugins-good gstreamer1.0-plugins-bad
```

Extract the entire archive into a fresh directory. Open the `BANCUT/` folder and double-click **BANCUT**. Keep `app/`, `scripts/`, `web/` and `requirements.txt` beside the executable. If the file manager removed execute permission, open a terminal in that folder and run `chmod +x BANCUT`, then `./BANCUT`.

**DEB** installs the same folder under `/opt/BANCUT`, resolves dependencies through APT and adds a menu entry. Choose the file matching `dpkg --print-architecture`. On Ubuntu 24.04, run the following in the download directory, then open BANCUT from the applications menu or run `bancut`.

```sh
sudo apt install "./bancut_0.5.0-1_$(dpkg --print-architecture).deb"
```

The desktop launch check runs on x64. ARM64 packages are cross-compiled and checked for matching contents. Native ARM64 startup remains untested.

### Upgrading and closing the app

Wait for imports and exports to finish, close the studio window and back up the data directory before installing the update. When upgrading from the browser version, stop the old server with Ctrl+C in its terminal. If you extract the Windows ZIP into a new folder, set `BANCUT_DATA_DIR` to your previous `data` directory before launching to reopen your library.

Closing the window stops the local service. It uses the first free loopback port from 8000 through 8009.

## Clean your first video

1. **Import video.** Drop a video with sound or open the file picker. Set the optional title and speech language with the sliders button before importing. Analysis starts automatically. **EN / RU** changes the interface language.
2. **Review the Timeline.** Drag the waveform, use the arrow keys with the waveform focused, or jump between detections. The player plays the original audio. Use **Transcript** to import corrected SRT, WebVTT or timed JSON if needed. TXT files require supported timecodes. Review the cleaned text in **Captions**.
3. **Check Clean export.** Gradual mute applies automatically. Resolve preflight errors and check warnings. When copying video, choose a container that supports the original codec. MP4 works for H.264.
4. **Select Export clean video…** and choose a destination. Save queues the render. Cancel leaves the queue unchanged. Keep BANCUT running and check the exported video and quality report before sharing.

Gradual mute fades each detected word to silence in the middle and removes it from captions. Word edges may remain recognizable. Listen closely where speech overlaps or music plays.

### Long recordings

**Windows.** Large imports stream to disk. The studio shows the upload percentage, then checks the video. If a previous import left the window black, close that instance and restart from the updated version. Check the library first. If the project is missing, import the original again. During playback, a loading message indicates buffering. Use **Retry** if the player reports an error.

Turn the mouse wheel over the waveform to zoom, or use **+** and **−**. Click a group to zoom in, then click a marker to seek. Scroll with Shift + wheel or the lower slider. **Fit all** restores the overview. **Follow playhead** keeps playback in view.

Use **Pause** during analysis and wait for the paused status before closing. **Resume analysis** reuses compatible completed sections after a pause or interruption. If no checkpoint exists, choose **Re-run analysis**. **Cancel** clears unfinished transcription progress. These controls take effect at a processing boundary, which may take a full section. Restart interrupted exports from the beginning.

**Older projects.** Run analysis again before exporting an older automatic transcript. This realigns speech and mutes with the video clock and generates waveform detail. Uploaded corrections keep their own timestamps. Review old edits. Bleeps and speech replacements become mutes, manual inserts are inactive, and completed exports remain unchanged. Back up the library before switching if you need the old settings.

The default import saves one project copy. Transcription runs in ten-minute sections. Since v0.1.1, uploads have no default size limit. If you set `BANCUT_MAX_UPLOAD_MB`, set it to `0` before launch to disable that limit.

For six hours with gradual mute, allow space for the project copy plus about 9 GB for analysis and audio files, and room for the exported video at the destination. Use drives that support files over 4 GiB. Check the marked words before sharing.

## Files and privacy

**Changes in v0.2.1.** The studio opens directly to projects without the Projects or Voices tabs. Wait for active tasks to finish. Both deletion actions ask for confirmation.

- **Clear Cache** permanently deletes **all projects**, including those hidden by search, and clears cached analysis data. Downloaded models and linked originals stay on disk. This removes imported copies, transcripts, internal renders, reports and job history.
- The trash button beside a project deletes its files, job history and cache entries. Shared entries stay until the last project using them is deleted. Some older cache entries lack ownership information and may need to be regenerated.
- The studio saves the video in your chosen folder. Deleting the project leaves that export intact. Back up any captions, audio and quality reports you need before deleting a project.
- Windows stores projects in `data/` beside the application. The Linux launcher uses `$XDG_DATA_HOME/bancut/data` or `~/.local/share/bancut/data`. Set `BANCUT_DATA_DIR` before launch to choose another location.
- Speech recognition runs locally. BANCUT no longer synthesizes speech or sends replacement text to online voices.
- Use media you have permission to edit. Keep the studio on localhost. It has no user authentication.

### GPU transcription and rendering

After current jobs finish, restart BANCUT. BANCUT tries NVIDIA CUDA for speech recognition and falls back to CPU if unavailable. On Windows, the launcher installs cuBLAS in its private environment when it detects a CUDA device. For manual Windows setup, run `python -m pip install nvidia-cublas-cu12` in the same environment. On Linux, make the [GPU libraries](https://github.com/SYSTRAN/faster-whisper#gpu) available before starting Python.

The progress banner shows **GPU (CUDA)** or **CPU** and the current section. **Transcript** shows the device used to generate new transcripts and identifies cached results. Changing the device keeps existing transcripts. Audio extraction, text filtering, caption formatting and mixing still use the CPU. Set `BANCUT_WHISPER_DEVICE` before launch to `cpu` to skip GPU setup or `cuda` to require CUDA. The default is `auto`.

For the fastest export with unchanged picture quality, leave **Clean export → Video** on **Original (fastest)**. For H.264 conversion, choose **GPU · H.264 (NVENC)** with **Auto** (MP4), MP4 or MOV. This requires a compatible NVIDIA card, driver and FFmpeg build with NVENC. BANCUT tries CUDA decoding for compatible sources and can decode on the CPU. Re-encoding can reduce quality. For HDR, rotated, interlaced or odd-sized footage, or if the encoder check fails, choose **Original** with a compatible format.

Uploads now compute the cache key while saving. Identical imports can share recognition and waveform results. Timed JSON imports, transcript loading and exports with many muted words also run faster. The library now loads project summaries and fetches detailed quality reports when you open them.

## Run from source

**Windows x64.** Double-click [BANCUT.exe](BANCUT.exe) in the writable checkout. Keep the whole folder together. The unsigned launcher runs setup in the background and opens the studio using Microsoft Edge WebView2 Runtime. First setup and model downloads need internet access. Check `.bancut/desktop.log` if startup fails. To rebuild the launcher, run `powershell -NoProfile -ExecutionPolicy Bypass -File scripts/build-windows.ps1` from the repository root.

**Linux.** Install the [archive dependencies](#linux), then run this command from the repository root in an Ubuntu 24.04 desktop session.

```sh
bash scripts/start-linux.sh
```

Close the window to stop the local service. Wait for imports and exports to finish first. Stop any previous server before opening the same library. Desktop language preferences are separate from the browser. Playback depends on the system codecs.

For API development with Python 3.12, Tkinter and FFmpeg 6+ with ffprobe on PATH, run `python -m pip install -r requirements.txt` in a virtual environment and `python -m uvicorn app.main:app --host 127.0.0.1 --port 8000`. The [interactive API](http://127.0.0.1:8000/docs) includes the [render variants](MASTER.md#render-contract).

### Try a sample

```sh
python scripts/make_demo_clip.py --out demo.mp4 --srt demo.srt
```

Select `demo.mp4`, then upload `demo.srt` under **Transcript**. The synthetic video uses test audio. The accompanying bilingual subtitles supply four detections across three cues.

### Development

The built interface is included in `web/dist`. To rebuild with Node.js 20.19+ or 22.12+, run `npm ci` and `npm run build` in `web/`. From the repository root, run `python -m pytest -q` for the test suite or `python scripts/smoke.py` for a three-variant render check.

See [configuration](MASTER.md#configuration), [API routes](MASTER.md#api-overview), [verification results](MASTER.md#verification), [roadmap](MASTER.md#roadmap) and [change history](MASTER.md#change-history).
