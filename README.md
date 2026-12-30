# BANCUT — RU/EN speech cleanup

BANCUT detects Russian and English profanity, fades the flagged words in the soundtrack and removes them from captions. The local studio produces one final video. FFmpeg copies the original picture without adding a watermark or overlays. Watermarks already in the source picture are preserved.

The long-term design and roadmap live in [PLAN.md](PLAN.md); what is implemented versus deferred is tracked in [STATUS.md](STATUS.md).

## Highlights

- **Span-level editing** — only detected spans are rewritten; the rest of the original performance, music, and ambience is preserved. Video is always streamed through with `-c:v copy`.
- **Video-only upload** — selecting a file starts local transcription, detection and edit planning automatically.
- **One clean export.** New studio projects use gradual muting and omit flagged words from SRT/VTT captions. The audio cleanup setting also offers bleeps and clean substitutions.
- **One Preflight panel.** Analysis coverage, audio timing, captions, metadata and applicable speech checks are evaluated for the final export.
- **Timing fit, not brute force** — each span picks the first rate that fits (0% → +16% → +32% on final renders), then applies at most +10% pitch-preserving tempo stretch. Natural, short, fitted, and too-long spans are reported in QC.
- **Content-hash caching & parallel synthesis** — audio prep, transcript parse, detection, and TTS takes are cached on disk by content; TTS spans synthesize in parallel and share takes for identical keys.
- **Voices & consent records** — built-in SAPI (offline Windows), Edge Neural (network), and an offline placeholder tone fallback; custom voices and cloned/real voices require a valid consent record before approval and render.
- **Review UI included** — a React + TypeScript studio (built to `web/dist` and served by FastAPI at `/`) with source player + waveform timeline, clickable detection markers, preflight/render panel, QC viewer, captions preview, transcript browser, and voice/consent manager.
- **Automated QC** — voice consent, video-copy verification, loudness (LUFS), true peak, duration drift, speech fit / first-candidate fit rate, provider warnings, edit-boundary click check, caption check, and optional back-ASR intelligibility.

## Start on Windows x64

1. Extract the complete project into a writable folder. Keep `web/dist` and `scripts` alongside the launcher.
2. Double-click **[BANCUT.bat](BANCUT.bat)**. The first run needs internet access and may take several minutes. Leave the window open until the studio opens in your browser.
3. Use the same file next time. Press **Ctrl+C** in the original window to stop the server.

The launcher uses uv to find or download Python 3.12 and installs the packages, including faster-whisper, in `.bancut/venv`. It downloads missing uv and FFmpeg tools into `.bancut/` without changing the system PATH. The bundled interface needs no Node.js installation. Speech recognition downloads its model on first use. Edge voices also require internet access.

If the browser does not open, use the address printed in the window. The studio uses the first available local port from 8000 through 8009. To reset setup, close BANCUT and remove only the generated `.bancut` folder. Projects remain in `data/` by default.

## Manual setup requirements

- Python 3.12 recommended for the bundled speech recognition dependencies. The studio needs a local desktop and Python's Tkinter module to open the Save As dialog.
- FFmpeg and ffprobe on `PATH` (FFmpeg 6+; tested with 9.0)
- Windows for the built-in SAPI voices (`powershell` + `System.Speech`); other platforms can use Edge TTS or the placeholder tone fallback
- Node.js 20.19+ / 22+ only if you rebuild the review UI (a built `web/dist` is already present)
- Local speech recognition is included in `requirements.txt`. The first run downloads the multilingual model to `data/cache/huggingface`.
- Network access for initial downloads and Edge Neural voices (`edge-tts` is in `requirements.txt`)

## Manual start

