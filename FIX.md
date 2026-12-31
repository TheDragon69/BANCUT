# BANCUT six-hour stream audit · remaining work

Items 5–12 are open recommendations. The [project handbook](MASTER.md#roadmap) tracks implementation status. The measurements below come from the original audit on synthetic material. Repeat them on the mute-only build before setting release budgets.

## 5. Reduce database and project payload costs

Reading a project in [db.py](app/db.py) validates a single JSON document with detections, slots and the full render history. Even library listings and source range requests can pay that cost. The earlier project samples were about 1.87 MB and 5.65 MB with the old candidate data. Removing speech options reduces payload size but leaves this access pattern.

- Store indexed summary and media fields separately. Fetch details on demand, paginate history and move large QC reports out of the hot path. Update only the changed job, render or decision. Profile SQLite lock time before changing journal mode.
- Verify migration against old libraries and compare p50/p95 list, open, seek and progress-write times with 1, 10 and 100 long projects. A source range request should read no slots or QC records.

## 6. Keep transcript and caption previews responsive

The 7,200-cue fixture produced roughly 38,000–43,000 DOM nodes and a main-thread task around 450 ms. The transcript includes every word, and [preview_captions](app/render.py) formats both SRT and WebVTT for each request.

- Virtualize the transcript and caption lists, mounting about 30–80 rows. Add a paged cue-only response with time-based navigation. Request one caption format and cache by transcript revision, plan revision, variant and format. Invalidate after corrections and edits.
- Verify search, keyboard navigation, copying, exact cue selection and complete downloads at the start, middle and end. Aim for cached tab switches under 150 ms and bounded node counts.

## 7. Make video seeking and library previews cheaper

Zooming separates markers, but the player still decodes original media. Long keyframe intervals, 4K footage, many library preview players and repeated drag seeks can stall playback.

- Give the source route a small metadata lookup as in item 5. Coalesce drag previews and perform one accurate seek on release. Use binary search for nearby detections. Cache thumbnail images. Offer an optional 540p or 720p preview with frequent keyframes and the source timeline. Always export from the original.
- Test cold and warm random seeks on long-GOP and variable-frame-rate media. Measure pointer-to-frame p95, targeting under 150 ms on the reference preview hardware. Compare final frame, audio and marker times against the original.

## 8. Reduce mixing, normalization and QC time

Six hours entails 21.6 million millisecond intervals in the current gain path. The earlier 120-second microbenchmark spent about 3.26 seconds on loudness normalization alone. Video stream copy and NVENC leave this CPU work in place.

- Profile the gain filter, normalization, encoding, WAV writes and final scan separately. Compare block processing and vectorized gains with full resolution near edits and a fast path for unchanged intervals. Reuse measurements only for identical audio and settings. Consider an explicit faster draft path while retaining full final QC.
- Compare sparse, dense and overlapping fades with the reference mix. Check samples at word edges, clicks, LUFS, true peak, output continuity, sync and render time per hour.

## 9. Reserve disk space and support larger audio files

The upload check covers the source copy. Six hours also needs about 9 GB for 16 kHz mono analysis and two 48 kHz stereo PCM16 files, plus the video, existing exports and temporary files. One stereo track approaches the classic WAV limit near 6 h 13 min.

- Estimate peak space on the data and destination volumes, combining requirements when they are the same device. Account for overwrite staging and filesystem limits. Support RF64, Wave64 or segmented PCM throughout readers, writers and QC. Offer optional stems and individual render cleanup. Distinguish model storage from project and analysis caches.
- Test just below and above 4 GiB per track, low space during export and separate destination disks. Preserve previous exports, originals, models and shared cache entries on failure.

## 10. Measure and improve sustained transcription speed

The current CUDA/CPU path processes ten-minute windows. Checkpoints reduce repeated work after interruptions. They do little for the first uninterrupted pass.

- Measure real-time factor, CPU load, peak RAM/VRAM, decode time, fallback frequency and transcription accuracy on matched Russian, English and mixed recordings. Evaluate pipelining extraction with recognition, adaptive beam size and small batches under a memory budget. Previous batching experiments dropped words.
- Compare against beam size 5 on labeled speech, especially around silence and window boundaries. Reject changes that lose or duplicate words, shift timestamps or reduce detection recall. Include forced CPU and GPU fallback runs.

## 11. Control concurrent work and report real progress

The worker count does not account for simultaneous FFmpeg threads, GPU memory or disk bandwidth. An export can spend a long time in a single progress step. Analysis pause and restart recovery cover only part of the job lifecycle.

- Limit heavy jobs by CPU, GPU and disk capacity. Persist queue intent and expose queue position. Parse FFmpeg progress to estimate remaining time per stage. Add safe export cancellation and controlled shutdown with cleanup of owned temporary files.
- Test analysis plus export on two long projects. Check UI responsiveness, bounded memory, monotonic progress, cancellation during mixing and QC, restart after a crash and preservation of completed destinations.

## 12. Avoid unnecessary copies and improve large transfers

The raw upload route streams to disk but still copies the whole file. A local recording can be tens or hundreds of gigabytes.

- Offer an opt-in desktop file reference through a native picker. Keep copy import available. Verify identity before reuse, detect moves and modifications, support relinking and never delete external originals. Show transferred bytes, speed, ETA and cancellation. Support resumable transfers with final integrity verification.
- Test files larger than 4 GB and a 100 GB example. Interrupt and resume a copy, disconnect the source drive, change a referenced file, then delete the project. Verify content, ownership and cache invalidation.

## End-to-end verification

Use an authorized six-hour recording with real speech, dense sections, silence and known packet gaps. Include 1080p and 4K, variable frame rates, Russian and English, CPU and CUDA. Measure cold and warm import through transcription, editing, export and QC. Record hardware, software versions, peak memory, disk use, per-stage timings, UI stalls, recovery time and alignment at the beginning, middle and end. The short [benchmark](scripts/benchmark.py) reads its input into memory and supplies demo captions. Use the streaming import route and real recognition for this test.
