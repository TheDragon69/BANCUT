# BANCUT project handbook

[English guide](README.md) · [Руководство на русском](README.ru.md) · [Release v0.7.0](https://github.com/TheDragon69/BANCUT/releases/tag/v0.7.0)

**Reviewed 2027-01-02** for BANCUT v0.7.0. This is the single record of product decisions, implementation status, engineering reference, measurements, roadmap and change history.

[Current scope](#current-scope) · [Publishing](#publishing-a-github-release) · [Pipeline](#pipeline) · [Render contract](#render-contract) · [Configuration](#configuration) · [API](#api-overview) · [Source map](#project-layout) · [Verification](#verification) · [Roadmap](#roadmap) · [History](#change-history)

## Current scope

BANCUT is a local video editor. Version 0.3.0 opens a desktop window. Published v0.2.1 packages still open a browser. It identifies Russian and English profanity in a video, edits the soundtrack at detected times and produces a video plus separate captions and quality reports. The studio offers one final clean export. The API also supports existing editing and original-audio workflows.

**Version 0.5.0** adds resumable imports, linked originals, optional 540p previews, searchable cues, a persistent queue, RF64 audio, faster mutes and mixed-language recovery. Back up the entire data directory before the [automatic library migration](#jobs-and-storage). The [six-hour audit](https://github.com/TheDragon69/BANCUT/blob/v0.4.0/FIX.md) records the original criteria.

**Version 0.7.0.** The desktop session, upload limits, installation checks, export privacy and release safeguards described below are absent from the published v0.6.1 packages. Close older instances before starting the updated app. No database or project migration is required. Existing exports retain their metadata. API clients must supply a credential.

**Version 0.6.1.** The [studio](#studio-workflow) now handles deletion confirmations for projects and cache cleanup in English and Russian. Storage and deletion rules are unchanged. No migration or reanalysis is needed from v0.6.0.

**Version 0.6.0.** The source accelerates [CUDA transcription](#gpu-transcription) and [final audio processing](#rendering-performance) for long videos. It also reduces work during analysis, checkpoint recovery, project opening and transcript review. See the [local measurements](#verification). Recognition still uses beam 5. The studio shows the loudness measurement stage and labels the normalization method and QC time in both languages. Mute curves, database schema and cache formats are unchanged. No migration or reanalysis is needed from v0.5.2. Existing transcripts remain valid.

**Version 0.5.2.** The Timeline no longer offers preview creation. Existing previews remain available. A fresh entry URL prevents stale controls on restart. No migration from v0.5.1.

**Version 0.5.1.** The video picker filters supported formats and imports open the original in place. Analysis and transcription show the stage, estimated remaining time when available and percentage. Clean export keeps the video stream and omits separate WAV downloads. Only the format is selectable. The table below describes the v0.5.0 baseline. The [studio workflow](#studio-workflow) describes current source.

| Area | In v0.5.0 | Boundary |
|---|---|---|
| Import | Resumable copy or linked original, automatic local transcription, corrected transcript upload | Requires both audio and video. No live input. |
| Review | Source player, waveform, clickable time markers, transcript, caption preview, settings and preflight | Playback uses the source or a 540p preview. Detailed edits and manual slots are API features. |
| Cleanup | Per-word gradual mute | Recognition and timestamps can be wrong. Muted edges can remain recognizable. |
| Delivery | Local Save As, render history, audio files, SRT/VTT, JSON and Markdown QC | By default the selected container must support the copied video codec. v0.2.0 also offers H.264 NVENC for MP4/MOV. |
| Runtime | FastAPI, SQLite, local files, a thread pool and a React/TypeScript interface | Single machine, no accounts or distributed job recovery. Keep the service on loopback. |
| Distribution | Windows x64 EXE and ZIP, Linux DEB, tar.gz and ZIP | Online setup. The Windows installer is unsigned. No macOS package for v0.3.0. |

### Desktop launch (v0.3.0)

Windows x64 uses [BANCUT.exe](BANCUT.exe), a console-free WinForms launcher built from [Launcher.cs](packaging/Launcher.cs) with [build-windows.ps1](scripts/build-windows.ps1). Keep the executable in the writable application folder. It shows setup progress, runs the existing PowerShell dependency checks in the background and records diagnostics in `.bancut/desktop.log`. The ZIP includes the executable and the installer points Start at it. WebView2 Runtime is required. The executable is unsigned and first setup still requires internet.

Linux x64 and ARM64 each have a shared application directory for ZIP, tar.gz and DEB. Keep the extensionless [ELF launcher](packaging/linux.c) named `BANCUT` beside `app/`, `web/dist/`, `scripts/`, `requirements.txt` and the guides. It resolves its own directory, starts `scripts/linux_window.py` with system Python, shows setup progress and invokes `scripts/start-linux.sh` internally. The DEB installs the same tree under `/opt/BANCUT`, links `/usr/bin/bancut` to the executable and registers a [desktop entry](packaging/bancut.desktop). The archives need system dependencies installed separately. Native binaries require architecture-specific DEBs. See the [desktop entry specification](https://specifications.freedesktop.org/desktop-entry/latest/recognized-keys.html) and [Debian architecture fields](https://www.debian.org/doc/debian-policy/ch-controlfields.html#architecture). The [Linux setup commands](README.md#linux) install GTK, WebKitGTK 4.1 and GStreamer dependencies. A separate environment based on system Python exposes the distribution's GTK bindings while the API keeps its managed Python 3.12 environment. The Linux window runs as a child process.

Both use pywebview with downloads enabled, loading the bundled React studio after Uvicorn starts on a free loopback port from 8000 through 8009. One desktop process locks each data directory. Close older browser servers manually before switching. In v0.5.0, window closure stops the API, requests a safe stop for active work and leaves queued jobs for restart before releasing the lock. Wait for transfers and jobs before closing. Desktop preferences live under the data directory in `desktop/` and can vary by port. Existing projects and cache paths are unchanged. The current source requires a [local session](#local-session-and-files) to access the API.

### Local session and files

[LocalAccess](app/access.py) checks the loopback peer, host and port, browser origin and fetch site before reading the body. Uvicorn ignores proxy headers. The blank connection page and static UI contain no project data. The window opens `/connect`, then sends a fresh random bearer credential to `POST /api/session`. The Linux window receives the credential over standard input. The server issues a per-launch HttpOnly, SameSite=Strict cookie for `/api` with a port-specific name. UI requests, playback, downloads and the schema require authentication. URLs carry only a cache nonce. Framing is disabled, scripts are restricted to the same origin and private replies request no storage. This protects the local service within a single-user desktop. It provides no isolation from a compromised OS account.

Keep the application, library, linked media and backups in private locations. The Windows launcher drops inherited permissions on the default tools and library directories and grants the current user, SYSTEM and administrators access. Check explicit grants, existing protected directories and custom paths separately. The Linux launcher uses a private data root and `umask 077`. The database, WebView profile, diagnostic logs, cached media and project files remain unencrypted. Never distribute a used application directory.

The launchers verify hashed Python requirements, disable Hub telemetry and keep the default small model at a fixed upstream revision. Windows checks the pinned FFmpeg 9.1 archive when a download is needed. Keep preinstalled tools and custom models up to date. Regenerate and review all affected dependency locks with `uv pip compile --generate-hashes`, check platform resolution and retest clean installs on dependency updates. FFmpeg and ffprobe allow file input for local media and a separate pipe for generated gain samples. Decoding still runs with the user's permissions.

**Desktop startup in v0.7.0.** WebKitGTK enforces the script policy on the pywebview evaluation wrapper. Register the document drop listener with direct synchronous scripts while retaining pywebview's native file matching. Keep dynamic code evaluation disabled. Discard JavaScript promises at the native boundary. The startup check waits for an authenticated projects response, the native drop listener and the mounted import button. Check both WebKitGTK and WebView2 when changing the pinned pywebview version.

**Windows import fix in v0.4.0.** The WinForms `before_show` event registers a WebView2 initialization callback after pywebview 6.2.1 registers its own callback. Remove the wildcard request filter because intercepting file POSTs can cause a whole-file allocation in the browser process. BANCUT uses no request interception. Keep this order when updating pywebview and run the Windows desktop smoke check with `BANCUT_DESKTOP_SMOKE=1`. The check fails if requests still reach the interception hook. Version 0.4.0 sent the File directly via XMLHttpRequest. Version 0.5.0 sends bounded chunks and validates the copy. The player displays buffering status and offers Retry on errors.

### Release baseline

The [v0.2.0 tag](https://github.com/TheDragon69/BANCUT/tree/v0.2.0) includes the installer sources and the GitHub Actions packaging workflow. The Windows and Linux packages use the committed `web/dist` and fetch Python dependencies at setup.

- Windows installs per user or runs from a writable extracted directory. The launcher can fetch uv, Python 3.12 and FFmpeg. State defaults to `data/` alongside the launcher.
- Linux installs the DEB under `/opt/BANCUT` with a `bancut` command. The portable launcher needs no separate installer. Data defaults to `$XDG_DATA_HOME/bancut/data` or `~/.local/share/bancut/data`.
- Linux launchers require FFmpeg and ffprobe and use a per-user Python environment.

## Publishing a GitHub release

### Windows publisher

Use the source checkout on `main` with Git for Windows, access to push to `TheDragon69/BANCUT` including workflow updates, Node.js and the [development dependencies](README.md#development). Run BANCUT once to set up its Python environment. Close it before publishing. The local push uses Git's configured credentials. GitHub Actions needs permission to write repository contents in the publication job. No local GitHub CLI or token file is required.

1. Keep [info.md](info.md) in UTF-8. Only the owner sets `Version:` to three numbers separated by dots, without a `v` prefix. For each BANCUT change update the Russian and English lists together. Write one short `- ` bullet per change. Replace the previous release’s bullets on the first new product change. Leave the guide links last. Workflow and documentation edits alone do not belong in the lists.
2. Review `git status --short` and `git diff`. Leave the index empty. Use the owner's GitHub noreply identity for both author and committer. Keep private notes outside the checkout. The publisher includes tracked changes and eligible new files only if the resulting tree matches [the file list](scripts/release-files.txt) plus one generated CSS and one JS bundle. Review the list whenever files change. Run `Publish.bat --check` to validate the input against local refs and preview the notes offline.
3. Double-click [Publish.bat](Publish.bat) once. It checks origin and the version, updates the application, npm, installer, handbook and guide versions, then rebuilds and tests locally. It commits and pushes only after checks pass. A failed build leaves edits available for review. Retry with the same version after fixing the problem. A failed push can be retried from the clean release commit.
4. Follow [Build BANCUT packages](https://github.com/TheDragon69/BANCUT/actions/workflows/packages.yml). A push to `main` with the exact subject `Публикация BANCUT X.Y.Z / Publish BANCUT X.Y.Z` requests publication. Manual workflow dispatch only builds packages. After both builds pass the publisher reads back the commit, checks the Windows ZIP, creates an annotated tag with a GitHub bot noreply identity, checks the draft, publishes and verifies the notes, latest status, eight URLs and SHA-256 digests. A successful local push alone does not confirm publication.
5. If a hosted step fails, inspect the run. Retry failed jobs on the same commit for transient failures. If a hosted build needs a code fix, keep the same owner-selected version when that exact release commit is still at the tip of main and the tag does not exist. The publisher builds a new correction commit from the reviewed changes. The publisher can resume a matching draft with missing uploads. It stops on conflicting tags, changed assets, a newer main commit or an existing public release. Record the successful run and checks in this handbook. Use the manual procedure below for recovery.

### Release privacy checks

The [release guard](scripts/release_guard.py) scans file content and paths, limits size and rejects unexpected links, personal addresses, common credentials and local path patterns. The publisher checks the working copy, the exact staged Git tree and the final commit, including a retry. The release commit must directly follow the remote main branch. Treat every committed line as public from the moment of push, including comments, the handbook, guides, generated assets and `info.md`. Review diffs manually because pattern checks can miss sensitive data.

CI pins Actions by commit. Read-only builds compare application folders with the expected contents, check the installed Windows app and compare Linux package trees. The handbook and publishing tools stay in Git and are excluded from new app downloads. Only the automatic publication job receives write and attestation permissions. It requests GitHub artifact attestations for the eight packages. Windows code signing still requires a trusted certificate. Repository rules block force pushes and deletion on main and release branches and protect existing version tags. Secret scanning, push protection and dependency alerts are enabled. Keep the GitHub account email private and use the repository noreply identity on every clone.

### Permanent language and encoding rules

Every commit, including a merge, revert, hotfix or documentation change, must have Russian and English on the same first line. Separate the translations with ` / `. Translate any body as well. Use UTF-8 without a BOM. Never pipe a localized message through a shell with an unknown code page. In PowerShell, save text using `[IO.File]::WriteAllText($path, $text, [Text.UTF8Encoding]::new($false))`. Use a UTF-8 editor or a file for release notes. Read the stored text back from GitHub after each push and after publication.

Каждый коммит должен содержать русский и английский текст в первой строке. Если есть описание, переведите его на оба языка. Сохраняйте сообщения, название и описание релиза в UTF-8 без BOM. После отправки проверьте текст на GitHub.

### Release page format

The title is exactly `BANCUT X.Y.Z`. The tag keeps its `v` prefix. Start with `## Что нового в BANCUT X.Y.Z`, then use `## What’s New` for the English section. Include only the matching short product changes from `info.md`. Keep installation, migration, test results and limitations in the guides and handbook. End with exactly one line linking the Russian and English manuals, in that order. Use the tag for a new release if it contains both current guides. If they were corrected later, use the full commit SHA containing the revised guides.

```text
[Русская инструкция](https://github.com/TheDragon69/BANCUT/blob/REF/README.ru.md) | [English guide](https://github.com/TheDragon69/BANCUT/blob/REF/README.md)
```

Replace both occurrences of REF. Verify both files at that revision. Keep generated notes, comparison links and build links out of the footer.

### 1. Prepare the version manually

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
- Update `AppVersion` and `OutputBaseFilename` in `packaging/setup.iss`. Windows ZIP packaging, the installer assertion and [Linux packaging](packaging/build-linux.sh) read the Python version. Start Debian revisions at `-1` for each upstream version and increment for subsequent Debian packaging changes.
- Update this handbook, both guides, the download table, commands, migration notes and limitations. Prepare bilingual release notes in `$work/notes.md` from the owner-approved `info.md` using the format above.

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

On Windows rebuild the tracked `BANCUT.exe` with `powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\build-windows.ps1` after every program change and verify that it launches. For frontend changes run `npm.cmd --prefix web run build` first. Review and stage only release files with `git add`, including new and removed files under `web/dist`. Exclude credentials, local environments, media, model caches, data and build output. Check both guides against actual CLI commands, anchors and expected package names.

```bash
git diff --cached --stat
git diff --cached --check
printf 'Выпуск BANCUT %s / Release BANCUT %s\n' "$version" "$version" > "$work/commit.txt"
git commit -F "$work/commit.txt"
sha=$(git rev-parse HEAD)
python -B -m scripts.release_guard --commit "$sha"
git push --no-follow-tags origin "$sha:refs/heads/main"
gh api "repos/$repo/commits/$sha" --jq .commit.message
gh workflow run packages.yml --repo "$repo" --ref main
gh run list --repo "$repo" --workflow packages.yml --commit "$sha" --event workflow_dispatch
```

Set `run` to the displayed run ID for this commit. Check both platforms. Fix failures in a bilingual commit and repeat from verification. Manual dispatch builds artifacts only. Use one verified run for all uploaded files.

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

1. **Import.** The studio links the local file outside BANCUT storage. It checks file identity and probes audio and video with ffprobe before opening the project. Analysis verifies the content in the background. API uploads still store project copies. Accepted video extensions are `.mp4`, `.mov`, `.m4v`, `.webm`, `.mkv`, `.avi`, `.ts`, `.flv`, `.wmv` and `.mpg`/`.mpeg`. Codec support still depends on FFmpeg and the embedded player.
2. **Transcribe.** Extract 16 kHz mono audio. Use an uploaded transcript or run faster-whisper with voice activity detection, word timestamps and beam size 5. Speech language accepts `auto`, `ru` or `en`. The studio remembers the interface language separately. SRT, WebVTT and timed JSON cues, segments or words are supported. A `.txt` file needs recognizable timed content. Cue-only input yields estimated word times.
3. **Detect and plan.** English and Russian lexicons, Russian morphology via pymorphy3, phrase and homograph rules yield detections with confidence, severity and reasons. Group nearby detections into slots and preserve matching decisions on reanalysis. Clean export always mutes detected words.
4. **Review.** Preflight checks metadata, analysis coverage, audio clock version, timing and caption availability. A failure blocks the affected variant. Rendering needs no separate approval.
5. **Render.** Resolve the variant, encoder, container and optional local destination before queueing. Apply gradual mute to the source track, copy or encode the first video stream excluding cover art, generate captions and reports, and publish the selected video. No overlay or watermark is added.

**v0.6.0 processing changes.** SRT and WebVTT share the block parser and retain separate timing rules. The API parses and saves transcript uploads on worker threads. A replacement exceeding 20 MiB is rejected before parsing. The detector caches up to 8,192 normalized token lookups of at most 128 characters and evaluates case and neighboring words on every occurrence. The planner indexes word midpoints once. Slot text retains input order. When a cue is missing, context uses chronological neighbors. Caption filtering checks the greatest mute end seen so far, preserving the inclusive 15 ms midpoint padding and strict overlap for untimed cues.

### Studio workflow

- **Import video** and **Relink original** filter the native picker to the extensions in `ALLOWED_VIDEO_EXT`. The desktop drop zone rejects unsupported filenames before requesting a path. The service validates the extension and uses ffprobe to require video and audio before creating a project. The project takes its title from the filename and starts analysis with automatic language detection. Change either setting in the project after analysis. Re-run analysis to apply a new language. If the source goes missing, refresh and choose **Relink original**.
- Search recent projects by title. Library cards lazily load cached JPEGs. The player starts on the source. In v0.5.2, `scripts/window.py` opens a unique entry URL on each launch so a cached index cannot select an outdated bundle. The player only offers a switch when a preview exists. The API can still create an H.264/AAC preview up to 960 × 540 with half-second keyframes and the source time base. Export always uses the source. A waveform drag moves the visible cursor and makes one accurate seek on release. Marker navigation uses binary search.
- Transcript and caption panels request windows of up to 60 cues without words. Search spans the selected variant. Keyboard arrows, Page Up/Down, Home, End and a time field navigate the list. Enter or double-click jumps to the cue. Full copy/download requests one format. Server caches use file identity, plan hash, variant and format. The full transcript and dual-format routes remain available to API clients.
- Drag the waveform, use arrow keys for 250 ms steps or navigate detections. Click grouped markers to zoom into dense regions. Wheel or ± zooms, Shift + wheel or the lower slider pans, **Fit all** resets the view and **Follow playhead** tracks playback. The canvas uses a 480-peak overview and max-pooled slices of 10 ms peaks. Older projects show the overview until reanalysis.
- **Clean export** uses gradual mute, the original video stream and a temporary mix. Select **Auto**, **MP4**, **MOV** or **WebM**, resolve blockers and choose **Export clean video…** to open Save As. Review export history and listen to the result. Earlier exports retain their available audio downloads.
- Deletion in the library or Settings removes project files, job history and unshared cache entries after confirmation. Locked files can leave partial cleanup. **Clear Cache** deletes all projects including filtered rows, incomplete copies, internal outputs and analysis caches. External originals, chosen export destinations and installed models remain.
- **v0.6.1.** These three entry points use a shared modal HTML dialog in the studio language so the WebView no longer supplies the site address or button text. English uses **Attention**, **Cancel** and **OK**. Russian uses **Внимание**, **Отмена** and **Подтвердить**. Cancel receives initial focus. Escape dismisses the dialog without sending a request.
- Icons and import artwork are local SVG. Keep `web/tokens/studio.json` and `web/src/tokens.css` synchronized. Rebuild `web/dist` after frontend changes.

In v0.6.0, filtered and unfiltered cue lists share a six-entry cache. Scrolling and time jumps reuse the matching rows for the same case-folded search and revision. Project deletion and full cleanup clear the search, caption and token caches. Waveform generation reduces the minimum and maximum of each 10 ms block before widening the extrema to handle −32768. Range reads stop at the available data and pool peaks in NumPy, including repeated sample positions at high zoom.

### GPU transcription

**Version 0.6.0.** On CUDA, the tiny, base and small models can process up to six independent ten-minute windows at once. Each runs the regular faster-whisper transcription loop with its own VAD, language detection, token history, fallback temperatures, alignment and two-second context. Only compatible CTranslate2 generation requests share a GPU call. Prompt length, options and feature shape must agree. Keep the prompt intact. The separate faster-whisper batched transcription pipeline changed segmentation and missed speech in earlier checks. The CPU and single-window paths stay serial.

The coordinator fills freed slots, writes successful windows under their original numbers and assembles words in timeline order. Progress counts completed sections and estimates partial work from segment timestamps. Pause or cancellation can interrupt a decoding round. Resume keeps completed windows and repeats unfinished work. A rejected batch retries as individual requests and disables grouping for the rest of that run. A worker failure retries the affected window through the usual device fallback. The selected width appears in `analysis.asr_performance.batch_size` on grouped runs. Larger widths use more system and GPU memory. Floating-point variation and temperature retries can change words and timing. Review detections before export.

The Windows launcher checks CTranslate2 for CUDA devices before installing the optional `nvidia-cublas-cu12` wheel into its private environment. CPU mode skips this setup. Manual installs need compatible [NVIDIA libraries](https://github.com/SYSTRAN/faster-whisper#gpu). Windows loads the environment's cuBLAS DLL without modifying system PATH. The processor still handles extraction, voice activity detection, text rules, caption formatting and mixing. Planning and caption rewriting use a time index to limit searches while preserving overlap rules and input order.

Transcription uses one lazy model per process. Automatic selection prefers CUDA with FP16 where supported, otherwise CTranslate2 chooses GPU precision. CPU uses INT8. If CUDA setup or inference fails with a recognized GPU error, automatic mode logs the error and switches to CPU until restart. A failed window is retried in full before any of its words are committed. Previously completed windows remain intact. Explicit `cuda` surfaces errors. Window progress advances the analysis percentage from 30% to 55%. The banner shows the current stage without the device or window count. The stage estimate, when available, sits left of **Pause** and the percentage stays right of **Cancel**. The transcript tab omits device badges. New ASR results still record successful devices in `transcript.devices` and `analysis.asr_devices`. A cache hit reuses the original transcript regardless of device. Older results have no recorded device.

### Jobs and storage

**Version 0.5.0 migration.** Close other processes and back up the data directory. On first startup SQLite splits legacy documents transactionally into indexed headers with summary counts, detection data, individual decisions, render history and separate full QC reports. Old actions migrate as described below. An invalid document rolls back the conversion. Do not open the converted database with an older build. Restore the backup to downgrade. No journal-mode change. Summary and range reads skip plan and report data. Job progress, render updates and individual slot edits no longer rewrite other decisions or history.

Project folders contain the copied source if present, transcript, waveform overview, optional thumbnail and preview, recognition checkpoints and internal render artifacts. Conflicting active jobs for a project return HTTP 409. On reopening a busy project the studio finds its active job, polls progress and refreshes the project when work finishes.

**Capacity and queue.** One shared disk job runs by default. Worker capacity also respects the worker setting and a ceiling of one job per four logical CPUs with a minimum of one. GPU-capable analysis and NVENC share one lane. These are conservative concurrency limits, not live VRAM predictions. Queued jobs persist their intent, including the native destination and overwrite identity, in the local database. Job polling exposes queue position and stage estimates from elapsed time, recognition windows and FFmpeg output timestamps. Estimates exclude later stages and final container index movement.

**v0.6.0 database and recovery changes.** Project reads use the stored plan hash from the same SQLite transaction as the decisions. Full history joins QC reports in one query. Job polling reads status and queue position together. Reanalysis, transcript replacement and deletion only need the project header at submission. The recognition worker validates each saved window before reading or converting its PCM samples. Missing or damaged windows still decode with their original context, which may include audio from adjacent completed sections. Linked source verification still runs.

**Recovery.** ASR processes ten-minute windows with up to two seconds of context on each side. The word midpoint determines ownership. Each completed window is saved atomically under `checkpoint/`. Resume validates the audio key and size, model, language hint, window and context. An unreadable window is recomputed. Pause and cancel take effect between processing steps or windows. Wait for the paused status before closing. Cancellation discards partial recognition. A completed transcript or uploaded correction replaces the checkpoint.

The next PCM window is prefetched while the current window decodes. Recognition keeps beam 5. In automatic mode, if the speech detector reports at least four seconds beyond the last word, one extra pass checks the uncovered ending. Accept only a confident switch between Russian and English. Existing words retain their times. This cannot handle every language switch. Automatic transcript keys and checkpoint manifests include the recognizer revision. Reanalyze existing automatic transcripts to opt in. Incompatible automatic checkpoints restart. Uploaded corrections and explicit-language keys remain valid.

The desktop launcher pauses active analysis and cancels active export or preview creation when closing. On restart queued intents resume. Running jobs interrupted by a crash fail, interrupted analyses become retryable and interrupted exports return to review. Cleanup targets known partial files and registered external staging files whose identity still matches. Locked files or a crash before registration can leave scratch files. An active export must restart from the beginning. Windows uses a selector event loop for the desktop service so abandoned playback range requests can close during shutdown.

**Desktop sources.** The native picker and desktop drop both resolve the local original. For drops, pywebview supplies the native path. The window checks the name, size and modification time and writes only the path to a private per-launch temporary directory shared with the Linux window process. The studio receives a random one-use ID. The local service consumes that ID and applies the same checks as the picker. Browsers and unsupported drops prompt the user to use **Import video**. No video bytes pass through the import request. A crash can leave an unused temporary path record. The project stores the native path privately, verifies device, file ID, size and modification time and hashes content before analysis, proxy creation or export. Relinking requires the original digest. Changed content needs a new import. Cleanup never follows linked paths.

**Existing copies and API uploads.** Multipart and raw uploads hash the source while saving. The v0.5.0 studio and the transfers API use 8 MiB chunks with SHA-256, persisted offsets, prefix verification on resume and a final read of every chunk before promotion. Finish paused copies in v0.5.0 before switching or open the original in a new project. Existing projects keep their copies. Clear Cache removes partial transfers along with all projects.

Working-space checks group data files, temporary audio and staged video by device, keeping the previous destination in place. Checks run before queueing export and again when work starts. Reservations are process-local estimates. Other applications, variable bitrate and device changes can exhaust a volume. Large audio uses automatic RF64 with seekable PCM16 readers. Check filesystem support separately. Analysis and mixing use the same zero-based audio clock, filling packet gaps and trimming overlaps before counting samples. Version 2 audio and ASR keys separate old results. Reanalyze older automatic transcripts before clean or edited export. Uploaded transcript timestamps remain authoritative.

Per-key locks share extraction, waveform, ASR and detection work. Waveform preparation runs alongside transcript resolution. Analysis records relative keys in `cache-files.txt`, including cache hits. Single deletion checks other projects’ manifests and reconstructs recoverable legacy references. Older untracked entries may need regeneration. Six hours uses about 5 GB of working space for analysis and a temporary stereo mix, plus the video output. The v0.5.0 and API defaults with two render WAVs require about 9 GB plus video files. Model storage defaults to the existing protected cache/huggingface directory.

## Render contract

Version 0.7.0 disables automatic copying of container and stream metadata and source chapters when muxing video. This applies to every video variant. Rotation and codec information may remain in stream side data. Inspect visible and audible content, embedded data, exported subtitles and quality reports separately. No previous file is rewritten.

| Variant | Behavior | Files |
|---|---|---|
| `clean` | Studio default. Gradually mute every detected word and ignore manual slots. | Video, SRT, VTT, QC JSON/Markdown. API clients can keep the muted stem and mix. |
| `edited` | API actions are `keep` and `mute`. Supports manual timed mutes. | Same file types as clean with optional audio files |
| `adult` | API compatibility name for unedited speech and original captions. Copy compatible audio, otherwise re-encode as AAC or Opus and report it in QC. | Video, SRT, VTT and both QC reports |

Each targeted word reaches 40% amplitude at its boundaries, falls to silence over the first quarter of its duration (at most 100 ms), then rises symmetrically. The outer transition lasts 25 ms. Adjacent words receive individual fades. Captions omit muted words and empty cues. Normalization and encoding affect the whole mix.

**Compatibility.** Old bleeps, dubbing and substitutions load as mutes. Manual insertions load as keep. Saving writes the new form and drops retired settings. Back up the library before switching if those decisions are needed. Historical downloads remain available. Existing voice and consent tables are left untouched. New requests reject retired actions and provider settings. Voice, consent, phrase bank and speech-cache APIs have been removed.

With video copy, `auto` chooses WebM for VP8, VP9 and AV1, otherwise MP4. MOV is also selectable. For example, H.264 cannot be copied to WebM. Consider MOV for ProRes or DNxHD. The clean and edited mix uses AAC for MP4/MOV and Opus for WebM. The default loudness target is −15 LUFS with a −1 dBTP maximum true peak.

### Rendering performance

**Version 0.6.0.** For videos at least 60 seconds long, final clean and edited exports using video copy first meter the muted stereo mix with EBU R128 at 48 kHz. The meter and encode have separate stage estimates. A usable measurement with a range up to 11 LU allows one fixed gain and a 192 kHz lookahead limiter with latency compensation. The limiter reserves 4 dB below the configured true-peak ceiling. MP4 and MOV use FFmpeg's fast AAC search at 192 kb/s on this path. WebM keeps Opus. The scan repeats the same clock repair and mute envelopes as the encode without decoding video or writing another mix.

Dynamic `loudnorm` remains in use for short clips, NVENC, missing or silent measurements, wider ranges, boosts above 20 dB and targets at or above the limiter ceiling. The extra metering pass costs time when the dynamic path is needed or the source drive is slow. Relative levels and encoded audio can differ. Check the final decoded file. New QC reports record `metrics.normalization` as `measured`, `dynamic` or `off`. The latter applies to draft or original audio.

The studio always sends `video_encoder: "copy"`. This API default skips video decoding and encoding, preserves quality and also applies to old records. API clients can send `"video_encoder": "h264_nvenc"` for hardware conversion on `clean` or `edited`. Auto selects MP4, MOV is supported, and WebM and the adult variant are rejected. This is independent of the Whisper device setting.

FFmpeg tests one frame before opening outputs. For `yuv420p` it tries CUDA decoding with frames kept on the GPU. Software decoding plus NVENC is the fallback and handles other supported pixel formats. The encoder uses preset P4, HQ tuning, VBR with CQ 18 and timestamp passthrough. Conversion is lossy. Use copy for HDR, rotation metadata, interlacing or odd dimensions. The probe rejects these cases when detected. NVENC failure fails the job and leaves the chosen destination untouched. QC checks H.264 and original dimensions for NVENC, and the original stream signature for copy. Loudness scanning runs alongside probing and duration uses the same output probe.

The mixer streams one-second mono gain blocks into FFmpeg. Unchanged seconds reuse a unity buffer. NumPy calculates sample-resolution curves only near words and takes the quieter value on overlaps. FFmpeg multiplies both channels before normalization. Unedited audio bypasses the multiplier. Dynamic normalization reserves 3 dB of codec headroom. Both normalization paths reassign timestamps by sample count at 48 kHz after resampling to prevent a buffered tail from introducing gaps. AAC encoding of clean and edited audio disables perceptual noise substitution after a transient overshoot on a long recording. The final decoded stream is scanned on every export. API draft renders skip normalization, retain the scan and label the target check as skipped. The legacy gain expression remains a test reference.

The studio sends `keep_stems: false` to omit the stem and remove the temporary mix after QC. The API default remains true for clients that need the pre-normalization stem and normalized mix. Render cleanup deletes only the selected internal folder and history record. A Save As export remains outside the library.

### Local destination

`POST /api/projects/{id}/render` defaults to `clean`, `final`, `auto` and project storage. The studio sets `choose_destination` to true. Only a local request for a final clean video can open the desktop Tkinter dialog. The browser cannot supply a path. Cancel returns 204 with no queued job. A project changed while the dialog is open can return 409.

The chosen file must have the expected extension and be outside project storage. FFmpeg writes a temporary sibling file. After QC generation the publisher checks that the original destination has not changed before replacement. Cancellation closes before publication. Failed QC blocks overwriting an existing file. Linked originals are protected. The history record retains `export_filename` and `outputs.video` is null. Older or API project-stored videos can still be downloaded. A completed job can have QC warnings or failures. Inspect the report and listen before sharing.

### Reading QC

Inspect per-check results, metrics and mute intervals. Checks include video characteristics, loudness, true peak, duration drift, captions and sample jumps at edit boundaries. For a jump, the report includes its playback time and `max_jump_time_s`. This compares adjacent samples within 30 ms of an edit. A sharp sound in the original can trigger a warning after normalization. The loudness scan also compares decoded audio timestamps with cumulative samples. A discontinuity over 50 ms or mix duration drift over 50 ms against analyzed audio fails the audio-clock check. Missing measurements can cause warnings. The unedited variant reports whether the original audio was copied. Listen to the result to catch missed detections or recognizable word edges.

## Configuration

Set variables before starting the server. Matching `BANCUT_*` values override legacy `DUBCUT_*` settings read by `app/config.py`. Packaged launchers can override the source defaults listed here.

| Environment variable | Default | Meaning |
|---|---|---|
| `BANCUT_DATA_DIR` | `<repo>/data` | Root for `app.db`, per-project folders, and caches. Read at import time. |
| `BANCUT_FFMPEG` / `BANCUT_FFPROBE` | `ffmpeg` / `ffprobe` | Binary names or full paths. |
| `BANCUT_MAX_UPLOAD_MB` | `65536` | Maximum copied video size in MiB. Zero disables the video cap. Linked originals are exempt. |
| `BANCUT_MAX_JOBS` | `32` | Maximum outstanding jobs and submissions. Full queues reject new submissions with 429. |
| `BANCUT_API_TOKEN` | random per launch | For headless clients, set a private random value of at least 32 ASCII letters or digits before startup. The desktop generates its own credential. |
| `BANCUT_WHISPER_REVISION` | `536b0662742c02347bc0e980a01041f333bce120` for `small` | Override the Hub revision. Choose a trusted revision when switching models. |
| `BANCUT_WORKERS` | `2` | Upper bound for heavy jobs. |
| BANCUT_DISK_JOBS | 1 | Concurrent heavy disk jobs, subject to CPU and GPU limits. |
| BANCUT_MODEL_DIR | data/cache/huggingface | Whisper model root containing the hub folder. Keep overrides outside project and transfer storage. |
| `BANCUT_WHISPER_DEVICE` | `auto` (v0.2.0), `cpu` (v0.1.1) | v0.2.0 tries CUDA then CPU. Use `cpu` to skip GPU setup or `cuda` to require the GPU. Restart after changing. |
| `BANCUT_WHISPER_MODEL` | `small` | faster-whisper model name/size when ASR is installed. |
| `BANCUT_WHISPER_BATCH_SIZE` | `auto` | CUDA window limit, 1–8. Use 1 for sequential decoding. Auto permits up to six with tiny, base and small, one with other models. Does not invalidate checkpoints or cached transcripts. |
| `BANCUT_FAST_EXPORT` | `1` | Set to 0 to skip metering and use the previous dynamic normalization and encoder settings. |
| `BANCUT_NO_BROWSER` | unset | Run the Python launcher without a window until Ctrl+C. The Windows EXE always requests a window. |

## API overview

Follow [source setup](README.md#run-from-source). Send `Authorization: Bearer <token>` for direct API access. The protected schema is at `GET /api/openapi.json`. Public interactive documentation is disabled. Expect 401 for a missing or expired credential and 403 for disallowed hosts, origins or peers. Keep the server on loopback.

Multipart project imports and replacement transcripts require `multipart/form-data`. Both limit transcripts to 20 MiB during parsing. Copies also check available storage, including temporary space for multipart files. Raw video requests follow the configured video limit. Transfer chunks are limited to 8 MiB and ordinary JSON requests to 1 MiB. Oversized bodies return 413.

`{id}` below denotes a project ID unless the route refers to another resource. FastAPI validation errors return HTTP 422 with a list in `detail`. A blocked approval or preflight failure returns 422 with `detail.message` and an `errors` or `blocking` list.

| Method & path | Description |
|---|---|
| `GET /api/health` | Service version, Python/FFmpeg, ASR info, pipeline stages and cache stats. |
| `DELETE /api/cache-and-projects` | v0.2.1. Delete all projects, internal files, jobs and caches. Returns 204 or 409 for busy storage, active jobs or incomplete cleanup. Browser deletion requests must be same-origin. |
| `GET /api/cache/stats` | Cached audio, ASR and detection counts. |
| `GET /api/projects`, `POST /api/projects` | List summaries / upload a video with optional transcript (`file`, optional `transcript`, `title`, `description`, `mode`, `language_hint`) → `201 {project, job}`. |
| `POST /api/projects/video` (v0.1.1) | Raw video body for clean projects. Query parameters are `filename`, optional `title` and `language_hint`. Returns `201 {project, job}`. |
| `GET/PATCH/DELETE /api/projects/{id}` | Fetch preflight and the latest 20 renders, update settings or delete a project. With compact=true the studio gets marker times without decisions or detailed QC. |
| `POST /api/projects/{id}/analyze` | Resume or repeat analysis and retain matching decisions → `{job}`. |
| `POST /api/projects/{id}/transcript` | Upload a replacement transcript (up to 20 MiB) and queue analysis → `{job, cues, words}`. |
| `GET /api/projects/{id}/transcript` | Parsed cues and words. |
| `GET /api/projects/{id}/waveform` | Overview or visible range using `start`, `end` in seconds and `buckets` (1–4096). |
| `GET /api/projects/{id}/source` | Original source video. |
| `GET /api/projects/{id}/preflight` | Current preflight report (per-item status and per-variant readiness/blockers). |
| `PATCH /api/projects/{id}/slots/{slot_id}` | Edit keep/mute, notes and approval. Manual slots also accept timing, text, context, severity and language. |
| `POST /api/projects/{id}/slots` | Add a non-overlapping manual slot → `201` updated project. |
| `DELETE /api/projects/{id}/slots/{slot_id}` | Delete a manual slot → updated project. |
| `POST /api/projects/{id}/approve` | `{approved, approved_by, note}` — optional legacy endpoint. Rendering does not depend on it. 422 lists every blocking plan issue. |
| `POST /api/projects/{id}/render` | `{variant, quality, container, choose_destination, ui_language}` → `202 {render, job}` after preflight gating. v0.2.0 also accepts optional `video_encoder` (see [rendering performance](#rendering-performance)). |
| `POST /api/jobs/{job_id}/{command}` | Pause analysis or cancel queued and active analysis, preview or export. Returns 202 or 409. |
| `GET /api/jobs/{job_id}`, `GET /api/projects/{id}/jobs` | Job status and progress or the last 20 jobs for a project. |
| `GET /api/projects/{id}/renders/{render_id}` | Render record, outputs, QC report. |
| `GET /api/projects/{id}/renders/{render_id}/download/{kind}` | Download `video`, `srt`, `vtt`, `stem_original`, `stem_inserts` (historical only), `mix`, `qc_json`, or `qc_md`. |
| `GET /api/projects/{id}/captions?variant=edited\|clean\|adult` | Preview SRT/VTT captions for the current plan. Append format=srt or format=vtt for one format. |
| POST /api/transfers | Start a resumable copy with filename, size, title and language_hint. |
| GET, PUT, DELETE /api/transfers/{token} | Inspect confirmed offset, append a chunk with offset and sha256, or discard. POST to /finish verifies and imports. |
| POST /api/projects/link, POST /api/projects/{id}/relink | Native picker on loopback. Cancel returns 204. For a desktop drop, link accepts a one-use `drop_id` from the native window. |
| GET /api/projects/{id}/cues | Use variant=transcript, clean, edited or adult with offset, limit, at in seconds or search. |
| GET /api/projects/{id}/thumbnail | Cached JPEG. |
| POST, GET /api/projects/{id}/preview | Queue the optional playback copy, then stream it. |
| GET /api/projects/{id}/renders | Paginate by offset and limit. Individual record requests include all QC spans. |
| DELETE /api/projects/{id}/renders/{render_id} | Delete internal export files and remove the record. |

## Project layout

```text
app/
  access.py        Local session, origin checks, security headers and streaming request limits
  main.py          FastAPI app: endpoints, render preflight, static UI mount
  schemas.py       Request models and validators
  models.py        Shared Pydantic domain models (Project, Slot, RenderRecord, QCReport, ...)
  db.py            SQLite persistence (projects, jobs) in BANCUT_DATA_DIR
  jobs.py          Persistent local queue for analysis, previews and exports
  storage.py       Device budgets and linked media identity
  transfers.py     Resumable chunk uploads and final integrity checks
  previews.py      Paged cues, subtitle caches, thumbnails and playback proxy
  pcm.py           RIFF/RF64 readers for analysis and QC
  config.py        Paths, limits, allowed extensions, environment configuration
  ffmpeg.py        Probing, audio decode/extract, waveform, loudness/filter helpers
  analysis.py      Analysis pipeline: audio prep → transcript → detection → planning (with caches)
  transcripts.py   SRT/VTT/timed JSON parsing, word alignment helpers, SRT/VTT formatting
  asr.py           Local faster-whisper transcription
  asr_batch.py     Group compatible GPU requests across independent transcription windows
  profanity.py     RU/EN lexicon detection, pymorphy3 lemmatization, context rules
  destination.py   Local Save As dialog and video file publication
  planner.py       Detection grouping → slots, manual mutes, plan hash, approval
  textutil.py      Caption tidy-up, punctuation helpers
  preflight.py     Metadata/plan/timing/caption preflight per variant
  captions.py      Caption rewriting for variants
  render.py        Render pipeline: edits, filter graph, mix, video copy/NVENC, stems, QC
  lexicons/        profanity_en.json, profanity_ru.json
scripts/           launch.py, window.py, start-windows.ps1, build-windows.ps1, demo and verification tools
tests/             pytest suite with isolated temp state
web/               React + TypeScript + Vite review UI (source in web/src, build in web/dist)
data/              Runtime state created on first use and ignored by Git
BANCUT.exe         Windows desktop launcher (rebuild after every program change)
```

## Verification

**v0.7.0 published 2027-01-02.** [Build 53294174648](https://github.com/TheDragon69/BANCUT/actions/runs/53294174648) packaged [492c6cb](https://github.com/TheDragon69/BANCUT/commit/492c6cbade885d637a5f3d8a77d207ea48ab4be4). The Windows x64 installer and all three Ubuntu 24.04 x64 formats passed desktop authentication, drop listener registration, import button and shutdown checks. Both Linux architectures passed launcher and archive comparisons against their DEBs. The frontend and Windows launcher were rebuilt, 186 tests passed and three synthetic exports completed with the existing original-audio loudness warning. GitHub recorded [build provenance for all eight assets](https://github.com/TheDragon69/BANCUT/attestations/90090649). Read back the bilingual commit, annotated tag, both tagged guides, release title, notes and latest status. All eight public downloads matched the expected SHA-256 digests and the ZIP and tar.gz file lists matched the package manifests. Native ARM64 execution and interactive Linux file drops remain untested. Windows binaries are unsigned.

**v0.6.1 published 2027-01-02.** [Build 53261150269](https://github.com/TheDragon69/BANCUT/actions/runs/53261150269) packaged [d0c6463](https://github.com/TheDragon69/BANCUT/commit/d0c64630c65f0ac079b8d283d4f26045c7c405e8). The Windows x64 installer and Ubuntu x64 DEB and portable builds passed desktop launch and shutdown checks. Both Linux architectures passed launcher and archive comparisons against their DEBs. The Windows ZIP and both Linux archive formats contained the tested UI, scripts, backend and guides. Verified the bilingual commit, annotated tag, tagged guides, release notes, latest status and all eight public download URLs and SHA-256 digests. Native ARM64 startup and interactive Linux dialog checks remain open.

**v0.6.0 published 2027-01-01.** [Build 53163171914](https://github.com/TheDragon69/BANCUT/actions/runs/53163171914) packaged [a5fab81](https://github.com/TheDragon69/BANCUT/commit/a5fab81af91ec2dca61fb276e1640384eacdd5c6). Windows x64 installer startup and shutdown passed. Ubuntu x64 launched the DEB and both portable formats. Both Linux architectures passed launcher and archive comparisons against the DEBs. The Windows ZIP contained the launcher, backend, scripts and rebuilt UI. Verified the annotated tag, both tagged guides, bilingual GitHub text, all eight download URLs and SHA-256 digests, and latest release status. Native ARM64 and Linux GPU execution remain untested.

### Long stream speed check on 2027-01-01 · v0.6.0

In an isolated Windows test with a multi-hour recording, CUDA transcription took about six minutes and clean export with QC took about five. The stages ran separately. The earlier total was an estimate and the recording lacked manual labels. Grouped and serial decoding varied slightly. An alternating-language synthetic fixture gave the same words and times with both methods, and checkpoint replay needed no recognition.

The export retained the video payload, passed timing, loudness, peak and caption checks and left one sample-jump warning for listening review. The measured normalization path reserves 4 dB of headroom after a peak warning on the initial export. Native Linux, low-memory GPUs and subjective sound quality were outside this test.

All 155 tests passed. The Windows launcher loaded the rebuilt interface and shut down. The three smoke exports completed with only the original-audio loudness warning. English and Russian report labels and metering messages rendered correctly. Local guide targets, section links, example commands, eight download links against the v0.5.2 release, API health, OpenAPI and Linux launcher syntax were checked.

### Earlier source benchmarks on 2027-01-01

**Pre-release performance checks, 2027-01-01.** Compared the same benchmark script against the Python sources at `535a7ae` and the working tree in separate temporary libraries on Windows x64, Python 3.12.16. Run `python scripts/scale_benchmark.py --timeline --runs 9` and `python scripts/scale_benchmark.py --runs 30` from the repository root. Times below are in-process medians in milliseconds. They exclude HTTP, browser rendering, speech recognition and video encoding.

| Operation | v0.5.2 baseline | Before packaging |
|---|---:|---:|
| Detect words with a repeated bilingual vocabulary | 231.59 | 60.22 |
| Plan 600 detections with cues | 23.35 | 12.42 |
| Plan 120 detections without matching cues | 930.11 | 13.14 |
| Generate clean caption cues | 215.07 | 112.45 |
| Read 20 more pages of the same search after the first page | 19.134 | 0.014 |
| Build peaks and overview for 10 minutes of mono PCM16 | 29.30 | 8.98 |
| Pool six hours of stored peaks into 4,096 buckets | 10.90 | 2.41 |
| Open one compact project in a 100-project library | 33.87 | 25.42 |

The timeline fixture has 36,000 words and 7,200 cues. Repetition favors the lexical cache. The first search still scans all cues. The separate database fixture uses 2,400 detections and decisions per project. At 100 projects the compact open p95 was 47.83 → 42.04 ms. Median render progress writes varied from 5.64 to 7.07 ms in that comparison and from 7.89 to 7.05 ms at one project. The render write path was unchanged.

All 148 tests passed. The Windows desktop smoke check loaded the import control and shut down after the production web build and launcher rebuild. Final edited and clean smoke exports passed all QC checks. The unedited export retained the original audio with a loudness warning. A short synthetic English recording transcribed on CUDA with the installed small model restored all 21 words and timings with zero recognition attempts. Compared with the previous code, model input samples, peak files and overviews matched at six lengths including 601 seconds. Additional comparisons matched across 250 randomized bilingual transcripts, 750 caption variants, 2,000 waveform ranges, 10,000 spacing examples and 1,000 cues in each subtitle format. These tests do not establish end-to-end speed on real six-hour speech.

**v0.5.2 published 2027-01-01.** [Build 53127662636](https://github.com/TheDragon69/BANCUT/actions/runs/53127662636) packaged [a7c50ae](https://github.com/TheDragon69/BANCUT/commit/a7c50ae50e8811038f70ecf57cad6a6e551fadcc). The installed Windows x64 app started and closed successfully. Ubuntu x64 launched the DEB and both portable formats under Xvfb. Linux archives matched their respective DEBs. Native ARM64 startup remains untested. Verified the bilingual commit, annotated tag, notes, tagged guides, latest status and all eight public URLs and SHA-256 digests.

**v0.5.1 published 2026-12-31.** [Build 53027296490](https://github.com/TheDragon69/BANCUT/actions/runs/53027296490) packaged [02e85a2](https://github.com/TheDragon69/BANCUT/commit/02e85a2d350d652e5a5d6c2fd62493097230d6b5). Windows x64 passed installer startup and shutdown. Ubuntu x64 launched the DEB and both portable formats under Xvfb. Linux archive contents matched each architecture’s DEB. ARM64 was cross-compiled and inspected only. The production build, shell syntax checks, 134 tests and three smoke exports passed with an original-audio loudness warning. Verified the bilingual commit, annotated tag, release title, notes and tagged manuals. All eight public downloads matched the local SHA-256 manifest and both guides. GitHub marked v0.5.1 latest.

**v0.5.1 import and progress correction, 2026-12-31.** All 134 tests and the production TypeScript/Vite build passed. Tests covered English and Russian picker filters, invalid extensions, disguised text and an audio-only MP4. Tcl checks covered Windows and Linux filename patterns. Headless Chrome rejected an invalid drop and opened an uppercase MP4 through a simulated picker. Simulated extraction and transcription used the real job timer. Both languages showed the expected stage and control order at 1280, 720, 445, 375 and 320 px. Interactive native file selection and Linux desktop operation remain unverified.

**v0.5.1 studio, 2026-12-31.** Windows passed 131 tests, the production TypeScript/Vite build and the desktop launch and shutdown check. A WebView2 test used a simulated file drop, stubbed picker choices and transcription progress, checked English and Russian controls, rendered a MOV and relinked a moved original. Headless Chrome checked the layout at 1280, 720, 375 and 320 px. A separate local test transcribed synthesized English speech with the installed model, read a playback range and exported an MP4 with passing QC. The video stream hash matched the source, the project had no source copy or export WAVs, and deleting the project preserved the original and the selected output. Local links and anchors resolved, guide commands matched and both guides linked all eight v0.5.0 release assets.

**v0.5.0 release.** [Build 53016405889](https://github.com/TheDragon69/BANCUT/actions/runs/53016405889) produced all eight packages from [078bdd1](https://github.com/TheDragon69/BANCUT/commit/078bdd1763a0a4c3dec4b0d630ea61e7182fa0ed). The installed Windows x64 app passed version, launch, upload interception and shutdown checks. Ubuntu 24.04 x64 launched the DEB and both portable formats under Xvfb. The x64 and ARM64 Linux archives each matched the corresponding DEB application tree, including the native launcher. ARM64 was cross-compiled and inspected only. The Windows ZIP and both Linux ZIPs were checked against the tagged source and bundled interface. The bilingual commit, annotated tag, release title, notes and two tagged manuals were read back from GitHub. All eight asset names and SHA-256 digests matched before and after publication. Downloading each public URL without authentication reproduced the local digest. The [release](https://github.com/TheDragon69/BANCUT/releases/tag/v0.5.0) was marked latest on 2026-12-31.

### Long recordings on 2026-12-31 · v0.5.0

Tests used isolated Windows libraries with CUDA. Recognition used faster-whisper small, beam 5. Sampled resident memory includes child processes. CPU load and the reported GPU memory are system-wide. Some runs overlapped. Timings are local observations, with no release guarantee.

**Database.** Each synthetic database fixture held 2,400 detections and 2,400 decisions, about 1.16 MB as a legacy document. Measurements are p50 / p95 milliseconds over 30 calls in process, including the writer critical section through commit. The source route measures response construction. It reads no decisions or QC reports. The journal mode stays unchanged.

| Projects | List | Compact open | Source | Render progress write | Writer lock held |
|---:|---:|---:|---:|---:|---:|
| 1 | 0.78 / 0.90 | 47.08 / 73.25 | 0.83 / 0.99 | 9.35 / 17.22 | 9.34 / 17.20 |
| 10 | 1.56 / 3.92 | 49.66 / 85.68 | 0.71 / 0.87 | 8.60 / 14.02 | 8.58 / 14.00 |
| 100 | 7.77 / 8.90 | 56.51 / 94.53 | 0.75 / 1.05 | 9.32 / 14.75 | 9.30 / 14.73 |

**Studio.** With 7,200 generated cues, Edge mounted 60 rows and at most 454 elements. Cached tab switches took 28–57 ms across three checks. A cold switch reached 217 ms. Search, Home/End, time jumps, cue activation, full SRT copy, VTT download, Russian mobile layout and loading detailed QC on demand worked. A 22 s 4K long-GOP variable-frame-rate sample kept its duration in both the 960 × 540 preview and original-resolution export. Two sets of 12 pointer releases gave p95 first-frame latency of 1,004 / 1,015 ms on the original and 13 / 8 ms on the preview. Both selected frames within 83 ms of the requested time. A 40-step drag issued a single seek.

**Mix and storage.** On a 120 s 48 kHz stereo test signal, three-run medians were 0.133 s to write PCM, 3.625 s to normalize, 2.314 s to encode AAC and 0.433 s to scan. The old expression took 0.801 / 0.899 s for 6 / 600 mutes. Streaming gain blocks took 0.164 / 0.166 s. Tests compare overlapping fades across a block boundary. FFmpeg wrote stereo files of 4,294,848,114 bytes as RIFF and 4,295,040,114 bytes as RF64. Seeking through the last sample and FFprobe duration checks passed. The 100 GB test used a padded 4K file, a simulated picker and stub recognition. Hashing and linked import took 89.89 s. The last range was readable and project deletion preserved the moved original. Separate devices and insufficient space were simulated.

**Long recording.** A multi-hour input passed copied and linked analysis with CUDA. Repeated recognition produced slightly different text and detection counts. No manually labeled reference was available. Warm runs reused the cached audio and recognition. The separate transfer test verified pause, resume and content checks with simulated recognition.

**Real export.** Dating audio by sample count and disabling AAC noise substitution resolved timing and peak issues observed in early tests. The final output passed video, duration, audio clock, loudness, peak and caption checks. A sample-jump warning remained near an original transient. Sampled video frames matched and the audio showed no measurable lag in the sampled regions.

**Labeled speech.** Short synthesized Russian, English and mixed clips had 15, 21 and 36 reference words. All matched after case and punctuation normalization on CPU, CUDA and after injected GPU failure followed by real CPU retry. The mixed clip took 8.08 s on CPU and 0.70 s on CUDA. Without the trailing-language retry the mixed clip lost 21 words. Beam 1 and batch size 2 did not recover them, and batching shifted timings on single-language clips. Keep beam 5 and prefetch just one window.

**Six-hour fixture.** A 160 × 90, 1 fps video included that mixed speech at the start, across a ten-minute window boundary near the middle and near the end, a four-second packet gap and long silence. Real CUDA recognition found 108 words and all 9 expected detections, up from 66 words and 5 detections before the retry. Cold and cached analysis took 54.19 s and 85 ms. Peak RSS was 945 MiB. A timed JSON correction and clean export without retained WAVs gave 709.58 s mixing and muxing plus 68.27 s QC, −15.8 LUFS, −4.0 dBTP and all seven checks passing. This run preceded the final AAC encoder option. Three sampled frame hashes matched with zero measured audio lag and silent mute centers. Dense six-hour human speech, listening tests, physical drive removal and Linux remain open.

Run these from the repository root with the project environment active. The streaming benchmark uses a new temporary library and copies the input once per run. Pass `--output` with a new directory to retain it. Use `BANCUT_MODEL_DIR` to reuse an installed model. Optional `psutil` enables CPU and RAM sampling with GPU readings when `nvidia-smi` is available.

```sh
python scripts/scale_benchmark.py
python scripts/scale_benchmark.py --audio
python scripts/stream_benchmark.py recording.mp4 --runs 2 --render
```

### Published packages and prior checks

**v0.4.0 release.** [Build 52933862550](https://github.com/TheDragon69/BANCUT/actions/runs/52933862550) packaged `51ea6a9`. Windows x64 passed installation, desktop launch, request interception and shutdown checks. Ubuntu 24.04 x64 launched the DEB and both archives under Xvfb. Linux x64 and ARM64 archive contents matched the respective DEB trees. ARM64 was cross-compiled only. Verified the annotated tag, bilingual notes, both guides and all eight published URLs and SHA-256 digests. Local smoke renders passed with an original-audio loudness warning.

**v0.4.0 development checks.** A synthetic six-hour, 160 × 90 H.264 fixture with supplied timings contained 50,400 words, 7,200 cues and 3,600 detections. Headless Chrome on Windows displayed 17 grouped markers at 741 px. Drilling into a 9.36-second view showed two separate markers. Seeking, panning to 14,000 seconds, range requests and service shutdown worked. This checks timeline behavior only. The automated gap fixture places a tone at 15 seconds after a five-second packet gap and checks alignment and suppression in the exported stem.

**v0.3.0 Linux packaging revision 1.** The six v0.3.0 Linux downloads come from [build 52896757973](https://github.com/TheDragon69/BANCUT/actions/runs/52896757973) at `380329f`. The two Windows downloads and v0.3.0 tag remain at `9b5aa94`. All eight GitHub SHA-256 digests and both guides’ download URLs matched. ZIP, tar.gz and DEB had identical 39-file trees per architecture. Ubuntu 24.04 x64 loaded the import control and shut down for each format under Xvfb. ARM64 was cross-compiled and inspected only.

**Original v0.3.0 release checks.** [GitHub Actions](https://github.com/TheDragon69/BANCUT/actions/runs/52892875783) built commit `9b5aa94` and verified installed desktop startup, import control loading and shutdown on Windows x64 and Ubuntu 24.04 under Xvfb. All five original package SHA-256 digests matched the build outputs.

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

- **Tests** use temporary state, generated media and mocked ASR paths. They cover uploads, transcripts, detection, planning, cache sharing, checkpoints, packet gaps, preflight, destinations, caption rewriting, downloads and rendering.
- **Smoke** exercises the in-process HTTP API with an 8-second H.264/AAC clip and supplied bilingual SRT. It configures edits, renders all three variants and checks captions, outputs and status. Passing this test does not require every QC check to pass.
- **Benchmark** uploads the same clip and supplied subtitles into fresh projects. The first run uses an empty cache by default. Later runs reuse it. Compare p50/p95, cache hits, and warnings. Both scripts accept `--quality`, `--video`, `--keep` and `--data-dir`. They create temporary data by default. Benchmark also accepts `--duration`, `--json` and `--out file.json`. A custom video still uses demo subtitle material.
- **Interface** uses `tsc --noEmit` and Vite. Check the served production bundle after UI edits. For UI-only development, `npm run dev` listens on `127.0.0.1:5173` without CORS or an API proxy. Test integrated changes with the rebuilt desktop bundle.

### Historical results on 2026-12-30

**Unreleased render and subtitle update.** Windows with CUDA, FFmpeg 9.0.2. All 123 tests passed including an actual NVENC export, simulated hardware failure, identical concurrent imports and millisecond fade comparisons. The hardware test skips when NVENC is unavailable. The production web build passed. A browser check covered both languages, cached CUDA transcription and GPU export with the file picker redirected to a test path. The six-second H.264 export passed QC. Three-variant offline smoke passed with warnings for placeholder voices, speech fit, unavailable back-ASR weights in the isolated cache and original loudness. The three-run placeholder benchmark measured median analysis, clean and edited times of 132, 1,106 and 955 ms.

Local comparison with the prior working tree, synthetic 60 s 320×180 H.264/AAC at 25 fps, 240 adjacent muted words in one cue, API request through job completion including QC. Median copy export fell from 5.71 to 3.53 s across three runs each. Two NVENC conversions took 4.09 and 4.07 s. All original audio stems had identical SHA-256 hashes. Copy remains the default because it was faster and avoids generational loss. In a separate three-run test with 12,000 words and 3,000 cues, median timed JSON import fell from 1.14 to 0.098 s and local transcript GET from 19.9 to 4.2 ms. These timings do not measure speech inference. A separate six-second speech import used CUDA and returned 16 words, with identical counts on a cache hit. Longer and more diverse recordings still need evaluation.

**CUDA development checks.** 116 tests, the production web build and the three-variant offline smoke test passed. Smoke reported warnings for placeholder voices, unavailable back-ASR weights in its temporary cache, fit and loudness. A fresh Windows environment ran a short sample on CPU after a missing cuBLAS error and on GPU after automatic setup. A browser upload with real recognition verified the progress label, transcript device and English/Russian cache labels. A separate two-window CUDA check recognized 32 words in two short speech samples separated by silence, with the final word ending at 607.16 s.

Windows with CUDA, faster-whisper 1.2.1, CTranslate2 4.9.5, cuBLAS 12.9.2.10, warm `small` model, 64.69 seconds of synthetic English speech. Two uncached transcription runs took 2.17 and 1.87 seconds on CUDA FP16 (151 words), 16.12 and 18.50 seconds on CPU INT8 (152 words). Another CPU transcription was running throughout. These are sample times under load, with no accuracy or long-recording guarantee. Batching dropped words on a separate repeated-speech sample and remains disabled. On a synthetic 12,000-word timeline with 240 detections, a single local comparison measured planning at 334 then 70 ms and caption rewriting at 536 then 62 ms after indexing.

Version 0.1.1 passed 109 tests and the web build. A padded MP4 of 4,294,989,486 bytes passed streamed import and probing with job submission stubbed. A six-hour synthetic WAV produced 480 waveform buckets and 36 ASR windows, with a simulated last word ending at 21,600 s. The cached small model recognized speech after 600 s in a separate sample. A full six-hour speech recognition and export run remains unverified.

Windows, application `69f973a`, placeholder tones, final quality, model downloads disabled for this run (`HF_HUB_OFFLINE=1`). All 106 pytest tests passed. Smoke found four detections in three slots. All three jobs finished, and the clean captions had no flagged terms. QC warned about placeholder synthesis, back-ASR, clean timing/fit and original loudness. TypeScript and the production build passed using installed dependencies and a temporary output directory.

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
| 0. Evaluation and rights | Synthetic fixtures exist. | Assemble 100 authorized RU/EN clips spanning formats, accents, noise, music and overlap. Label words and timings. Document permissions, retention, cost and evaluation criteria. |
| 1. Core workflow | The local API and studio cover editing. Source adds deletion with cache tracking and a full library reset. v0.2.0 puts clean export beside the preview and adds waveform scrubbing. Version 0.1.1 adds long imports and windowed ASR. | Check keyboard and dense marker navigation across browsers. Run the corpus and a six-hour recording with real bilingual speech through analysis, correction, export and QC. Measure disk use and missed or repeated words near window boundaries. |
| 2. Quality and speed | Source groups compatible CUDA requests and meters long muted mixes before choosing normalization. | Compare serial and grouped recognition on labeled RU/EN speech. Check peak levels and listen across different gain and loudness ranges. Validate Linux GPU setup, low-memory fallback, variable frame rates and 4K exports across drivers. |
| 3. Product delivery | v0.2.1 uses browser launch. v0.3.0 adds desktop windows on Windows and Linux. | Test native ARM64 startup, file manager launch, Save As, cancel, overwrite protection, upgrades and removal on clean desktops. Verify hosted build attestations and sign Windows binaries when a trusted code-signing certificate is available. Recheck dependency locks, model revisions and media decoders regularly. |
| 4. Ongoing tuning | The v0.6.0 timeline benchmark isolates detection, planning, caption generation, repeated search and waveform costs. | Compare these timings and peak memory on varied, dense six-hour recordings and on Linux. Track regressions against a fixed corpus and native-speaker ratings. |

Version 0.5.0 implements [audit items 5–12](https://github.com/TheDragon69/BANCUT/blob/v0.4.0/FIX.md). See the [measurements](#verification). Keep the disk limit conservative and beam size at five until a broader labeled corpus demonstrates equivalent timing and recall. Continue testing real six-hour bilingual footage, Linux GPU and desktop playback, cross-volume exports and device disconnects. Check file manager drops, video filters in native dialogs, pause and relink on both desktop backends. Validate dense speech, clicks and final peak levels by listening before setting release budgets.

### Evaluation goals

| Proposed target | Evidence outstanding |
|---|---|
| Warm p95 ≤ 30 s for a 60 s 1080p single-speaker clip on a mid-range GPU | Full pipeline with real speech and a documented GPU baseline |
| Mean opinion score ≥ 4.0/5 and jarring artifacts < 2% | Blinded listening by native speakers with consistent scoring |

### Engineering options under consideration

- **Recognition and context.** Evaluate overlapping 10–30 s speech chunks, batching, larger Whisper models and language-specific forced alignment. Compare a context classifier such as XLM-R or ruBERT against the current rules. Use separate RU/EN error sets for homographs, inflections and mixed speech.
- **Performance.** Profile before moving hot paths to Rust or C++. Compare GPU window limits and memory use on smaller devices. Assess targeted alignment, selective separation, quantization and warm model workers when justified by the measurements.
- **Deployment.** Live input, external thumbnail scanning, user accounts, multi-tenancy, distributed queues, PostgreSQL, object storage, worker scaling, tracing and cost tracking are outside the current desktop implementation. Revisit only with a deployment requirement.

Process authorized material and limit retention of media and transcripts. Review noisy or overlapping speech manually. Model accuracy and moderation outcomes can change. A successful export cannot guarantee platform acceptance.

## Change history

For each program update, revise the affected sections above, both GitHub guides and the bilingual changes in [info.md](info.md). Leave the version to the owner. Add an entry here with date, version or unreleased status, changes, migration needs, verification and outstanding gaps. Keep previous entries and distinguish released behavior from work in progress.

| Date | Revision | Change and verification |
|---|---|---|
| 2027-01-02 | [v0.7.0 published](https://github.com/TheDragon69/BANCUT/releases/tag/v0.7.0) | Fixed Linux startup and desktop drop registration under the existing script policy. Added a guarded retry for corrected, untagged release commits. No migration from v0.6.1. Windows and Ubuntu x64 launches and all eight [package checks](#verification) passed. Native ARM64 startup remains untested. |
| 2027-01-02 | Unpublished builds | Both [v0.6.2](https://github.com/TheDragon69/BANCUT/actions/runs/53292749601) and the [first v0.7.0 attempt](https://github.com/TheDragon69/BANCUT/actions/runs/53293453423) passed Windows and failed Ubuntu's desktop launch check. Neither run created a tag or release. |
| 2027-01-02 | v0.7.0 · security and privacy | Added private desktop sessions, request and queue limits, restricted media input, export metadata removal, private default folders and verified setup downloads. Hardened the publisher, package contents and workflow permissions. No library migration. Direct API clients need a token. Existing exports and v0.6.1 packages remain unchanged. Rebuilt the UI and Windows launcher. Windows desktop authentication, the headless schema and all 184 tests passed. Three synthetic renders completed with the existing original-audio loudness warning. MP4, MOV and WebM export checks removed the test tags. Verified dependency resolution for Windows x64 and Linux x64 and ARM64, workflow syntax, guide links, the candidate Git tree and a staged Windows ZIP. Secret and package advisory scans returned no findings for the checked tree and local environments. See the final [hosted checks and limitations](#verification). |
| 2027-01-02 | v0.7.0 · maintainer tools | Added the [Windows publisher](#windows-publisher) and concise bilingual release notes. No studio or data changes. An isolated Windows checkout passed the build, launch, 169 tests, three smoke exports and a push to a local bare remote. Original audio retained its loudness warning. Checked workflow syntax, guide links, Windows ZIP contents and simulated GitHub responses. The first successful hosted publication was v0.7.0. |
| 2027-01-02 | Privacy maintenance | Replaced personal Git identities with the GitHub private address under a one-time owner exception. The 32 branch commits and eight annotated tags retained their messages and file trees. Commit links now refer to equivalent revisions. Existing clones need to resync. Summarized benchmark details and corrected three release descriptions. Verified all 78 asset URLs and digests. Enabled repository rules for branch and tag protection, secret scanning with push protection and dependency alerts. No package or library migration. Earlier copies and GitHub-managed references may persist. |
| 2027-01-02 | [v0.6.1 published](https://github.com/TheDragon69/BANCUT/releases/tag/v0.6.1) | Published eight [verified downloads](#verification). Upgrade the whole app. No migration from v0.6.0. Native ARM64 startup remains untested. |
| 2027-01-02 | v0.6.1 | Localized the cache and project deletion dialogs and clarified which files remain. Restart the updated studio. No data migration or API changes. All 155 tests, the production UI build, Windows launcher startup and shutdown, Linux shell syntax and guide checks passed. All three smoke exports completed. Only the original audio triggered a loudness warning. Edge checks with temporary projects covered both languages, library and Settings deletion, filtered cleanup, cancellation, focus return and a long title at 320 px. Native Linux dialogs remain untested. |
| 2027-01-01 | [v0.6.0 published](https://github.com/TheDragon69/BANCUT/releases/tag/v0.6.0) | Verified all eight [packages](#verification). Upgrade the whole app. No migration from v0.5.2. Native ARM64 remains untested. |
| 2027-01-01 | v0.6.0 | Packages the stream, review and storage improvements below for Windows and Linux. No migration from v0.5.2. The [long recording test](#verification) took about eleven minutes and retained one sample-jump warning. Native ARM64 and Linux GPU testing remain open. |
| 2027-01-01 | Unreleased after v0.5.2 · long streams | Grouped compatible CUDA decoding requests, added partial progress, measured the muted mix before selecting normalization and separated the loudness estimate from encoding. No migration or reanalysis required. [Checks](#verification) covered 155 tests, real CUDA analysis, checkpoint replay, full MP4 export, production web build, Windows desktop launch and shutdown, and bilingual guide links. Clean and edited smoke exports passed. The unedited smoke export retained its original loudness warning. Labeled long-form recall, listening tests and Linux GPU behavior remain open. |
| 2027-01-01 | Unreleased after v0.5.2 | Indexed word context, reused detection and search results, simplified subtitle parsing and SQLite reads, reduced waveform allocations and skipped PCM reads for restored windows. No migration or reanalysis required. [Checks](#verification) covered 148 tests, three exports, CUDA checkpoint replay, comparative benchmarks, the production build and Windows startup and shutdown. Linux shell syntax and guide links passed. Native Linux and long real speech remain untested for these changes. |
| 2027-01-01 | [v0.5.2 published](https://github.com/TheDragon69/BANCUT/releases/tag/v0.5.2) | Published eight [verified downloads](#verification). No migration from v0.5.1. Update the whole application. Native ARM64 remains untested. |
| 2027-01-01 | v0.5.2 | Removed the 540p preview creation button in both languages. Existing previews remain playable. No migration. All 134 tests, production build and Linux shell syntax checks passed. Three smoke exports finished with an original-audio loudness warning. Recompiled BANCUT.exe and verified desktop startup and shutdown. Reproduced stale WebView2 HTML, then verified the new bundle and absence of the button on an existing Timeline in English and Russian. Video playback and Linux remain untested. |
| 2026-12-31 | [v0.5.1 published](https://github.com/TheDragon69/BANCUT/releases/tag/v0.5.1) | Published eight [verified downloads](#verification). No migration from v0.5.0. Back up the library before updating. Finish paused copies first or reopen the original. Native ARM64 and interactive Linux imports remain untested. |
| 2026-12-31 | v0.5.1 · video selection and progress | Restrict the picker and drops to supported video files. Restore stage labels, remaining time before Pause and percentage after Cancel. Device and window counts stay hidden. No migration. [Checks](#verification) covered 134 tests, production build, filter patterns and bilingual progress layout. Interactive picker and Linux desktop checks remain open. |
| 2026-12-31 | v0.5.1 · studio controls | Open originals in place through one import button or a desktop drop. Hide device and window counts during transcription. Keep the video stream and discard the temporary export mix after QC. No migration from v0.5.0. Existing copies and exports stay intact. Complete pending transfers in v0.5.0 before switching. [Checks](#verification) covered 131 tests, the production build, Windows UI, local transcription, MP4 and MOV. Linux desktop drops and manual file dialogs remain unverified. |
| 2026-12-31 | [v0.5.0 published](https://github.com/TheDragon69/BANCUT/releases/tag/v0.5.0) | Published eight [verified downloads](#verification). Close the old version and back up the data directory before automatic SQLite conversion. Restore the backup to downgrade. Re-run automatic analysis to apply recognition changes. Windows and Ubuntu x64 startup passed. Native ARM64, installer upgrades and six hours of real bilingual speech remain untested. |
| 2026-12-31 | v0.5.0 · stream audit 5–12 | Split SQLite storage, paged cues and history, added 540p previews, resumable import and linked originals, persistent jobs, RF64 and space checks, streaming gains, AAC and clock fixes, and mixed-language recovery. Back up the full library before automatic migration. Restore that backup to downgrade. Reanalyze automatic transcripts as needed. [Verification](#verification) includes 130 tests, the production build, Edge, three short benchmarks, offline smoke (original loudness warning), 4K seeking, a 100 GB fixture, a six-hour synthetic export and a multi-hour export with a click warning. Real six-hour labeled speech, listening checks, physical drive failure and Linux remain unverified. |
| 2026-12-31 | [v0.4.0 published](https://github.com/TheDragon69/BANCUT/releases/tag/v0.4.0) | Published eight [verified packages](#verification). Back up the library, reanalyze older automatic transcripts and retry missing imports. No database conversion. Native ARM64 and full six-hour processing remain unverified. |
| 2026-12-31 | v0.4.0 · Windows large file crash | Disabled WebView2 request interception after two identical out-of-memory reports. Added import percentage, playback loading feedback and retry. Restart from source and reimport a missing project. No data migration. Checked the Windows desktop smoke test with and without the fix, production build and sequential playback of generated one-minute and multi-hour files. Upload progress and seeking near the end worked. 106 tests passed. Checked simulated buffering, player retry and invalid upload feedback. Recognition was stubbed. Real high-resolution playback and Linux remain unverified. |
| 2026-12-31 | v0.4.0 · stream audit 1–4 | Removed bleeps and speech insertion/replacement. Aligned analysis and mixing, added clock QC, window checkpoints, pause/cancel and restart recovery, plus zoom, panning, grouped markers and waveform detail. No manual database migration. Review converted edits and rerun old automatic transcripts. 106 tests passed, including 600 separate mutes and a late audio start. The production UI build, smoke renders, three short benchmark runs and synthetic six-hour timeline passed on Windows. The unedited smoke export warned about original loudness. Full-length real ASR/export and Linux remain unverified. Interrupted renders need a new export. Items 5–12 are listed in [FIX.md](https://github.com/TheDragon69/BANCUT/blob/v0.4.0/FIX.md). |
| 2026-12-31 | v0.3.0 release documentation | Restored the v0.2.0 title and bilingual notes format. Updated both manuals with installation, architecture selection and upgrade instructions. Checked guide links, setup commands and download URLs against the release. No software or data migration. The original tag retains earlier manuals, so the release links use the revised documentation commit. |
| 2026-12-31 | v0.3.0 Linux packaging revision 1 | Supersedes both earlier archive layouts. One launcher plus the application tree for ZIP, tar.gz and DEB on amd64 and arm64. Extract into a fresh directory or upgrade via APT. No data migration. Repaired the release text on GitHub and recorded the UTF-8 bilingual commit rule. Published all six Linux packages after [verification](#verification). Shell syntax, workflow parsing, 131 tests and three offline renders passed with QC warnings for test voices, fit, back-ASR and loudness. Verified bilingual release text and commit subjects on GitHub. Native ARM64 and graphical file managers remain unverified. |
| 2026-12-31 | Linux archive correction for v0.3.0 | Replaced the two-script archive layout with one Linux x64 executable in each archive. Existing data directories remain valid. No migration. Use the DEB for ARM64. Local shell syntax and workflow checks passed. Published both replacement archives from `94d3639` after [Ubuntu checks](https://github.com/TheDragon69/BANCUT/actions/runs/52894735142) verified single-file contents, permissions, identical executables, first launch and repeat startup under Xvfb with the import control loaded. Verified both SHA-256 digests on GitHub. Windows, DEB and the original tag remain unchanged. Graphical file manager behavior varies. |
| 2026-12-31 | Desktop launch (v0.3.0) | Replaced the batch entry point with a Windows GUI executable, added WebView2 and GTK windows, desktop shortcuts, library locking, shutdown and package UI checks. Stop the old service first. No project or cache migration. Windows UI inspection, automated EXE launch and shutdown from source and a fresh ZIP, 131 tests, production web build, local guide links, release filename comparison, Linux shell syntax and three-variant offline smoke passed. QC warned about test voices, fit, back-ASR and loudness. Published five packages after Windows and Linux desktop checks. Installer upgrades and interactive export in the embedded player remain unverified. |
| 2026-12-31 | Library cleanup and release preparation | Removed top navigation and added confirmed deletion per row. Clear Cache deletes all projects and caches together, superseding source-only cleanup. Analysis and synthesis track cache ownership. No manual migration or automatic deletion. Restart the source server and refresh the browser. Version 0.2.1 includes these changes. All 129 tests and the web build passed, covering rendered files, shared cache, legacy cleanup and locked-file retry. Isolated Chrome checks covered EN/RU at 1280, 375 and 320 px, cancellation, single deletion and resetting a filtered list followed by reload. Locked files can leave partial cleanup. Linux and multiple server processes were not tested. |
| 2026-12-31 | [v0.2.0](https://github.com/TheDragon69/BANCUT/releases/tag/v0.2.0) | Set the app and UI version to 0.2.0 and combined the new studio, CUDA recognition, NVENC and performance changes for Windows and Linux. Upgrade after current jobs finish, restart BANCUT and refresh the browser. No project or cache migration. See [verification](#verification). Linux GPU and full six-hour workflows remain unverified. |
| 2026-12-31 | v0.2.0 development | Redesigned the bilingual library, player, export controls, project tabs and voices. Refresh after updating the source build. No API, database or cache migration. Production build, 123 tests, offline smoke with QC warnings and guide links passed. Chrome checks at 320–1440 px covered import, search, transcript replacement, keyboard and drag seeking, cleanup, encoder selection, tab state, preflight and export history. Used isolated data, simulated cancellation and blocked playback, and redirected a test export to project storage. The native dialog, other browsers, Linux and long-form performance were not retested for this change. |
| 2026-12-30 | v0.2.0 development | Hash during import, share analysis and waveform work, index JSON cue matching, streamline transcript reads and polling, skip inactive fades, reuse QC work and offer H.264 NVENC. Finish active jobs, restart the source server and refresh the browser. No migration or cache clearing. 123 tests, production build, browser export, demo generation, smoke with QC warnings, [benchmarks](#verification) and guide link checks passed. GPU conversion is lossy and requires NVENC. Linux GPU, 4K and full six-hour workflows remain unverified. |
| 2026-12-30 | v0.2.0 development | Automatic CUDA transcription and back-ASR, Windows cuBLAS setup, per-section progress, device and cache labels, indexed text processing. Finish active jobs, restart from source and refresh the browser. No data migration or cache clearing. 116 tests, build, smoke with QC warnings, clean Windows setup, CPU fallback, GPU speech and browser checks passed. See [measurements](#verification). Linux GPU and full long-form accuracy remain unverified. |
| 2026-12-30 | [v0.1.1](https://github.com/TheDragon69/BANCUT/releases/tag/v0.1.1) | Removed the default video cap, streamed studio uploads, bounded waveform and ASR reads and extended loudness QC. Restart and refresh, no data migration. Explicit caps remain. Tests, build, large import and timing checks passed. Windows and Linux only. Hosted setup passed for both platforms. Local smoke passed with QC warnings for placeholder speech, fit and loudness. Full six-hour export still needs validation. |
| 2026-12-30 | Documentation | Consolidated design, status, roadmap and engineering reference. Added the Russian guide. No application or data migration. See [verification](#verification). |
| 2026-12-30 | [v0.1.0](https://github.com/TheDragon69/BANCUT/releases/tag/v0.1.0) | Published seven assets for Windows, Linux and macOS after hosted setup checks. |
| 2026-12-30 | `69f973a` | Choose the destination before rendering. Fade detected words individually. Existing projects can change the audio cleanup default in Settings. |
| 2026-12-30 | `ef8d443` | Simplified the studio to a single clean export and timeline markers. Kept the API variants. |
| 2026-12-30 | `e20aa42` | Initial bilingual studio, automatic transcription and Windows launcher. |
