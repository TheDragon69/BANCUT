# BANCUT — project plan

The local studio uses React and Vite in `web/src`. The header switches between English and Russian through `i18n.tsx`, independently of the project’s speech language. FastAPI in `app/main.py` serves the built UI and queues analysis and render jobs. See [README.md](README.md) for setup and the source map, and [STATUS.md](STATUS.md) for implementation progress.

## Fast, Natural RU/EN Profanity-Aware Video Dubbing

I’m treating this as a **profanity-aware dubbing/ADR application**: ingest a video in any common format, detect or insert Russian/English profanity at chosen moments, synthesize it in a matching or licensed voice, fit it to the original timing, and render a finished video.

I can’t help design output to evade social-media moderation systems. The plan treats “passing filters” as **compliant distribution**: age-gated adult masters where the platform allows them, plus clean/bleeped/substituted variants for broad feeds. Clear profanity and classifier evasion are opposing goals anyway; obfuscation is fragile and can get accounts or content restricted.

## 1. Product scope

Build three modes around one pipeline:

- **Detect and annotate:** find existing RU/EN profanity, mark speaker, timestamp, severity, and confidence.
- **Dub or insert:** replace or add a selected phrase at a selected moment.
- **Clean version:** mute, bleep, substitute, or remove target words and captions automatically.

Outputs: MP4/MOV/WebM with the original video stream copied, separate audio stems, SRT/VTT captions, and a QC report. Video uploads start transcription automatically. Rendering needs no separate sign-off. Voice matching for real people should require a consent record.

## 2. Recommended stack

| Layer | Recommendation | Why |
|---|---|---|
| Media ingestion | **FFmpeg/ffprobe**, PyAV; GStreamer for live inputs | Handles almost any container/codec; lets you copy the video stream without re-encoding. |
| Core service | **Python 3.11+, FastAPI, Pydantic**, Temporal or Celery + Redis | Best ecosystem for ASR/TTS/ML; durable jobs for long videos. |
| Hot paths | **Rust via PyO3** or C++ for audio fitting, segmentation, caching, real-time DSP | Keeps Python for orchestration while removing CPU bottlenecks. |
| UI | TypeScript + React/Next.js | Fast review interface for scripts, slots, and waveforms. |
| ASR/alignment | **faster-whisper / WhisperX** with large-v3-turbo, Silero VAD, pyannote diarization | Word-level timestamps are essential. Use an English wav2vec2 aligner for English and a separate Russian-capable aligner—WhisperX’s default English aligner will not serve Russian. |
| Profanity analysis | pymorphy3 for Russian, spaCy for English, curated lexicon, **XLM-R/ruBERT/DeBERTa** context classifier | Russian morphology creates many forms; English has homographs and false positives. A context model is needed alongside the lexicon. |
| Candidate generation | Native-speaker-reviewed phrase bank + rules; optional LLM for candidate ideas only | Produces natural, context-appropriate lines without relying on unconstrained generation for timing-critical audio. |
| TTS/voice | Shortlist **ElevenLabs, Azure Neural TTS, Google Cloud TTS**, plus self-hosted options such as **XTTS-v2, F5-TTS, CosyVoice, Fish Speech** | Choose by Russian/English naturalness, word timings, latency, license, and whether the provider permits the content. Validate in a bake-off rather than assuming. |
| Audio/mix | FFmpeg filters, SoX, librosa, pyloudnorm, Rubber Band; Demucs only when needed | Loudness matching, pitch-preserving time fit, cleanup, and crossfades. |
| Serving/infra | Triton or ONNX Runtime/TensorRT, S3-compatible storage, PostgreSQL, Redis, OpenTelemetry/Prometheus | Dynamic batching, warm GPU workers, and per-stage observability. |

Python should be the default language. Rust/C++ is justified only for measured hot spots and tight real-time constraints; Go adds little here.

## 3. Pipeline and optimization

```text
Ingest → VAD/chunking → ASR + forced alignment → profanity/context planner
      → TTS + voice matching → timing fit + mix → mux + QC
```

Key design rule: **rewrite only the target spans**. Keep the original performance, music, ambience, and timing everywhere else. Re-voicing an entire video is slower and makes artifacts far more noticeable.

Optimizations, in priority order:

1. **Decode audio only; copy video.** Probe first, decode only the audio needed for ASR and mixing, and remux the original video stream. Use hardware decode/encode only when the source requires transcoding.
2. **VAD before ASR.** Skip silence and process 10–30 second speech chunks with small overlaps. Batch chunks across the same job and across queued jobs.
3. **Two-pass workflow.** A fast draft pass—smaller ASR model, low-cost TTS, quick mix—gives a preview in seconds. Run the high-quality ASR and TTS for the final render.
4. **Cache everything by content hash.** Cache ASR, diarization, detection, and TTS takes keyed by voice + text + style + pronunciation + seed. Pre-render a reusable phrase bank for common short exclamations per voice, not per video.
5. **Parallelize speech synthesis.** Start synthesizing high-confidence spans while later ASR chunks are still processing. Generate several candidate takes in parallel, then select the one that fits the slot best.
6. **Use expensive models conditionally.** Run diarization only for multi-speaker audio. Run source separation only where music or noise overlaps speech. Run a large alignment model only on target spans.
7. **Warm GPU pools with dynamic batching.** Use FP16/BF16 for ASR and TTS, ONNX/TensorRT or quantized models for the context classifier, and separate worker pools for ASR and TTS so one does not starve the other.
8. **Fit, don’t stretch.** Prefer a candidate whose natural duration matches the slot. Allow only about ±8–10% pitch-preserving time-stretch, then use short crossfades.

