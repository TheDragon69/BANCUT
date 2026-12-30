# BANCUT implementation status vs. PLAN.md

_Last updated: 2026-12-30_

## Summary

The review UI supports English and Russian. The header switch saves the interface language in browser storage and leaves project speech settings unchanged.

The critical build order from `PLAN.md` is implemented end to end and covered by tests:

**span-level replacement → fast caching/parallel TTS → timing fit → one clean studio export.**

The project runs as a local single-node application: FastAPI backend + background job pool + SQLite state + React review UI served from `web/dist`. `python -m pytest -q` runs the regression suite; `scripts/smoke.py` passes all three variants end to end.

## What is implemented

### Phase 1 — CLI/core MVP (equivalent)

- FFmpeg/ffprobe ingest for 10 common video extensions with strict validation (video stream, audio stream, size, transcript).
- Transcript ingestion: SRT, VTT, JSON (Whisper-style words/segments), and TXT timing formats, with automatic faster-whisper transcription on video upload.
- RU/EN profanity detection using curated lexicons, pymorphy3 morphology, phrase/homograph rules, confidence/severity, and reason strings.
- Span planning: detections grouped into editable slots with clean-text reconstruction, suggested candidates from the curated phrase bank, and manual slot insertion.
- TTS synthesis with span-level replacement, clean variant actions (`mute`, `bleep`, `substitute`), clean caption rewriting, SRT/VTT output.
- Video stream copied (`-c:v copy`), audio re-encoded, duration preserved.

### Phase 2 — Quality and speed

- Content-hash caching for audio prep, transcript parsing, detection, and TTS takes; cache stats and TTS cache clearing endpoints.
- Parallel TTS with per-key locks and atomic WAV publish; identical spans/takes are synthesized once.
- Timing fit: multiple rate takes (0%, +16%, +32% in final; 0%, +32% in draft), pitch-preserving tempo up to +10%, overflow reporting, first-candidate fit metric.
- Phrase bank ranked slot-first by estimated duration/syllable fit and intensity.
- Loudness normalization (target −15 LUFS default, −30…−5 allowed), true-peak limiting, edit-boundary click check, audio stems (`stem_original`, `stem_inserts`) and `mix.wav`.
- Automated QC report (JSON + Markdown) embedded in render records; optional back-ASR check when faster-whisper is installed.
- Draft/final render qualities.

### Phase 3 — Productization (local scope)

- REST API (projects, slots, transcripts, waveform, preflight, approval, renders, downloads, captions preview, voices, consents, phrase bank, cache, health) with OpenAPI docs at `/docs`.
- React + TypeScript review UI: upload, project list, source player + waveform timeline, clickable time markers, one Preflight panel, native Save As before rendering, final render history, QC viewer and downloads, captions preview, transcript browser, project settings, voice/consent manager, health strip with cache stats.
- In-process background job manager with progress polling and per-project concurrency guard (409 on conflicting jobs).
- Choosing a video starts transcription and analysis. Rendering needs no separate sign-off or distribution settings.
- The studio renders directly in the folder selected before the job starts. New studio projects fade each detected word to a silent middle and leave its edges faintly audible. Captions omit detected words. No watermark or markers are added to the copied video. Existing source graphics remain intact.
- Existing API scripts can explicitly request edited, clean or original-stream output. Preflight isolates the checks for each request.
- Voice catalog with availability probing, custom voices, consent records with signer/subject/scope/evidence/expiry validation, and render blocking without valid consent.
- Prompt-injection/moderation-evasion features deliberately absent.

### Phase 4 — Tuning (baseline)

- Repeatable local benchmark script (`scripts/benchmark.py`) measuring cold/warm analysis and render latency, p50/p95, cache counters, first-candidate fit rate.
- QC metrics and failure-case visibility (per-span status, warnings, preflight blockers) provide the evidence base for future tuning.

## Targets vs. current local measurements

| Plan target | Current state |
|---|---|
| p95 ≤ 30 s for a 60 s 1080p single-speaker clip | Validated locally on an 8 s 640×360 synthetic clip with the placeholder voice: analysis ~0.1–0.4 s, clean/edited render ~1 s. No GPU, real 60 s 1080p benchmark, or neural TTS bake-off has been run yet. |
| ≥ 90% first-candidate fit | Demo clean plan scores 50% (one of two TTS spans fits on the rate-0 take); the rate ladder and QC metric exist, but phrase-bank/provider tuning against the 100-clip benchmark is pending. |
| ≥ 95% back-ASR word recognition | Back-ASR checks synthesized speech when available. |
| Naturalness MOS ≥ 4.0 / artifacts < 2% | Not measured; requires human listening panel and real TTS providers. |

## Explicitly deferred / not implemented

- Distributed job queue (Celery/Temporal/Redis), PostgreSQL/S3 storage, multi-worker horizontal scaling, auth/access control/multi-tenancy.
- External commercial TTS providers (ElevenLabs, Azure Neural, Google Cloud) and provider bake-off harness; self-hosted neural TTS engines.
- Speaker diarization, voice conversion/timbre cloning, prosody contour matching, source separation (Demucs), and room-tone/EQ matching.
- ML context classifier for profanity disambiguation (current system uses lexicons + morphology + rules with confidence and human review).
- Rust/C++ hot-path extensions, GPU batching, and real-time/streaming ingest.
- Automatic preflight scanning of external thumbnails/titles (preflight covers project metadata, plan completeness, timing, consent, provider, and captions).
- The 100-clip RU/EN benchmark corpus and native-speaker evaluation.

## How to reproduce verification

```powershell
python -m pytest -q
python scripts/smoke.py          # end-to-end API smoke: edited + clean + adult
python scripts/benchmark.py --runs 3
cd web; npm run build            # type-check + Vite production build
```
