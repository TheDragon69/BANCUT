# BANCUT

**English** · [Русский](README.ru.md) · [Downloads](https://github.com/TheDragon69/BANCUT/releases/tag/v0.7.0) · [Project handbook](https://github.com/TheDragon69/BANCUT/blob/main/MASTER.md)

BANCUT is a local video editor that detects profanity in Russian and English speech. It transcribes a video and marks words on a timeline. By default, it fades those words to silence and removes them from the exported subtitles.

You get one video and separate SRT and WebVTT subtitles. By default, FFmpeg copies the picture without re-encoding it. BANCUT adds no watermark or overlays. Graphics already in the video stay visible.

**BANCUT 0.7.0 opens in its own window.** Choose [Windows](#windows) or [Linux](#linux) to get started. Once the studio opens, [clean your first video](#clean-your-first-video).

### What’s new in 0.7.0

- Each launch starts a private session for access to projects and videos.
- Video exports drop source tags, including author and location, along with chapters.
- BANCUT restricts access to its local folders and opens media in FFmpeg with network protocols disabled.
- Limits on API copies, transcript uploads and queued jobs reduce the risk of running out of disk space or memory.

### Changes in 0.6.2

- Each launch starts a private session for access to projects and videos.
- Video exports drop source tags, including author and location, along with chapters.
- BANCUT restricts access to its local folders and opens media in FFmpeg with network protocols disabled.
- Limits on API copies, transcript uploads and queued jobs reduce the risk of running out of disk space or memory.

### Changes in 0.6.1

**Before upgrading**, close BANCUT and back up the [data directory](#files-and-privacy). No migration is needed from v0.5.0 through v0.6.0. Older libraries are converted automatically. Restore your backup before returning to v0.4.0.

**Clear Cache** and **Delete project** now open an **Attention** dialog in the studio language. The warning explains which files will be deleted and which will stay on disk. The local server address no longer appears.

### Changes in 0.6.0

Long recordings transcribe and export faster. Transcript search, waveform drawing and project opening also take less time. Resuming skips audio reads for completed sections.

- **Transcription.** With the default small model on NVIDIA CUDA, BANCUT can process up to six ten-minute sections together. This uses more memory. Words and timestamps can vary, so review the detections. Pause saves completed sections. Set `BANCUT_WHISPER_BATCH_SIZE=1` before launch to process new sections one at a time.
- **Clean export.** For videos at least a minute long, BANCUT measures the muted mix and uses a fixed gain with peak limiting when the loudness range permits it. Other mixes use dynamic normalization. Volume changes can sound different. The video stream is still copied and the finished audio is checked. Set `BANCUT_FAST_EXPORT=0` before launch to restore the previous audio processing.

The progress bar shows **Measuring mix loudness** separately from encoding. The quality report lists the normalization method and time spent checking the export.

### Changes in 0.5.2

The Timeline no longer shows **Create 540p preview**. You can still switch between an existing preview and the original. Export always uses the original. On startup, BANCUT reloads the interface so old controls disappear after an update.

### Working with video

- **Import video** lists only supported video formats. Choose or drop a video with sound to open the original in place. Keep its drive connected. If you move the file, refresh the project and use **Relink original** to locate it. Import changed footage as a new project.
- BANCUT uses the filename as the project title and detects the speech language automatically. You can change either in **Settings** after analysis. Re-run analysis to apply a new language.
- The progress bar names the current stage, including audio extraction and transcription. The estimated time remaining appears to the left of **Pause** when available. The percentage stays to the right of **Cancel**.
- **Clean export** keeps the original video stream. Choose **Auto**, **MP4**, **MOV** or **WebM** under **Format**. The format must support the source codec. The temporary audio mix is removed after quality checks. Captions and reports remain available.

Existing projects and saved exports stay as they are. Finish any paused file copies in v0.5.0 before switching, or import the original again in v0.6.1.

### Working with long recordings

- In **Transcript** or **Captions**, search all cues, enter a time, or focus the list and use arrows, Home, End and Enter to jump to a cue. Caption copy and download include every cue in the selected format, even during search.
- The queue shows position and stage estimates when available. Closing the desktop app pauses active analysis at a safe boundary and stops active exports and preview creation. Waiting jobs resume on restart. Restart cancelled exports manually.
- **Delete export files** removes one entry and its internal files. Save As videos and linked originals stay on disk. **Clear Cache** deletes all projects and incomplete transfers but keeps downloaded models. Free-space estimates cannot predict every encoder or drive limit.
- Re-run automatic analysis to check for missed language changes at the ends of speech sections. Older automatic checkpoints may restart. Recognition can still miss or mistime words. Review the transcript and correct it before export.
- After export, review any warnings. The click check now gives the timestamp of the largest sample jump near a mute. Listen there and compare it with the original.

## Download v0.7.0

| System | Installer | Archive |
|---|---|---|
| Windows x64 | [EXE](https://github.com/TheDragon69/BANCUT/releases/download/v0.7.0/BANCUT-0.7.0-Windows-x64-Setup.exe) | [ZIP](https://github.com/TheDragon69/BANCUT/releases/download/v0.7.0/BANCUT-0.7.0-Windows-x64.zip) |
| Linux x64 | [DEB](https://github.com/TheDragon69/BANCUT/releases/download/v0.7.0/bancut_0.7.0-1_amd64.deb) | [tar.gz](https://github.com/TheDragon69/BANCUT/releases/download/v0.7.0/BANCUT-0.7.0-Linux.tar.gz) · [ZIP](https://github.com/TheDragon69/BANCUT/releases/download/v0.7.0/BANCUT-0.7.0-Linux.zip) |
| Linux ARM64 | [DEB](https://github.com/TheDragon69/BANCUT/releases/download/v0.7.0/bancut_0.7.0-1_arm64.deb) | [tar.gz](https://github.com/TheDragon69/BANCUT/releases/download/v0.7.0/BANCUT-0.7.0-Linux-arm64.tar.gz) · [ZIP](https://github.com/TheDragon69/BANCUT/releases/download/v0.7.0/BANCUT-0.7.0-Linux-arm64.zip) |

**First launch requires internet access.** The launcher sets up Python and its dependencies. The first transcription downloads the speech model. The Windows installer is unsigned. Your operating system may warn you or block installation.

### Windows

- **Installer.** Run `BANCUT-0.7.0-Windows-x64-Setup.exe`, then open **BANCUT** from Start.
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
sudo apt install "./bancut_0.7.0-1_$(dpkg --print-architecture).deb"
```

The desktop launch check runs on x64. ARM64 packages are cross-compiled and checked for matching contents. Native ARM64 startup remains untested.

### Upgrading and closing the app

Wait for imports and exports to finish, close the studio window and back up the data directory before installing the update. When upgrading from the browser version, stop the old server with Ctrl+C in its terminal. If you extract the Windows ZIP into a new folder, set `BANCUT_DATA_DIR` to your previous `data` directory before launching to reopen your library.

Closing the window stops the local service. It uses the first free loopback port from 8000 through 8009.

## Clean your first video

1. **Import video.** Drop a video with sound or open the file picker. Analysis starts automatically. **EN / RU** changes the interface language.
2. **Review the Timeline.** Drag the waveform, use the arrow keys with the waveform focused, or jump between detections. The player plays the original audio. Use **Transcript** to import corrected SRT, WebVTT or timed JSON if needed. TXT files require supported timecodes. Review the cleaned text in **Captions**.
3. **Check Clean export.** Gradual mute applies automatically. Resolve preflight errors and check warnings. When copying video, choose a container that supports the original codec. MP4 works for H.264.
4. **Select Export clean video…** and choose a destination. Save queues the render. Cancel leaves the queue unchanged. Keep BANCUT running and check the exported video and quality report before sharing.

Gradual mute fades each detected word to silence in the middle and removes it from captions. Word edges may remain recognizable. Listen closely where speech overlaps or music plays.

### Long recordings

**Playback.** Keep the drive with the original connected. Checking a large file can take time even when it opens immediately. During playback, a loading message indicates buffering. Use **Retry** if the player reports an error.

Turn the mouse wheel over the waveform to zoom, or use **+** and **−**. Click a group to zoom in, then click a marker to seek. Scroll with Shift + wheel or the lower slider. **Fit all** restores the overview. **Follow playhead** keeps playback in view.

Use **Pause** during analysis and wait for the paused status before closing. **Resume analysis** reuses compatible completed sections after a pause or interruption. If no checkpoint exists, choose **Re-run analysis**. **Cancel** clears unfinished transcription progress. These controls take effect at a processing boundary, which may take a full section. Restart interrupted exports from the beginning.

**Older projects.** Run analysis again before exporting an older automatic transcript. This realigns speech and mutes with the video clock and generates waveform detail. Uploaded corrections keep their own timestamps. Review old edits. Bleeps and speech replacements become mutes, manual inserts are inactive, and completed exports remain unchanged. Back up the library before switching if you need the old settings.

Transcription runs in ten-minute sections. Linking an original has no upload size limit. API copies in source builds after v0.6.1 default to 64 GiB per video. Set `BANCUT_MAX_UPLOAD_MB` in MiB before launch to change this limit, or `0` to disable it. Transcripts are limited to 20 MiB each. The default queue limit is 32 running and pending jobs (`BANCUT_MAX_JOBS`).

For six hours with gradual mute, allow about 5 GB for analysis and the temporary mix, plus space for the exported video. With the v0.5.0 defaults, allow for a project copy and about 9 GB of analysis and audio files. Use drives that support files over 4 GiB. Check the marked words before sharing.

## Files and privacy

Wait for active tasks to finish before deleting a project or clearing the cache. Both actions ask for confirmation.

In the **Attention** dialog, choose **OK** to proceed. **Cancel** has focus by default. Choose it or press **Esc** to keep everything.

- **Clear Cache** permanently deletes **all projects**, including those hidden by search, and clears cached analysis data. Downloaded models and linked originals stay on disk. This removes imported copies, transcripts, internal renders, reports and job history.
- The trash button beside a project deletes its files, job history and cache entries. Shared entries stay until the last project using them is deleted. Some older cache entries lack ownership information and may need to be regenerated.
- The studio saves the video in your chosen folder. Deleting the project leaves that export intact. Back up any captions, audio and quality reports you need before deleting a project.
- Windows stores projects in `data/` beside the application. The Linux launcher uses `$XDG_DATA_HOME/bancut/data` or `~/.local/share/bancut/data`. Set `BANCUT_DATA_DIR` before launch to choose another location.
- Speech recognition runs locally. BANCUT no longer synthesizes speech or sends replacement text to online voices.
- Use media you have permission to edit. Keep the studio on localhost. Use a private folder for the app, library and backups. These files are unencrypted. Never share a used portable folder. Check logs, captions and reports for personal information before sending them.

**Security changes in source builds after v0.6.1.** The published v0.6.1 downloads lack session protection and can keep source tags in exported video. Close older versions when idle and inspect exports before sharing. The changes below require the updated source. No library migration is needed.

- The desktop window starts a private session automatically. The local service rejects requests from other web origins. Keep other users and untrusted software out of your operating system account.
- The launchers restrict default storage permissions and disable Hugging Face Hub telemetry. Check the permissions of existing folders and any storage location you choose yourself. Setup verifies Python package hashes and pins the default speech model revision. Downloads still need internet access.
- FFmpeg opens media with network protocols disabled. Keep your media tools updated and use trusted files. New video exports omit source container and stream tags, including location and author, and drop chapters. Review the picture, sound, subtitles and any embedded information separately. Originals and existing exports stay unchanged.

### GPU transcription and rendering

After current jobs finish, restart BANCUT. BANCUT tries NVIDIA CUDA for speech recognition and falls back to CPU if unavailable. On Windows, the launcher installs cuBLAS in its private environment when it detects a CUDA device. For manual Windows setup, run `python -m pip install --require-hashes -r scripts/requirements-cuda.txt` in the same environment. On Linux, make the [GPU libraries](https://github.com/SYSTRAN/faster-whisper#gpu) available before starting Python.

Changing the device keeps existing transcripts. Audio extraction, text filtering, caption formatting and mixing still use the CPU. Set `BANCUT_WHISPER_DEVICE` before launch to `cpu` to skip GPU setup or `cuda` to require CUDA. The default is `auto`.

The studio preserves the original video stream. [API clients](https://github.com/TheDragon69/BANCUT/blob/main/MASTER.md#rendering-performance) can request H.264 conversion with NVENC.

Identical imports can share recognition and waveform results. The library loads project summaries and fetches detailed quality reports when you open them.

## Run from source

**Windows x64.** Double-click [BANCUT.exe](BANCUT.exe) in the writable checkout. Keep the whole folder together. The unsigned launcher runs setup in the background and opens the studio using Microsoft Edge WebView2 Runtime. First setup and model downloads need internet access. Check `.bancut/desktop.log` if startup fails. To rebuild the launcher, run `powershell -NoProfile -ExecutionPolicy Bypass -File scripts/build-windows.ps1` from the repository root.

**Linux.** Install the [archive dependencies](#linux), then run this command from the repository root in an Ubuntu 24.04 desktop session.

```sh
bash scripts/start-linux.sh
```

Close the window to stop the local service. Wait for imports and exports to finish first. Stop any previous server before opening the same library. Desktop language preferences are separate from the browser. Playback depends on the system codecs.

**Local API for source builds after v0.6.1.** Use Python 3.12, Tkinter and FFmpeg 6+ with ffprobe on PATH. In a virtual environment run `python -m pip install --require-hashes -r requirements.txt`. Generate a fresh token in the same terminal before starting the API.

- PowerShell — `$env:BANCUT_API_TOKEN = python -c "import secrets; print(secrets.token_hex(32))"`
- Bash — `export BANCUT_API_TOKEN="$(python -c 'import secrets; print(secrets.token_hex(32))')"`

Run `python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --no-proxy-headers`. Read the token from the environment in your client and send `Authorization: Bearer <token>` on every API request, including `GET /api/openapi.json`. Keep it out of URLs, logs and Git. The desktop launcher handles authentication on its own. See [render variants](https://github.com/TheDragon69/BANCUT/blob/main/MASTER.md#render-contract).

### Try a sample

```sh
python scripts/make_demo_clip.py --out demo.mp4 --srt demo.srt
```

Select `demo.mp4`, then upload `demo.srt` under **Transcript**. The synthetic video uses test audio. The accompanying bilingual subtitles supply four detections across three cues.

### Development

**For maintainers using the Windows source checkout.** `Publish.bat` reads the owner’s version and bilingual changes from `info.md`. Run `Publish.bat --check` to preview. Double-clicking it pushes the release commit and starts [GitHub packaging and publication](https://github.com/TheDragon69/BANCUT/blob/main/MASTER.md#publishing-a-github-release). This tool is separate from the desktop downloads.

The publisher requires the owner’s GitHub noreply identity, checks the public file list in `scripts/release-files.txt` and scans for private paths, email addresses and common credentials. Review each diff yourself. Everything committed, including comments in `info.md` and the handbook, becomes public on push. Future app packages exclude the handbook and publisher.

The built interface is included in `web/dist`. To rebuild with Node.js 20.19+ or 22.12+, run `npm ci` and `npm run build` in `web/`. From the repository root, run `python -m pytest -q` for the test suite or `python scripts/smoke.py` for a three-variant render check.

See [configuration](https://github.com/TheDragon69/BANCUT/blob/main/MASTER.md#configuration), [API routes](https://github.com/TheDragon69/BANCUT/blob/main/MASTER.md#api-overview), [verification results](https://github.com/TheDragon69/BANCUT/blob/main/MASTER.md#verification), [roadmap](https://github.com/TheDragon69/BANCUT/blob/main/MASTER.md#roadmap) and [change history](https://github.com/TheDragon69/BANCUT/blob/main/MASTER.md#change-history).