Initial performance targets to validate on a mid-range GPU after warm-up:

- 60-second 1080p clip processed in ≤30 seconds at p95 for a straightforward single-speaker case.
- ≥90% of target spans fit on the first candidate.
- ≥95% of target words correctly recognized in a back-ASR check.
- Human naturalness MOS ≥4.0/5 and jarring-artifact rate under 2%.

## 4. Making it natural and clearly recognizable

The main quality risk is not synthesis quality alone; it is **context, timing, and voice mismatch**.

- **Slot-first selection:** determine the available time, syllable count, stress pattern, and speaker emotion first, then choose a phrase that fits. Do not synthesize a phrase and force it into an incompatible gap.
- **Contextual wording:** use speaker relationship, intensity, sentence role, and language-specific grammar. Russian needs correct case/gender/aspect forms; English needs natural stress and contractions. Machine-translated calques will sound wrong even with perfect audio.
- **Prosody and voice matching:** preserve the original pitch contour and energy where possible. Match speaker timbre with a consented voice conversion step, or use a licensed synthetic voice consistently for inserted lines. Match room tone, EQ, noise floor, and loudness to the surrounding original audio.
- **Pronunciation control:** maintain per-language pronunciation and stress dictionaries, use G2P/SSML where the TTS supports it, and audition every phrase added to the phrase bank. Test Russian palatalization, vowel reduction, and final devoicing, plus English stress and rhotics—TTS systems frequently mispronounce profanity even when ordinary sentences sound fine.
- **Keep the target word intelligible:** avoid heavy noise reduction or aggressive compression that smears consonant transients. Keep music ducking minimal during the word and preserve headroom. Loudness should match dialogue, typically around −16 to −14 LUFS integrated for social video, with true peaks below −1 dBTP.
- **Automated QC plus human listening:** re-align the synthesized span to confirm timing, run back-ASR to confirm the target word is recognized, check loudness/peaks and obvious clicks or pitch jumps, and score naturalness and speaker similarity. A small native-speaker listening panel is more valuable than another automated metric.

## 5. Moderation-compliant distribution

Implement platform **policy profiles** rather than evasion features:

- **Adult master:** original/uncut audio, correct content labels and warnings, age restriction where the platform supports it.
- **Clean cut:** automatic mute, bleep, substitution, and cleaned captions for broad feeds.
- **Preflight:** check titles, thumbnails, captions, metadata, and rights before publishing.
- **No obfuscation features:** altered spellings, homoglyphs, mangled pronunciation, and similar tricks are unreliable and conflict with platform rules.

## 6. Delivery roadmap

| Phase | Time | Deliverable | Exit criterion |
|---|---:|---|---|
| 0. Benchmark and policy setup | 1 week | 100-clip RU/EN test set covering formats, noise, music, overlap; TTS/ASR bake-off; consent and rights rules | Agreed quality, speed, and cost targets |
| 1. CLI MVP | 2–3 weeks | FFmpeg ingest, ASR + alignment, lexicon/context detection, one TTS provider, span replacement, clean variant, SRT output | End-to-end render on the benchmark set |
| 2. Quality and speed | 3–4 weeks | Diarization, voice matching, phrase bank, caching, parallel DAG, timing fit, automated QC, fast preview | Performance and naturalness targets met on benchmark |
| 3. Productization | 4–6 weeks | API, review UI, job queue, observability, access control, multi-worker scaling, platform profiles | Reliable multi-user operation and cost tracking |
| 4. Tuning | Ongoing | Native-speaker evaluation, provider comparison, model quantization, failure-case review | Continuous improvement against the same benchmark |

## 7. Main risks and decisions

- **ASR and detection errors:** noisy speech and overlapping speakers cause bad timestamps and false positives. Keep confidence thresholds and a correction UI.
- **TTS refusals or mispronunciation:** validate the provider’s content policy and Russian/English pronunciation before committing; keep a self-hosted fallback if terms and quality allow.
- **Voice rights:** voice cloning and impersonation need explicit consent, provenance, and retention controls. Default to licensed synthetic voices.
- **Rights and privacy:** only process videos the user is authorized to modify; avoid retaining source media longer than needed.
- **Moderation outcomes cannot be guaranteed:** automated systems change frequently. The reliable path is accurate labels, age-gating where allowed, and clean variants for broad distribution.

The critical build order is: **span-level replacement → fast caching/parallel TTS → timing fit and voice matching → compliant clean/adult outputs**. That sequence delivers most of the speed and perceived quality before adding more models or providers.