```powershell
# 1. Install Python dependencies
python -m pip install -r requirements.txt

# 2. Run the server (serves both the API and the built review UI)
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Use **EN** or **RU** in the header to change the interface. BANCUT remembers the choice in this browser. The project language hint still controls speech analysis independently.

Existing `DUBCUT_*` environment variables remain supported. Matching `BANCUT_*` settings take precedence.

Open <http://127.0.0.1:8000> for the review studio, or <http://127.0.0.1:8000/docs> for the generated OpenAPI reference. Runtime data lives under `data/` by default (`BANCUT_DATA_DIR` overrides it).

### Rebuilding the UI

```powershell
cd web
npm install
npm run build   # tsc --noEmit && vite build -> web/dist
```

For UI development, run `npm run dev` (Vite on <http://localhost:5173>, proxying `/api` to `127.0.0.1:8000`).

### No clip handy?

Generate a synthetic 8-second H.264/AAC clip with an English + Russian SRT that exercises the whole pipeline:

```powershell
python scripts/make_demo_clip.py --out demo.mp4 --srt demo.srt
```

Upload `demo.mp4`, then use the Transcript tab to upload `demo.srt`. The sample has four detections across three cues.

## Using the studio

1. **Choose a video.** Set an optional title or language hint before selecting the file. Transcription and analysis start automatically.
2. **Check the timeline.** Select a marker to jump to the original audio at that time. The Transcript tab accepts corrected timings and wording. Captions previews the cleaned SRT and VTT.
3. **Set the format.** After Preflight is ready, select a format or leave it on Auto.
4. **Select Render to…** Choose a filename and folder in the native Save As dialog. Save starts the render and Cancel leaves the queue unchanged. Keep BANCUT running until the render finishes. The browser can be closed after the job starts.

FFmpeg writes a temporary video in the selected folder. Once rendering and quality checks finish, the video takes the selected name. A failed render leaves an existing destination intact. The studio keeps the filename in history and stores captions, audio and reports in the project. The final video stays in the selected folder, even if you delete the project. Older project-stored renders still have a download link.

**Gradual mute** is the default for new studio projects. For an older project using bleeps, choose **Settings → Audio cleanup → Gradual mute** and save. The source fades to 40% amplitude at each word boundary, then fades to silence over the first quarter of the word (up to 100 ms). The end mirrors the beginning. Each word gets its own fade even when two words touch. The edges can be recognizable. Bleeps and clean substitutions still mask the full interval.

The player always previews the original source. Detection depends on the accuracy of the transcript, word timings and lexicon.

### API compatibility and output formats

The studio only shows clean final renders. Existing scripts can still explicitly request the following outputs through the API. Omitting `variant` and `quality` selects `clean` and `final`. The table describes standard API renders. A local studio request sets `choose_destination: true` to open the native dialog for a final clean video. Cancel returns HTTP 204. On success the record has `export_filename` and `outputs.video` is null because the file lives outside the project. The API does not accept a filesystem path from the browser.

| Variant | Audio | Outputs |
|---|---|---|
| `edited` | Per-slot `action`: `dub`/`insert` synthesized, `bleep`/`mute`/`substitute` replace or mask the span, `keep` untouched. Original audio gets loudness-normalized. | `video`, `srt`, `vtt`, `stem_original`, `stem_inserts`, `mix`, `qc_json`, `qc_md` |
| `clean` | Mute, bleep or clean substitution with matching captions. Kept detections and flagged replacements are muted. | same as edited |
| `adult` | Original audio stream copied bit-for-bit; original captions kept. | `video`, `srt`, `vtt`, `qc_json`, `qc_md` (no audio stems/mix) |

Because the video stream is copied, the container must be able to carry the source codec. `auto` picks `webm` for VP8/VP9/AV1 sources and `mp4` otherwise; asking for WebM with an H.264 source is rejected with an explanation. `draft` renders synthesize fewer alternate takes (skips the +16% take) for faster previews; `final` tries up to +32%.

### Timing fit & TTS providers

- `placeholder` — built-in offline tone voice. Deterministic and useful for tests or previewing timing, but every render using it gets a QC warning. Never use it for distribution.
- `sapi` — offline Windows voices (`Microsoft Irina Desktop` for RU, `Microsoft Zira Desktop` for EN when installed).
- `edge` — Microsoft Edge neural voices (RU/EN, network required).
- `auto` (default) — SAPI if installed, then Edge, then placeholder. English and Russian slots pick voices matching their detected language.

For each TTS span, BANCUT plans takes at rate 0%, then +16% and +32% (final only), picks the lowest-penalty finite take, and applies pitch-preserving tempo up to 1.10×. Spans that still exceed the slot are reported as `too_long` with an overflow value; shorter fills are `short`.

### Voices & consent

`GET /api/voices` lists built-in voices plus custom ones. `POST /api/voices` registers a custom voice bound to a real `sapi:` or `edge:` provider voice; it defaults to `requires_consent=true`. A voice that requires consent can be used only when it has a valid consent record (`POST /api/voices/{id}/consents` — signer, subject, scope, optional evidence/notes, ISO `signed_at`/`expires_at`). Expired, future-dated, or incomplete records are invalid. Deleting a custom voice cascades its consent records; built-in voices cannot be deleted.

### QC report

Each render stores a `QCReport` with `overall` = `pass` / `warn` / `fail`, per-check status/detail/value, metrics (LUFS, true peak, loudness range, durations, edited/TTS span counts, render time, video codec, back-ASR recall), and per-span fit rows.

- Edited/clean checks: `consent`, `video_copied`, `loudness`, `true_peak`, `duration`, `tts_fits`, `first_candidate_fit`, `tts_provider`, `clicks`, `captions`, `back_asr`.
- Adult checks: `consent`, `video_copied`, `loudness` (warns when original audio is outside the social-ready range), `true_peak`, `duration`, `audio_stream`, `captions`, `back_asr`.

`back_asr` is skipped when faster-whisper is not installed or the variant has no synthesized speech. QC is written both as JSON and Markdown.

## Scripts

| Script | Purpose |
|---|---|
| `python scripts/make_demo_clip.py --out demo.mp4 --srt demo.srt` | Generate a synthetic H.264/AAC demo clip and matching RU/EN SRT (`--duration`, `--size WxH`, `--fps`). |
| `python scripts/smoke.py` | In-process end-to-end smoke test through the real HTTP API in a temporary data directory: generate clip → upload/analyze → configure dub/substitute/bleep → render edited, clean, adult → verify QC, captions, outputs, and status. `--provider placeholder|sapi|auto`, `--quality draft|final`, `--video path`, `--keep`, `--data-dir`. |
| `python scripts/benchmark.py --runs 3` | Repeatable cold/warm timings (analysis, clean/edit render), p50/p95, cache hit/miss counters, QC summaries, first-candidate fit rate. `--duration`, `--provider`, `--quality`, `--video`, `--json`, `--out file.json`, `--data-dir`, `--keep`. |

All scripts honor `BANCUT_DATA_DIR`; smoke and benchmark default to a throwaway temp directory and never touch `data/`.

## Tests

```powershell
python -m pytest -q
```

The suite runs in an isolated temp data directory, wipes DB tables and cache directories between tests, and uses a generated 8-second clip plus the placeholder TTS provider where render determinism matters. Coverage includes profanity detection (RU/EN, morphology, homographs, phrasebank), transcript parsing/formatting, slot planning & approval hashes, content-hash caches, ASR adapter paths (mocked), captions, preflight items, timing fit/TTS cache/locking/voices, render QC pieces, text utils, and the HTTP API (uploads, validation, analysis artifacts, slot/manual-slot rules, approvals, consent lifecycle, full edited/clean/adult renders, downloads).

## Configuration

| Environment variable | Default | Meaning |
|---|---|---|
| `BANCUT_DATA_DIR` | `<repo>/data` | Root for `app.db`, per-project folders, and caches. Read at import time. |
| `BANCUT_FFMPEG` / `BANCUT_FFPROBE` | `ffmpeg` / `ffprobe` | Binary names or full paths. |
| `BANCUT_POWERSHELL` | `powershell` | PowerShell used for SAPI voice discovery/synthesis on Windows. |
| `BANCUT_MAX_UPLOAD_MB` | `4096` | Maximum upload size. |
| `BANCUT_WORKERS` | `2` | Worker threads for background analyze/render jobs. |
| `BANCUT_WHISPER_DEVICE` | `cpu` | Use `cuda` for GPU transcription if the required NVIDIA libraries are installed. |
| `BANCUT_WHISPER_MODEL` | `small` | faster-whisper model name/size when ASR is installed. |

## API overview

All JSON endpoints return Pydantic models; errors use `{"detail": ...}` (validation errors are FastAPI 422 lists; blocked approval/render return 422 with a structured `detail.message` plus `errors` or `blocking`).

| Method & path | Description |
|---|---|
| `GET /api/health` | Service version, Python/FFmpeg, provider status, ASR info, pipeline stages, cache stats, voices. |
| `GET /api/cache/stats`, `DELETE /api/cache/tts` | Cache counters / drop cached TTS takes. |
| `GET /api/projects`, `POST /api/projects` | List summaries / upload a video with optional transcript (`file`, optional `transcript`, `title`, `description`, `mode`, `language_hint`) → `201 {project, job}`. |
| `GET/PATCH/DELETE /api/projects/{id}` | Fetch (with embedded preflight), update settings/metadata, delete (project + files). |
| `POST /api/projects/{id}/analyze` | Re-run analysis keeping review decisions; returns `{job}`. |
| `POST /api/projects/{id}/transcript` | Upload/replace transcript (re-runs analysis) → `{project, job, cues, words}`. |
| `GET /api/projects/{id}/transcript` | Parsed cues and words. |
| `GET /api/projects/{id}/waveform` | Cached waveform samples for the timeline. |
| `GET /api/projects/{id}/source` | Original source video. |
| `GET /api/projects/{id}/preflight` | Current preflight report (per-item status and per-variant readiness/blockers). |
| `PATCH /api/projects/{id}/slots/{slot_id}` | Edit a slot's action, clean action/text, dub text, voice, notes, approval flag; manual slots also `start/end/text/context/severity/language`. |
| `POST /api/projects/{id}/slots` | Add a manual slot (insert/dub/substitute) → `201` updated project. |
| `DELETE /api/projects/{id}/slots/{slot_id}` | Delete a manual slot → updated project. |
| `POST /api/projects/{id}/approve` | `{approved, approved_by, note}` — optional legacy endpoint. Rendering does not depend on it. 422 lists every blocking plan issue. |
| `POST /api/projects/{id}/render` | `{variant, quality, container}` → `202 {render, job}` after preflight gating. |
| `GET /api/jobs/{job_id}`, `GET /api/projects/{id}/jobs` | Job status/progress; project job history. |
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
  transcripts.py   SRT/VTT/JSON/TXT parsing, word alignment helpers, SRT/VTT formatting
  asr.py           Local faster-whisper transcription
  profanity.py     RU/EN lexicon detection, pymorphy3 lemmatization, context rules
  destination.py   Local Save As dialog and video file publication
  planner.py       Detection grouping → slots, clean-text building, candidates, plan hash, approval
  textutil.py      Caption tidy-up, punctuation/syllable helpers
  preflight.py     Metadata/plan/timing/consent/provider/caption preflight per variant
  tts.py           Voice catalog, consent checks, providers (SAPI/Edge/placeholder), take cache, timing fit
  captions.py      Caption rewriting for variants
  render.py        Render pipeline: edits, filter graph, mix, mux with copied video, stems, QC
  lexicons/        profanity_en.json, profanity_ru.json, phrasebank.json, voices.json
  tts_sapi.ps1     Windows SAPI synthesis helper
scripts/           make_demo_clip.py, smoke.py, benchmark.py
tests/             pytest suite with isolated temp state
web/               React + TypeScript + Vite review UI (source in web/src, build in web/dist)
data/              Runtime state (created on first use; ignored by VCS)
PLAN.md            Product/architecture plan and roadmap
STATUS.md          Implementation status against the plan
```

## Scope notes

BANCUT is a complete local single-node studio (API + UI + jobs + QC), not a multi-tenant cloud service. See [STATUS.md](STATUS.md) for what from the plan's later productization/tuning phases is intentionally deferred (distributed queue, external cloud TTS providers, diarization/voice conversion, ML context classifier, GPU batching, etc.).
