# BANCUT project handbook

[English guide](README.md) · [Руководство на русском](README.ru.md) · [Release v0.3.0](https://github.com/TheDragon69/BANCUT/releases/tag/v0.3.0)

**Reviewed 2026-12-31** for v0.3.0. The v0.2.0 baseline includes the redesigned studio, faster subtitle import, CUDA transcription and optional NVENC export. This is the single record of product decisions, implementation status, engineering reference, measurements, roadmap and change history.

[Current scope](#current-scope) · [Publishing](#publishing-a-github-release) · [Pipeline](#pipeline) · [Render contract](#render-contract) · [Configuration](#configuration) · [API](#api-overview) · [Source map](#project-layout) · [Verification](#verification) · [Roadmap](#roadmap) · [History](#change-history)

## Current scope

BANCUT is a local video editor. Version 0.3.0 opens a desktop window. Published v0.2.1 packages still open a browser. It identifies Russian and English profanity in a video, edits the soundtrack at detected times and produces a video plus separate captions and quality reports. The studio offers one final clean export. The API also supports existing editing and original-audio workflows.

| Area | Shipped | Boundary |
|---|---|---|
| Import | Video upload, automatic local transcription, corrected transcript upload | Requires both audio and video. No live input. |
| Review | Source player, waveform, clickable time markers, transcript, caption preview, settings and preflight | The player plays the original. Detailed edits and manual slots are API features. |
| Cleanup | Per-word gradual mute, bleep or synthesized substitution | Recognition and timestamps can be wrong. Muted edges can remain recognizable. |
| Delivery | Local Save As, render history, audio files, SRT/VTT, JSON and Markdown QC | By default the selected container must support the copied video codec. v0.2.0 also offers H.264 NVENC for MP4/MOV. |
| Runtime | FastAPI, SQLite, local files, a thread pool and a React/TypeScript interface | Single machine, no accounts or distributed job recovery. Keep the service on loopback. |
| Distribution | Windows x64 EXE and ZIP, Linux DEB, tar.gz and ZIP | Online setup. The Windows installer is unsigned. No macOS package for v0.3.0. |

### Desktop launch (v0.3.0)

Windows x64 uses [BANCUT.exe](BANCUT.exe), a console-free WinForms launcher built from [Launcher.cs](packaging/Launcher.cs) with [build-windows.ps1](scripts/build-windows.ps1). Keep the executable in the writable application folder. It shows setup progress, runs the existing PowerShell dependency checks in the background and records diagnostics in `.bancut/desktop.log`. The ZIP includes the executable and the installer points Start at it. WebView2 Runtime is required. The executable is unsigned and first setup still requires internet.

Linux x64 and ARM64 each have a shared application directory for ZIP, tar.gz and DEB. Keep the extensionless [ELF launcher](packaging/linux.c) named `BANCUT` beside `app/`, `web/dist/`, `scripts/`, `requirements.txt` and the guides. It resolves its own directory, starts `scripts/linux_window.py` with system Python, shows setup progress and invokes `scripts/start-linux.sh` internally. The DEB installs the same tree under `/opt/BANCUT`, links `/usr/bin/bancut` to the executable and registers a [desktop entry](packaging/bancut.desktop). The archives need system dependencies installed separately. Native binaries require architecture-specific DEBs. See the [desktop entry specification](https://specifications.freedesktop.org/desktop-entry/latest/recognized-keys.html) and [Debian architecture fields](https://www.debian.org/doc/debian-policy/ch-controlfields.html#architecture). The [Linux setup commands](README.md#linux) install GTK, WebKitGTK 4.1 and GStreamer dependencies. A separate environment based on system Python exposes the distribution's GTK bindings while the API keeps its managed Python 3.12 environment. The Linux window runs as a child process.

Both use pywebview with downloads enabled, loading the bundled React studio after Uvicorn starts on a free loopback port from 8000 through 8009. One desktop process locks each data directory. Close older browser servers manually before switching. Window closure stops the API and waits for submitted jobs before releasing the lock. Wait for transfers and jobs before closing. Desktop preferences live under the data directory in `desktop/` and can vary by port. Existing projects and cache paths are unchanged. The local API still has no authentication.

### Release baseline

The [v0.2.0 tag](https://github.com/TheDragon69/BANCUT/tree/v0.2.0) includes the installer sources and the GitHub Actions packaging workflow. The Windows and Linux packages use the committed `web/dist` and fetch Python dependencies at setup.

- Windows installs per user or runs from a writable extracted directory. The launcher can fetch uv, Python 3.12 and FFmpeg. State defaults to `data/` alongside the launcher.
- Linux installs the DEB under `/opt/BANCUT` with a `bancut` command. The portable launcher needs no separate installer. Data defaults to `$XDG_DATA_HOME/bancut/data` or `~/.local/share/bancut/data`.
- Linux launchers require FFmpeg and ffprobe and use a per-user Python environment.

## Publishing a GitHub release

### Permanent language and encoding rules

Every commit, including a merge, revert, hotfix or documentation change, must have Russian and English on the same first line. Separate the translations with ` / `. Translate any body as well. Use UTF-8 without a BOM. Never pipe a localized message through a shell with an unknown code page. In PowerShell, save text using `[IO.File]::WriteAllText($path, $text, [Text.UTF8Encoding]::new($false))`. Use a UTF-8 editor or a file for release notes. Read the stored text back from GitHub after each push and after publication.

Каждый коммит должен содержать русский и английский текст в первой строке. Если есть описание, переведите его на оба языка. Сохраняйте сообщения, название и описание релиза в UTF-8 без BOM. После отправки проверьте текст на GitHub.

### Release page format

Follow [v0.2.0](https://github.com/TheDragon69/BANCUT/releases/tag/v0.2.0). The title is exactly `BANCUT X.Y.Z`. The tag keeps its `v` prefix. Start with `## Что нового в BANCUT X.Y.Z`, then use `## What’s new` for the English section. Give each section the same short feature bullets and upgrade guidance. End with exactly one line linking the Russian and English manuals, in that order. Use the tag for a new release if it contains both current guides. If they were corrected later, use the full commit SHA containing the revised guides.

```text
[Русская инструкция](https://github.com/TheDragon69/BANCUT/blob/REF/README.ru.md) | [English guide](https://github.com/TheDragon69/BANCUT/blob/REF/README.md)
```

Replace both occurrences of REF. Verify both files at that revision. Keep generated notes, comparison links and build links out of the footer.

### 1. Prepare the version

Use a clean checkout, Git, GitHub CLI with repository and Actions access, Python 3.12 with the project dependencies, FFmpeg and supported Node.js. Examples below use Bash in the repository root. Set `version` to the intended new version. Run commands in order and stop on any error or unexpected output. Keep the existing repository visibility.

```bash
repo=TheDragon69/BANCUT
version=0.3.1  # example only
tag="v$version"
work=$(mktemp -d)
gh auth status
git remote -v
git fetch origin --tags
git switch main
git pull --ff-only origin main
git status --short
git tag --list "$tag"
gh release list --repo "$repo" --limit 30
```

Check for an existing tag, draft or release before creating a new one. Preserve published tags. Update all version locations together.

- Set `app/__init__.py`, `web/package.json` and the two project version fields in `web/package-lock.json`. From `web/`, `npm version "$version" --no-git-tag-version` updates the npm files.
- Update `AppVersion` and `OutputBaseFilename` in `packaging/setup.iss`. In `.github/workflows/packages.yml` update the tag trigger, Windows ZIP filename and installed version assertion. [Linux packaging](packaging/build-linux.sh) reads the Python version. Start Debian revisions at `-1` for each upstream version and increment for subsequent Debian packaging changes.
- Update this handbook, both guides, the download table, commands, migration notes and limitations. Prepare bilingual release notes in `$work/notes.md`, Russian first and English second. Include changes, installation, first-run downloads, upgrade steps, checks and known limits. Keep draft URLs out of public announcements until the release is live.

### 2. Check, commit and build

```bash
(cd web && npm ci && npm run build)
python -m pytest -q
python scripts/smoke.py
bash -n scripts/start-linux.sh
bash -n packaging/build-linux.sh
git diff --check
git status --short
```

On Windows rebuild the tracked `BANCUT.exe` with `powershell -NoProfile -ExecutionPolicy Bypass -File scripts/build-windows.ps1` if its source or icon changed. Review and stage only release files with `git add`, including new and removed files under `web/dist`. Exclude credentials, local environments, media, model caches, data and build output. Check both guides against actual CLI commands, anchors and expected package names.

```bash
git diff --cached --stat
git diff --cached --check
printf 'Выпуск BANCUT %s / Release BANCUT %s\n' "$version" "$version" > "$work/commit.txt"
git commit -F "$work/commit.txt"
sha=$(git rev-parse HEAD)
git push origin main
gh api "repos/$repo/commits/$sha" --jq .commit.message
gh workflow run packages.yml --repo "$repo" --ref main
gh run list --repo "$repo" --workflow packages.yml --commit "$sha" --event workflow_dispatch
```

Set `run` to the displayed run ID for this commit. Check both platforms. Fix failures in a bilingual commit and repeat from verification. The workflow builds artifacts only. Pushing the configured version tag also starts a build. Use one verified run for all uploaded files.

```bash
gh run watch "$run" --repo "$repo" --exit-status
test "$(gh run view "$run" --repo "$repo" --json headSha --jq .headSha)" = "$sha"
gh run download "$run" --repo "$repo" --dir "$work/artifacts"
mkdir "$work/files"
find "$work/artifacts" -type f -exec cp {} "$work/files/" \;
(cd "$work/files" && sha256sum * > "$work/SHA256SUMS")
cat "$work/SHA256SUMS"
```

Expect eight files under the current scheme. Windows has `BANCUT-V-Windows-x64-Setup.exe` and `BANCUT-V-Windows-x64.zip`. Linux has `BANCUT-V-Linux` and `BANCUT-V-Linux-arm64` with both `.zip` and `.tar.gz` extensions, plus `bancut_V-1_amd64.deb` and `bancut_V-1_arm64.deb`. Substitute the version for V. Inspect the Windows ZIP for the GUI launcher, scripts, backend and compiled UI. Check CI for installer launch and shutdown, desktop entry validation, architecture, executable permissions and byte comparisons of each extracted Linux tree against its DEB. Test imports and exports on target hardware when relevant. Report untested hardware and QC warnings explicitly.

### 3. Tag, upload and verify

Confirm the candidate still matches `origin/main` and that the version is unused. Use a bilingual tag message and the version-only title below. The following commands use GitHub CLI [release creation](https://cli.github.com/manual/gh_release_create) and [release editing](https://cli.github.com/manual/gh_release_edit).

```bash
git fetch origin
test "$(git rev-parse origin/main)" = "$sha"
git tag -a "$tag" "$sha" -F "$work/commit.txt"
git push origin "refs/tags/$tag"
title="BANCUT $version"
gh release create "$tag" "$work/files/"* --repo "$repo" --verify-tag --draft --title "$title" --notes-file "$work/notes.md"
rid=$(gh api "repos/$repo/releases?per_page=100" --jq ".[] | select(.tag_name == \"$tag\" and .draft) | .id")
test -n "$rid"
gh api "repos/$repo/releases/$rid" --jq '{name,body,draft,assets: [.assets[].name]}'
```

Inspect the draft in GitHub. Verify the two languages and compare all asset names and SHA-256 values with the local manifest. The following function uses GitHub's release API. If a digest is missing, download the asset to a separate directory and hash it before continuing.

```bash
verify_assets() {
  gh api "repos/$repo/releases/$rid" --jq '.assets[] | [.digest, .name] | @tsv' > "$work/remote.tsv" || return 1
  sed -e 's/^sha256://' -e 's/\t/  /' "$work/remote.tsv" | LC_ALL=C sort > "$work/remote.txt"
  LC_ALL=C sort "$work/SHA256SUMS" > "$work/local.txt"
  diff -u "$work/local.txt" "$work/remote.txt"
}
verify_assets
```

Publish only after the comparison passes and the draft text is correct.

```bash
gh release edit "$tag" --repo "$repo" --draft=false --latest
verify_assets
gh release view "$tag" --repo "$repo" --json name,body,url,isDraft,isPrerelease
gh api "repos/$repo/releases/latest" --jq .tag_name
gh api "repos/$repo/releases/$rid" --jq '.assets[].browser_download_url'
```

Compare every download URL with both guides. Confirm the tag points to the tested commit. Record the run link, actual checks, limitations, migration requirements and publication date here. Commit any documentation follow-up in both languages and verify it on GitHub.

### Corrections to published releases

Fix text in place with `gh release edit "$tag" --repo "$repo" --title "$title" --notes-file "$work/notes.md"` and verify the result. Prefer a new patch release for program changes. For an explicitly requested package correction on a mutable release, preserve copies of affected originals, upload replacements under temporary names, verify digests, rename the originals for rollback and switch the replacements to their final names. Confirm every URL, digest and unmodified asset before retiring superseded uploads. Record the exact packaging commit and run in this handbook. Never move a published tag or rewrite shared history to change a message. For immutable releases issue a new version.

## Pipeline

1. **Import.** The server validates file size and extension, probes streams with ffprobe and stores a project copy. Accepted video extensions are `.mp4`, `.mov`, `.m4v`, `.webm`, `.mkv`, `.avi`, `.ts`, `.flv`, `.wmv` and `.mpg`/`.mpeg`. Codec support still depends on FFmpeg and the embedded player.
2. **Transcribe.** Extract 16 kHz mono audio. Use an uploaded transcript or run faster-whisper with voice activity detection, word timestamps and beam size 5. Speech language accepts `auto`, `ru` or `en`. The studio remembers the interface language separately. SRT, WebVTT and timed JSON cues, segments or words are supported. A `.txt` file needs recognizable timed content. Cue-only input yields estimated word times.
3. **Detect and plan.** English and Russian lexicons, Russian morphology via pymorphy3, phrase and homograph rules yield detections with confidence, severity and reasons. The planner groups detections into timed slots, reconstructs clean text and ranks starter phrases by fit and intensity. Reanalysis can carry matching decisions forward. Changing the project cleanup default updates nonmanual slots still using the previous default.
4. **Review.** Selecting a marker seeks to the source. Uploading a corrected transcript reruns analysis. Preflight evaluates metadata, analysis coverage, timing, captions, replacement text, provider availability and consent as applicable. A failure blocks the affected variant. Warnings remain visible. Rendering needs no separate approval.
5. **Render.** Resolve the variant, encoder, container and optional local destination before queueing. Synthesize only the required spans, assemble the audio, copy or encode the first video stream excluding cover art, generate captions and reports, and publish the selected video. No overlay or watermark is added. Existing graphics stay in the picture.

### Studio workflow

The English and Russian source UI uses a neutral dark workspace with a compact toolbar. The video, waveform and clean export settings share the Timeline view so the default workflow goes from import through automatic analysis to **Export clean video…** and the native Save As dialog. The v0.1.1 packages still use **Render to…**.

- The library accepts a single dropped or selected video. Import settings apply before selection. Recent projects can be searched locally by title. Visible rows request a muted preview from the source URL and fall back to a video icon when the browser cannot decode it. System groups the service version, provider, ASR and cache details.
- **v0.2.1.** The library is the only landing view. The top-level Projects and Voices tabs are gone. The editor has a back arrow. Voice and consent APIs remain available. Each project row has a delete action in addition to Settings. Both use confirmation and remove the project directory, job history and database record. Locked files can cause partial cleanup. The record stays available for retry on file errors.
- **Clear Cache** confirms permanent deletion of every project, including rows filtered out by search. It removes the complete project and cache directories, recreates empty storage, resets cache counters and clears both project and job tables. External originals and exports, installed models, voices and consent records remain. The new route prevents a stale source-only confirmation from triggering full deletion.
- The player uses a single transport, numbered detections, previous and next detection controls, playback speed and a draggable waveform. Arrow keys move the focused waveform by 250 ms. Each displayed column retains the maximum peak of its samples. Changing project tabs pauses the source and retains the playhead, encoder and format while the project stays open. Closely spaced markers can overlap.
- **Clean export → Audio cleanup** saves the project default immediately through the existing PATCH route. The Settings form still requires Save. The export action waits for the update, analysis and clean preflight. Preflight details and export history remain accessible below the options. Playback is always the source, so listen to the saved video to verify the result.
- The redesign keeps the existing React stack and API. Icons and import artwork are local SVG. Source colors and shared sizes live in `web/tokens/studio.json`, with compiled variables in `web/src/tokens.css`. Keep both synchronized when changing tokens. Rebuild `web/dist` after frontend changes.

### GPU transcription

The Windows launcher checks CTranslate2 for CUDA devices before installing the optional `nvidia-cublas-cu12` wheel into its private environment. CPU mode skips this setup. Manual installs need compatible [NVIDIA libraries](https://github.com/SYSTRAN/faster-whisper#gpu). Windows loads the environment's cuBLAS DLL without modifying system PATH. The processor still handles extraction, voice activity detection, text rules, caption formatting and mixing. Planning and caption rewriting use a time index to limit searches while preserving overlap rules and input order.

Transcription and back-ASR share a lazy model per process. Automatic selection prefers CUDA with FP16 where supported, otherwise CTranslate2 chooses GPU precision. CPU uses INT8. If CUDA setup or inference fails with a recognized GPU error, automatic mode logs the error and switches to CPU until restart. A failed window is retried in full before any of its words are committed. Previously completed windows remain intact. Explicit `cuda` surfaces errors. The studio shows the device and section during recognition. New ASR results record successful devices in `transcript.devices` and `analysis.asr_devices`. A cache hit reuses the original transcript regardless of device. Older results have no recorded device.

### Jobs and storage

SQLite stores project and voice records, including consents. Project folders contain the source, transcript, fitted takes and render artifacts. The in-process worker pool reports progress through polling. Conflicting active jobs for one project return HTTP 409. Keep the server running until work completes.

**Performance changes in v0.2.0.** Both upload routes compute SHA-256 while saving the source. Projects missing a hash still get one on analysis. Per-key locks within the server share extraction, waveform, ASR and detection work across identical uploads. Waveform preparation runs alongside transcript resolution and caches peaks beside the analysis WAV. Imported JSON words use binary search against cumulative cue end times, preserving the first matching cue and 50 ms tolerance. The transcript route serves the stored JSON directly. The studio polls a known active job and fetches the complete project on completion.

**Long recordings (v0.1.1).** The studio streams the request directly to project storage to avoid a second full-size temporary file. Both import routes enforce explicit limits during transfer. The disk check covers the source copy only. Analysis reads waveform peaks one bucket at a time and runs ASR in ten-minute windows with up to two seconds of context on each side. Word midpoints determine window ownership and timestamps use the original timeline. Recognition can vary near boundaries. Loudness QC can run longer than five minutes. Six hours of gradual mute uses about 9 GB of PCM files including analysis and two render WAVs. Longer recordings can exceed the classic WAV size range at about 6 h 13 min per 48 kHz stereo PCM16 track.

Content keys allow reuse of audio, ASR results, detections and synthesized takes. ASR keys include the model and language hint. TTS keys include engine, voice, language, text, rate and style. Per-key locking and atomic WAV publication prevent duplicate work. The render pool can process up to four TTS slots concurrently. Cache stats and deletion of cached TTS takes are available via the API. Each new project records relative cache keys in `cache-files.txt` before audio, waveform, ASR, detection or TTS access, including hits and alternate synthesis rates. Single deletion removes entries unclaimed by other projects under a process lock. It only deletes cache files enumerated inside known cache directories. For legacy projects without a versioned manifest, BANCUT reconstructs current audio, waveform, ASR and detection references from remaining projects before reclaiming unclaimed keys. Legacy takes and historical results without recoverable ownership may need regeneration. External exports stay intact.

## Render contract

| Variant | Behavior | Files |
|---|---|---|
| `clean` | Studio default. Apply the clean action to detected slots. Ignore manual slots. Legacy `keep` decisions for detections and flagged substitutions fall back to mute. | Video, SRT, VTT, QC JSON/Markdown, original stem, mix and insert stem when present |
| `edited` | API per-slot actions include `keep`, `mute`, `bleep`, `substitute`, `dub` and `insert`. Supports manual edits. | Same file types as clean |
| `adult` | API compatibility name for unedited speech and original caption content. Copy compatible audio, otherwise re-encode as AAC or Opus and report it in QC. | Video, SRT, VTT and both QC reports |

New clean projects use gradual mute. Each detected word reaches 40% amplitude at its boundaries, falls to silence over the first quarter of its duration (at most 100 ms), then rises symmetrically. The outer transition lasts 25 ms. Adjacent words receive individual fades. Mute removes text, bleep writes `[bleep]`, and substitution writes the replacement. Empty cues are omitted. Only targeted intervals receive edits, but normalization and encoding affect the whole mix.

With video copy, `auto` chooses WebM for VP8, VP9 and AV1, otherwise MP4. MOV is also selectable. For example, H.264 cannot be copied to WebM. Consider MOV for ProRes or DNxHD. The clean and edited mix uses AAC for MP4/MOV and Opus for WebM. The default loudness target is −15 LUFS with a −1 dBTP maximum true peak.

### Rendering performance

The request and render record use `video_encoder`. The default `copy` skips video decoding and encoding, preserves quality and also applies to old records. Choose **GPU · H.264 (NVENC)** or send `"video_encoder": "h264_nvenc"` for hardware conversion on `clean` or `edited`. Auto selects MP4, MOV is supported, and WebM and the adult variant are rejected. This is independent of the Whisper device setting.

FFmpeg tests one frame before synthesis. For `yuv420p` it tries CUDA decoding with frames kept on the GPU. Software decoding plus NVENC is the fallback and handles other supported pixel formats. The encoder uses preset P4, HQ tuning, VBR with CQ 18 and timestamp passthrough. Conversion is lossy. Use copy for HDR, rotation metadata, interlacing or odd dimensions. The probe rejects these cases when detected. NVENC failure fails the job and leaves the chosen destination untouched. QC checks H.264 and original dimensions for NVENC, and the original stream signature for copy. Loudness scanning runs alongside probing and duration uses the same output probe.

The FFmpeg volume expression skips inactive groups of edits. Overlapping clean fades still use the quieter gain at millisecond resolution. Synthesis progress writes are coalesced and back-ASR reuses recognition for identical fitted audio in the same language within a render. Each span retains its own recall score calculation.

### Local destination

`POST /api/projects/{id}/render` defaults to `clean`, `final`, `auto` and project storage. The studio sets `choose_destination` to true. Only a local request for a final clean video can open the desktop Tkinter dialog. The browser cannot supply a path. Cancel returns 204 with no queued job. A project changed while the dialog is open can return 409.

The chosen file must have the expected extension and be outside project storage. FFmpeg writes a temporary sibling file. After QC generation the publisher checks that the original destination has not changed before replacement. The history record retains `export_filename` and `outputs.video` is null. Older or API project-stored videos can still be downloaded. A completed job can have QC warnings or failures. Inspect the report and listen before sharing.

### Voices and fitting

`auto` prefers installed Windows SAPI voices, then Edge, then a placeholder. Defaults can fall back across providers when a language is unavailable. Edge sends synthesis text to an online service. SAPI uses installed voices through PowerShell. The deterministic offline placeholder plays tones for testing and triggers a warning. A custom voice maps to an existing SAPI or Edge voice. BANCUT does not train or clone a voice.

Custom voice records default to `requires_consent=true`. Restricted voices need a valid signer, subject, scope and signing date. Evidence, notes and expiry are optional. Missing signing dates default to the current UTC date on creation. Future or expired records are invalid. Deleting a custom voice removes its consents. Built-ins cannot be deleted.

Synthesis starts at the nominal rate. Only a `too_long` first take triggers alternatives (+16% and +32% for final, +32% for draft). BANCUT ranks available takes by penalty and then rate, applies up to 1.10× pitch-preserving tempo and trims overflow. QC reports `natural`, `short`, `fitted` or `too_long`. A first take counts as fitting if it can fit within that tempo limit.

### Reading QC

Each render records `pass`, `warn` or `fail` overall, details per check, metrics and applicable per-span rows. Checks include consent, copied video characteristics (codec, width, height and frame rate), loudness, true peak, duration drift and captions. Edited audio also gets timing, first-take fit, provider and click checks. The unedited variant reports whether the audio stream was copied.

When available, back-ASR transcribes fitted speech and measures normalized word overlap with intended text. The check is skipped without synthesized speech or an available backend. Failures to run can yield warnings. This metric cannot establish that all profanity was caught or that speech sounds natural.

## Configuration

Set variables before starting the server. Matching `BANCUT_*` values override legacy `DUBCUT_*` settings read by `app/config.py`. Packaged launchers can override the source defaults listed here.

| Environment variable | Default | Meaning |
|---|---|---|
| `BANCUT_DATA_DIR` | `<repo>/data` | Root for `app.db`, per-project folders, and caches. Read at import time. |
| `BANCUT_FFMPEG` / `BANCUT_FFPROBE` | `ffmpeg` / `ffprobe` | Binary names or full paths. |
| `BANCUT_POWERSHELL` | `powershell` | PowerShell used for SAPI voice discovery/synthesis on Windows. |
| `BANCUT_MAX_UPLOAD_MB` | `0` (v0.1.1), `4096` (v0.1.0) | Maximum video size in MiB. Zero disables the cap in v0.1.1. |
| `BANCUT_WORKERS` | `2` | Worker threads for background analyze/render jobs. |
| `BANCUT_WHISPER_DEVICE` | `auto` (v0.2.0), `cpu` (v0.1.1) | v0.2.0 tries CUDA then CPU. Use `cpu` to skip GPU setup or `cuda` to require the GPU. Restart after changing. |
| `BANCUT_WHISPER_MODEL` | `small` | faster-whisper model name/size when ASR is installed. |
| `BANCUT_NO_BROWSER` | unset | Run the Python launcher without a window until Ctrl+C. The Windows EXE always requests a window. |

## API overview

Use `/docs` for interactive schemas and `/openapi.json` for the machine-readable specification. `{id}` below denotes a project ID unless the route refers to another resource. FastAPI validation errors return HTTP 422 with a list in `detail`. A blocked approval or preflight failure returns 422 with `detail.message` and an `errors` or `blocking` list.

| Method & path | Description |
|---|---|
| `GET /api/health` | Service version, Python/FFmpeg, provider status, ASR info, pipeline stages, cache stats, voices. |
| `DELETE /api/cache-and-projects` | v0.2.1. Delete all projects, internal files, jobs and caches. Returns 204 or 409 for busy storage, active jobs or incomplete cleanup. Browser deletion requests must be same-origin. |
| `GET /api/cache/stats`, `DELETE /api/cache/tts` | Cache counters / drop cached TTS takes. |
| `GET /api/projects`, `POST /api/projects` | List summaries / upload a video with optional transcript (`file`, optional `transcript`, `title`, `description`, `mode`, `language_hint`) → `201 {project, job}`. |
| `POST /api/projects/video` (v0.1.1) | Raw video body for clean projects. Query parameters are `filename`, optional `title` and `language_hint`. Returns `201 {project, job}`. |
| `GET/PATCH/DELETE /api/projects/{id}` | Fetch (with embedded preflight), update settings/metadata, delete (project, files, jobs and unshared cache). |
| `POST /api/projects/{id}/analyze` | Repeat analysis and retain matching review decisions → `{job}`. |
| `POST /api/projects/{id}/transcript` | Upload a replacement transcript (up to 20 MiB) and queue analysis → `{job, cues, words}`. |
| `GET /api/projects/{id}/transcript` | Parsed cues and words. |
| `GET /api/projects/{id}/waveform` | Cached waveform samples for the timeline. |
| `GET /api/projects/{id}/source` | Original source video. |
| `GET /api/projects/{id}/preflight` | Current preflight report (per-item status and per-variant readiness/blockers). |
| `PATCH /api/projects/{id}/slots/{slot_id}` | Edit actions, replacement text, dub text, voice, notes and approval. Manual slots also accept timing, text, context, severity and language. |
| `POST /api/projects/{id}/slots` | Add a non-overlapping manual slot → `201` updated project. |
| `DELETE /api/projects/{id}/slots/{slot_id}` | Delete a manual slot → updated project. |
| `POST /api/projects/{id}/approve` | `{approved, approved_by, note}` — optional legacy endpoint. Rendering does not depend on it. 422 lists every blocking plan issue. |
| `POST /api/projects/{id}/render` | `{variant, quality, container, choose_destination, ui_language}` → `202 {render, job}` after preflight gating. v0.2.0 also accepts optional `video_encoder` (see [rendering performance](#rendering-performance)). |
| `GET /api/jobs/{job_id}`, `GET /api/projects/{id}/jobs` | Job status and progress or the last 20 jobs for a project. |
| `GET /api/projects/{id}/renders/{render_id}` | Render record, outputs, QC report. |
| `GET /api/projects/{id}/renders/{render_id}/download/{kind}` | Download `video`, `srt`, `vtt`, `stem_original`, `stem_inserts`, `mix`, `qc_json`, or `qc_md`. |
| `GET /api/projects/{id}/captions?variant=edited\|clean\|adult` | Preview SRT/VTT captions for the current plan. |
| `GET/POST /api/voices`, `DELETE /api/voices/{voice_id}` | List voices (with availability & consent validity), create custom voice, delete custom voice. |
| `GET/POST /api/voices/{voice_id}/consents`, `GET /api/consents`, `DELETE /api/consents/{id}` | Manage consent records. |
| `GET /api/phrasebank` | Curated RU/EN candidate phrases with estimated syllables and review status. |

## Project layout

```text
app/
  main.py          FastAPI app: endpoints, render preflight, static UI mount
  schemas.py       Request models and validators
  models.py        Shared Pydantic domain models (Project, Slot, RenderRecord, QCReport, ...)
  db.py            SQLite persistence (projects, voices, consents) in BANCUT_DATA_DIR
  jobs.py          Thread-pool background jobs (analyze / render) with progress
  config.py        Paths, limits, allowed extensions, environment configuration
  ffmpeg.py        Probing, audio decode/extract, waveform, loudness/filter helpers
  analysis.py      Analysis pipeline: audio prep → transcript → detection → planning (with caches)
  transcripts.py   SRT/VTT/timed JSON parsing, word alignment helpers, SRT/VTT formatting
  asr.py           Local faster-whisper transcription
  profanity.py     RU/EN lexicon detection, pymorphy3 lemmatization, context rules
  destination.py   Local Save As dialog and video file publication
  planner.py       Detection grouping → slots, clean-text building, candidates, plan hash, approval
  textutil.py      Caption tidy-up, punctuation/syllable helpers
  preflight.py     Metadata/plan/timing/consent/provider/caption preflight per variant
  tts.py           Voice catalog, consent checks, providers (SAPI/Edge/placeholder), take cache, timing fit
  captions.py      Caption rewriting for variants
  render.py        Render pipeline: edits, filter graph, mix, video copy/NVENC, stems, QC
  lexicons/        profanity_en.json, profanity_ru.json, phrasebank.json, voices.json
  tts_sapi.ps1     Windows SAPI synthesis helper
scripts/           launch.py, window.py, start-windows.ps1, build-windows.ps1, demo and verification tools
tests/             pytest suite with isolated temp state
web/               React + TypeScript + Vite review UI (source in web/src, build in web/dist)
data/              Runtime state created on first use and ignored by Git
BANCUT.exe         Windows desktop launcher (v0.3.0)
```

## Verification

**v0.3.0 Linux packaging revision 1.** The current six Linux downloads come from [build 52896757973](https://github.com/TheDragon69/BANCUT/actions/runs/52896757973) at `e99e93f`. The two Windows downloads and v0.3.0 tag remain at `20ac3cb`. All eight GitHub SHA-256 digests and both guides’ download URLs matched. ZIP, tar.gz and DEB had identical 39-file trees per architecture. Ubuntu 24.04 x64 loaded the import control and shut down for each format under Xvfb. ARM64 was cross-compiled and inspected only.

**Original v0.3.0 release checks.** [GitHub Actions](https://github.com/TheDragon69/BANCUT/actions/runs/52892875783) built commit `20ac3cb` and verified installed desktop startup, import control loading and shutdown on Windows x64 and Ubuntu 24.04 under Xvfb. All five original package SHA-256 digests matched the build outputs.

**v0.2.0 release checks.** The production web build, 123 tests and the three-variant offline smoke test passed. The smoke test reported QC warnings for placeholder speech, fit, back-ASR and loudness. [GitHub Actions](https://github.com/TheDragon69/BANCUT/actions/runs/52888490129) passed Windows x64 installer setup and Linux DEB and archive setup. The five published assets matched the build outputs by SHA-256.

Run the following from the source checkout after following the [setup guide](README.md). The last two commands run inside `web/`.

```sh
python -m pytest -q
python scripts/smoke.py
python scripts/benchmark.py --runs 3
cd web
npm ci
npm run build
```

- **Tests** use temporary state, generated media and mocked ASR paths. They cover uploads, transcripts, detection, planning, cache and TTS concurrency, consent, preflight, destinations, caption rewriting, downloads and rendering.
- **Smoke** exercises the in-process HTTP API with an 8-second H.264/AAC clip and supplied bilingual SRT. It configures edits, renders all three variants and checks captions, outputs and status. Passing this test does not require every QC check to pass.
- **Benchmark** uploads the same clip and supplied subtitles into fresh projects. The first run uses an empty cache by default. Later runs reuse it. Compare p50/p95, cache hits, warnings and first-candidate fit. Both scripts accept `--provider`, `--quality`, `--video`, `--keep` and `--data-dir`. They create temporary data by default. Benchmark also accepts `--duration`, `--json` and `--out file.json`. A custom video still uses demo subtitle material.
- **Interface** uses `tsc --noEmit` and Vite. Check the served production bundle after UI edits. For development, `npm run dev` runs on port 5173 with `/api` proxied to `127.0.0.1:8000`.

### Results on 2026-12-30

**Unreleased render and subtitle update.** Windows, RTX 2070, FFmpeg 9.0.2. All 123 tests passed including an actual NVENC export, simulated hardware failure, identical concurrent imports and millisecond fade comparisons. The hardware test skips when NVENC is unavailable. The production web build passed. A browser check covered both languages, cached CUDA transcription and GPU export with the file picker redirected to a test path. The six-second H.264 export passed QC. Three-variant offline smoke passed with warnings for placeholder voices, speech fit, unavailable back-ASR weights in the isolated cache and original loudness. The three-run placeholder benchmark measured median analysis, clean and edited times of 132, 1,106 and 955 ms.

Local comparison with the prior working tree, synthetic 60 s 320×180 H.264/AAC at 25 fps, 240 adjacent muted words in one cue, API request through job completion including QC. Median copy export fell from 5.71 to 3.53 s across three runs each. Two NVENC conversions took 4.09 and 4.07 s. All original audio stems had identical SHA-256 hashes. Copy remains the default because it was faster and avoids generational loss. In a separate three-run test with 12,000 words and 3,000 cues, median timed JSON import fell from 1.14 to 0.098 s and local transcript GET from 19.9 to 4.2 ms. These timings do not measure speech inference. A separate six-second speech import used CUDA and returned 16 words, with identical counts on a cache hit. Longer and more diverse recordings still need evaluation.

**CUDA development checks.** 116 tests, the production web build and the three-variant offline smoke test passed. Smoke reported warnings for placeholder voices, unavailable back-ASR weights in its temporary cache, fit and loudness. A fresh Windows environment ran a short sample on CPU after a missing cuBLAS error and on GPU after automatic setup. A browser upload with real recognition verified the progress label, transcript device and English/Russian cache labels. A separate two-window CUDA check recognized 32 words in two short speech samples separated by silence, with the final word ending at 607.16 s.

Windows, RTX 2070 8 GB, Ryzen 5 5600, faster-whisper 1.2.1, CTranslate2 4.9.5, cuBLAS 12.9.2.10, warm `small` model, 64.69 seconds of synthetic English speech. Two uncached transcription runs took 2.17 and 1.87 seconds on CUDA FP16 (151 words), 16.12 and 18.50 seconds on CPU INT8 (152 words). Another CPU transcription was running throughout. These are sample times under load, with no accuracy or long-recording guarantee. Batching dropped words on a separate repeated-speech sample and remains disabled. On a synthetic 12,000-word timeline with 240 detections, a single local comparison measured planning at 334 then 70 ms and caption rewriting at 536 then 62 ms after indexing.

Version 0.1.1 passed 109 tests and the web build. A padded MP4 of 4,294,989,486 bytes passed streamed import and probing with job submission stubbed. A six-hour synthetic WAV produced 480 waveform buckets and 36 ASR windows, with a simulated last word ending at 21,600 s. The cached small model recognized speech after 600 s in a separate sample. A full six-hour speech recognition and export run remains unverified.

Windows, application `e04d2b5`, placeholder tones, final quality, model downloads disabled for this run (`HF_HUB_OFFLINE=1`). All 106 pytest tests passed. Smoke found four detections in three slots. All three jobs finished, and the clean captions had no flagged terms. QC warned about placeholder synthesis, back-ASR, clean timing/fit and original loudness. TypeScript and the production build passed using installed dependencies and a temporary output directory.

| Three runs, synthetic 12 s clip with supplied SRT | Cold (ms) | Warm runs (ms) | All runs p50 / p95 (ms) |
|---|---:|---:|---:|
| Analysis | 318.6 | 195.7, 186.5 | 195.7 / 318.6 |
| Clean render | 1563.7 | 1288.2, 1209.6 | 1288.2 / 1563.7 |
| Edited render | 1115.4 | 1140.3, 1109.5 | 1115.4 / 1140.3 |

Clean first-candidate fit was 50% in all three runs. Cumulative TTS hits/misses went from 0/5 to 10/5. These measurements exercise the local pipeline with supplied text. Three samples cannot establish real-world latency, ASR accuracy or voice quality.

[v0.1.0 release checks](https://github.com/TheDragon69/BANCUT/actions/runs/52732094572) installed the EXE, DEB, Linux user installer and PKG on hosted runners and checked Python imports. All seven published assets matched their SHA-256 digests. Native dialog use and full real-media export were not verified on every OS.

## Roadmap

The original phases overlap. Core editing and local product features shipped before the full evaluation corpus. The following are proposed milestones, without committed delivery dates.

| Phase | Current position | Next evidence needed |
|---|---|---|
| 0. Evaluation and rights | Synthetic fixtures and consent records exist. | Assemble 100 authorized RU/EN clips spanning formats, accents, noise, music and overlap. Label words and timings. Document permissions, retention, cost and evaluation criteria. |
| 1. Core workflow | The local API and studio cover editing. Source adds deletion with cache tracking and a full library reset. v0.2.0 puts clean export beside the preview and adds waveform scrubbing. Version 0.1.1 adds long imports and windowed ASR. | Check keyboard and dense marker navigation across browsers. Run the corpus and a complete six-hour stream through analysis, correction, export and QC. Measure disk use and missed or repeated words near window boundaries. |
| 2. Quality and speed | Source adds automatic CUDA, shared analysis work, indexed subtitle processing, faster fades and optional H.264 NVENC. | Compare CPU and GPU timing, recall and alignment on long RU/EN recordings. Validate Linux GPU setup, low-memory fallback, variable frame rates and 4K exports across drivers. |
| 3. Product delivery | v0.2.1 uses browser launch. v0.3.0 adds desktop windows on Windows and Linux. | Test native ARM64 startup, file manager launch, Save As, cancel, overwrite protection, upgrades and removal on clean desktops. Assess Windows installer signing. |
| 4. Ongoing tuning | Benchmark scripts provide a repeatable baseline. | Track regressions against a fixed corpus and native-speaker ratings. Record hardware, models, provider, cost and sample counts with results. |

### Evaluation goals

| Proposed target | Evidence outstanding |
|---|---|
| Warm p95 ≤ 30 s for a 60 s 1080p single-speaker clip on a mid-range GPU | Full pipeline with real speech and a documented GPU baseline |
| ≥ 90% first-candidate fit | Representative synthetic speech providers and timings. The placeholder example scores 50%. |
| ≥ 95% back-ASR word recall | Real synthesized speech across both languages |
| Mean opinion score ≥ 4.0/5 and jarring artifacts < 2% | Blinded listening by native speakers with consistent scoring |

### Engineering options under consideration

- **Recognition and context.** Evaluate overlapping 10–30 s speech chunks, batching, larger Whisper models and language-specific forced alignment. Compare a context classifier such as XLM-R or ruBERT against the current rules. Use separate RU/EN error sets for homographs, inflections and mixed speech.
- **Word choice and pronunciation.** Review the starter phrase bank with native speakers. Rank by duration, intensity, register, grammar and stress. Audition Russian case, aspect, vowel reduction and consonants, plus English contractions and stress. Test pronunciation dictionaries and provider controls before expanding the bank.
- **Voice and mix.** Compare licensed cloud and self-hosted options for timing, quality, cost, privacy and allowed use. Candidates include Azure, Google, ElevenLabs, XTTS and F5-TTS. Diarization, voice conversion, prosody matching, source separation and room-tone/EQ matching are deferred. Only consider voice matching with documented consent and provenance.
- **Performance.** Profile before moving hot paths to Rust or C++. Consider a faster draft analysis pass, reusable phrase takes, targeted alignment, selective separation, GPU batching, quantization and warm model workers when justified by the measurements.
- **Deployment.** Live input, external thumbnail scanning, authentication, multi-tenancy, durable queues, PostgreSQL, object storage, worker scaling, tracing and cost tracking are outside the current desktop implementation. Revisit only with a deployment requirement.

Process authorized material and limit retention of media and voice records. Review noisy or overlapping speech manually. Provider availability, model accuracy and moderation outcomes can change. A successful export cannot guarantee platform acceptance.

## Change history

For each program update, revise the affected sections above and both GitHub guides. Add an entry here with date, version or unreleased status, changes, migration needs, verification and outstanding gaps. Keep previous entries and distinguish released behavior from work in progress.

| Date | Revision | Change and verification |
|---|---|---|
| 2026-12-31 | v0.3.0 release documentation | Restored the v0.2.0 title and bilingual notes format. Updated both manuals with installation, architecture selection and upgrade instructions. Checked guide links, setup commands and download URLs against the release. No software or data migration. The original tag retains earlier manuals, so the release links use the revised documentation commit. |
| 2026-12-31 | v0.3.0 Linux packaging revision 1 | Supersedes both earlier archive layouts. One launcher plus the application tree for ZIP, tar.gz and DEB on amd64 and arm64. Extract into a fresh directory or upgrade via APT. No data migration. Repaired the release text on GitHub and recorded the UTF-8 bilingual commit rule. Published all six Linux packages after [verification](#verification). Shell syntax, workflow parsing, 131 tests and three offline renders passed with QC warnings for test voices, fit, back-ASR and loudness. Verified bilingual release text and commit subjects on GitHub. Native ARM64 and graphical file managers remain unverified. |
| 2026-12-31 | Linux archive correction for v0.3.0 | Replaced the two-script archive layout with one Linux x64 executable in each archive. Existing data directories remain valid. No migration. Use the DEB for ARM64. Local shell syntax and workflow checks passed. Published both replacement archives from `15761dc` after [Ubuntu checks](https://github.com/TheDragon69/BANCUT/actions/runs/52894735142) verified single-file contents, permissions, identical executables, first launch and repeat startup under Xvfb with the import control loaded. Verified both SHA-256 digests on GitHub. Windows, DEB and the original tag remain unchanged. Graphical file manager behavior varies. |
| 2026-12-31 | Desktop launch (v0.3.0) | Replaced the batch entry point with a Windows GUI executable, added WebView2 and GTK windows, desktop shortcuts, library locking, shutdown and package UI checks. Stop the old service first. No project or cache migration. Windows UI inspection, automated EXE launch and shutdown from source and a fresh ZIP, 131 tests, production web build, local guide links, release filename comparison, Linux shell syntax and three-variant offline smoke passed. QC warned about test voices, fit, back-ASR and loudness. Published five packages after Windows and Linux desktop checks. Installer upgrades and interactive export in the embedded player remain unverified. |
| 2026-12-31 | Library cleanup and release preparation | Removed top navigation and added confirmed deletion per row. Clear Cache deletes all projects and caches together, superseding source-only cleanup. Analysis and synthesis track cache ownership. No manual migration or automatic deletion. Restart the source server and refresh the browser. Version 0.2.1 includes these changes. All 129 tests and the web build passed, covering rendered files, shared cache, legacy cleanup and locked-file retry. Isolated Chrome checks covered EN/RU at 1280, 375 and 320 px, cancellation, single deletion and resetting a filtered list followed by reload. Locked files can leave partial cleanup. Linux and multiple server processes were not tested. |
| 2026-12-31 | [v0.2.0](https://github.com/TheDragon69/BANCUT/releases/tag/v0.2.0) | Set the app and UI version to 0.2.0 and combined the new studio, CUDA recognition, NVENC and performance changes for Windows and Linux. Upgrade after current jobs finish, restart BANCUT and refresh the browser. No project or cache migration. See [verification](#verification). Linux GPU and full six-hour workflows remain unverified. |
| 2026-12-31 | v0.2.0 development | Redesigned the bilingual library, player, export controls, project tabs and voices. Refresh after updating the source build. No API, database or cache migration. Production build, 123 tests, offline smoke with QC warnings and guide links passed. Chrome checks at 320–1440 px covered import, search, transcript replacement, keyboard and drag seeking, cleanup, encoder selection, tab state, preflight and export history. Used isolated data, simulated cancellation and blocked playback, and redirected a test export to project storage. The native dialog, other browsers, Linux and long-form performance were not retested for this change. |
| 2026-12-30 | v0.2.0 development | Hash during import, share analysis and waveform work, index JSON cue matching, streamline transcript reads and polling, skip inactive fades, reuse QC work and offer H.264 NVENC. Finish active jobs, restart the source server and refresh the browser. No migration or cache clearing. 123 tests, production build, browser export, demo generation, smoke with QC warnings, [benchmarks](#verification) and guide link checks passed. GPU conversion is lossy and requires NVENC. Linux GPU, 4K and full six-hour workflows remain unverified. |
| 2026-12-30 | v0.2.0 development | Automatic CUDA transcription and back-ASR, Windows cuBLAS setup, per-section progress, device and cache labels, indexed text processing. Finish active jobs, restart from source and refresh the browser. No data migration or cache clearing. 116 tests, build, smoke with QC warnings, clean Windows setup, CPU fallback, GPU speech and browser checks passed. See [measurements](#verification). Linux GPU and full long-form accuracy remain unverified. |
| 2026-12-30 | [v0.1.1](https://github.com/TheDragon69/BANCUT/releases/tag/v0.1.1) | Removed the default video cap, streamed studio uploads, bounded waveform and ASR reads and extended loudness QC. Restart and refresh, no data migration. Explicit caps remain. Tests, build, large import and timing checks passed. Windows and Linux only. Hosted setup passed for both platforms. Local smoke passed with QC warnings for placeholder speech, fit and loudness. Full six-hour export still needs validation. |
| 2026-12-30 | Documentation | Consolidated design, status, roadmap and engineering reference. Added the Russian guide. No application or data migration. See [verification](#verification). |
| 2026-12-30 | [v0.1.0](https://github.com/TheDragon69/BANCUT/releases/tag/v0.1.0) | Published seven assets for Windows, Linux and macOS after hosted setup checks. |
| 2026-12-30 | `e04d2b5` | Choose the destination before rendering. Fade detected words individually. Existing projects can change the audio cleanup default in Settings. |
| 2026-12-30 | `4aefe46` | Simplified the studio to a single clean export and timeline markers. Kept the API variants. |
| 2026-12-30 | `699ebb2` | Initial bilingual studio, automatic transcription and Windows launcher. |
