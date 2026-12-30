# BANCUT

**English** · [Русский](README.ru.md) · [Downloads](https://github.com/TheDragon69/BANCUT/releases/tag/v0.1.1) · [Project handbook](MASTER.md)

BANCUT is a local video editor that detects profanity in Russian and English speech. It opens in your browser, transcribes a video and marks words on a timeline. By default, it fades those words to silence and removes them from the exported subtitles.

You get one video and separate SRT and WebVTT subtitles. FFmpeg copies the picture without re-encoding it. BANCUT adds no watermark or overlays. Graphics already in the video stay visible.

## Download v0.1.1

| System | Installer | Archive |
|---|---|---|
| Windows x64 | [EXE](https://github.com/TheDragon69/BANCUT/releases/download/v0.1.1/BANCUT-0.1.1-Windows-x64-Setup.exe) | [ZIP](https://github.com/TheDragon69/BANCUT/releases/download/v0.1.1/BANCUT-0.1.1-Windows-x64.zip) |
| Linux | [DEB](https://github.com/TheDragon69/BANCUT/releases/download/v0.1.1/bancut_0.1.1_all.deb) | [tar.gz](https://github.com/TheDragon69/BANCUT/releases/download/v0.1.1/BANCUT-0.1.1-Linux.tar.gz) · [ZIP](https://github.com/TheDragon69/BANCUT/releases/download/v0.1.1/BANCUT-0.1.1-Linux.zip) |
| macOS | [PKG](https://github.com/TheDragon69/BANCUT/releases/download/v0.1.1/BANCUT-0.1.1-macOS.pkg) | [ZIP](https://github.com/TheDragon69/BANCUT/releases/download/v0.1.1/BANCUT-0.1.1-macOS.zip) |

**First launch requires internet access.** The launcher sets up Python and its dependencies. The first transcription downloads the speech model. Windows and macOS installers are unsigned, and the Mac package is not notarized. Your operating system may warn you or block installation. Intel Mac compatibility is unverified.

### Windows

Run the EXE and open **BANCUT** from Start. For the ZIP, extract the full folder to a writable location and double-click **BANCUT.bat**. Keep `scripts` and `web/dist` beside it. The launcher installs missing uv and FFmpeg tools under `.bancut/` and uses Python 3.12.

### Linux

On Ubuntu 24.04 or a compatible system, open a terminal in the folder containing the DEB and run the following commands.

```sh
sudo apt install ./bancut_0.1.1_all.deb
bancut
```

For the tar.gz or ZIP, install Bash, curl, unzip, CA certificates, libgomp, X11 libraries and FFmpeg 6+ with ffprobe. Extract the archive and open a terminal in its `BANCUT` folder. Run `sh install.sh`, then `~/.local/bin/bancut`. To launch directly from that folder, use `bash BANCUT.command`.

### macOS

Install FFmpeg 6+ with ffprobe, for example with `brew install ffmpeg` if you use Homebrew. Run the PKG and open `/Applications/BANCUT/BANCUT.command`. For the ZIP, extract it and open `BANCUT.command` inside the folder.

### Start and stop the studio

Keep the terminal open. If the browser does not open automatically, visit the address printed there. The launcher uses the first available local port from 8000 through 8009. Press **Ctrl+C** in the terminal to stop the server after your jobs finish.

## Clean your first video

1. **Choose a video with sound.** Set an optional title and speech language before selecting the file. Analysis starts automatically. The **EN / RU** switch changes the interface only. Your browser remembers the choice.
2. **Check the marked times.** Click a marker to hear the original audio. In **Transcript**, upload corrected SRT, WebVTT or timed JSON if needed. A TXT file must contain supported timecodes. Review the cleaned text in **Captions**.
3. **Choose how to handle words** in **Settings → Audio cleanup**. Save the setting. Older projects can still have a different default.
4. **Review Preflight.** Resolve blocking issues and choose **Auto**, MP4, MOV or WebM. The container has to support the original video codec. For H.264, try MP4.
5. **Select Render to…** and choose the folder and filename in the desktop dialog. Save starts the job. Cancel leaves the queue unchanged. Keep BANCUT running until it finishes, then check the quality report and play the exported file.

| Audio cleanup | Soundtrack | Subtitles |
|---|---|---|
| Gradual mute (default) | Each word fades to silence in the middle. Its edges can still be audible. | Word removed |
| Bleep | A tone covers the interval. | `[bleep]` |
| Substitute | A synthesized voice speaks a replacement. | Replacement text |

Detection depends on transcription accuracy, timing and vocabulary. Listen to the result, especially with background music or overlapping voices. If the edges of a muted word are recognizable, try **Bleep**.

### Long recordings

Restart BANCUT after upgrading to v0.1.1 and refresh the studio. Select the downloaded MP4 as usual. The studio saves one project copy and transcribes in ten-minute sections. Version 0.1.1 removes the default 4 GiB upload cap. If you set `BANCUT_MAX_UPLOAD_MB`, set it to `0` before launch to disable that limit.

For six hours with gradual mute, allow space for the project copy plus about 9 GB for analysis and audio files, and room for the exported video at the destination. Use drives that support files over 4 GiB. Check the marked words before sharing.

## Files and privacy

- The studio saves the video in your chosen folder. Deleting the project leaves that export intact. Back up any captions, audio and quality reports you need before deleting a project.
- Default project data lives in `data/` for Windows and source checkouts, `~/.local/share/bancut/data` for Linux packages (unless `XDG_DATA_HOME` is set), and `~/Library/Application Support/BANCUT/data` for Mac packages. Set `BANCUT_DATA_DIR` before launch to change it.
- Speech recognition runs locally. Edge voices send replacement text to an online service. Automatic voice selection can use Edge. Windows SAPI voices work locally when installed. The placeholder produces test tones. Voices marked as requiring consent need a valid record.
- Use media you have permission to edit. Keep the studio on localhost. It has no user authentication.

## Run from source

Use a local desktop, Python 3.12 with Tkinter for the Save As dialog, and FFmpeg 6+ with ffprobe on `PATH`. On Windows x64, you can use [BANCUT.bat](BANCUT.bat). For manual setup, run the following from the repository root in an activated virtual environment.

```sh
python -m pip install -r requirements.txt
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Open the [studio](http://127.0.0.1:8000/) or [interactive API](http://127.0.0.1:8000/docs). The studio exports final clean videos. Scripts can also request `edited` or `adult` variants through the [render API](MASTER.md#render-contract).

### Try a sample

```sh
python scripts/make_demo_clip.py --out demo.mp4 --srt demo.srt
```

Select `demo.mp4`, then upload `demo.srt` under **Transcript**. The synthetic video uses test audio. The accompanying bilingual subtitles supply four detections across three cues.

### Development

The built interface is included in `web/dist`. To rebuild with Node.js 20.19+ or 22.12+, run `npm ci` and `npm run build` in `web/`. From the repository root, run `python -m pytest -q` for the test suite or `python scripts/smoke.py` for a three-variant render check.

See [configuration](MASTER.md#configuration), [API routes](MASTER.md#api-overview), [verification results](MASTER.md#verification), [roadmap](MASTER.md#roadmap) and [change history](MASTER.md#change-history).
