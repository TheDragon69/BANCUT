import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from 'react';

export type UiLang = 'en' | 'ru';
export type Vars = Record<string, string | number>;
type Entry = string | ((vars: Vars) => string);

const STORAGE_KEY = 'bancut.uiLang';

function pluralRu(n: number, one: string, few: string, many: string): string {
  const abs = Math.abs(n);
  const mod10 = abs % 10;
  const mod100 = abs % 100;
  if (mod10 === 1 && mod100 !== 11) return one;
  if (mod10 >= 2 && mod10 <= 4 && (mod100 < 12 || mod100 > 14)) return few;
  return many;
}

function pluralEn(n: number, one: string, many: string): string {
  return Math.abs(n) === 1 ? one : many;
}

const en = {
  'pre.text.missing': "Missing text for spans: {ids}",
  'pre.item.text': "Replacement text",
  'warn.noSpeech': "No speech detected in the video.",
  'job.transcribing': "Transcribing audio",
  'upload.options': "Optional settings",
  'common.chooseFile': "Choose file",
  'common.noFile': "No file selected",
  'voices.sapi_irina': "Offline Russian desktop voice. Fast, deterministic, good for drafts and final local renders.",
  'voices.sapi_zira': "Offline US English desktop voice. Fast, deterministic, good for drafts and final local renders.",
  'voices.edge_ru_dmitry': "Microsoft Edge neural voice. Natural male Russian voice; requires network access.",
  'voices.edge_ru_svetlana': "Microsoft Edge neural voice. Natural Russian female voice; requires network access.",
  'voices.edge_en_guy': "Microsoft Edge neural voice. Natural US English male voice; requires network access.",
  'voices.edge_en_aria': "Microsoft Edge neural voice. Natural US English female voice; requires network access.",
  'voices.edge_en_ryan': "Microsoft Edge neural voice. Natural British English male voice; requires network access.",
  'voices.placeholder_tone': "Last-resort offline fallback that emits a short modulated tone. Used only when no real TTS provider is installed; every render using it is flagged in QC.",
  'pipeline.5': "mix + mux + QC",
  'pipeline.4': "TTS + timing fit",
  'pipeline.3': "profanity/context planner",
  'pipeline.2': "ASR + alignment",
  'pipeline.1': "VAD/chunking",
  'pipeline.0': "ingest",
  'health.edgeOk': "edge-tts importable; network required.",
  'health.edge': "Requires network access; offline-safe renders fall back to SAPI.",
  'health.asr': "Local speech recognition with faster-whisper.",
  'voices.starter': "Starter bank — native-speaker review and per-voice auditions are still required before production use.",
  'voices.phraseMeta': "{syllables} syl · I{intensity}",
  'voices.intensity': "Intensity {intensity} · {register} · {tags}",
  // ---------------------------------------------------------------- shell / nav
  'app.documentTitle': 'BANCUT — profanity-aware dubbing studio',
  'app.brandSub': 'Profanity-aware dubbing studio · RU / EN',
  'nav.mainAria': 'Main sections',
  'nav.projects': 'Projects',
  'nav.voices': 'Voices & consent',
  'heading.projects': 'Projects',
  'heading.project': 'Review & render',
  'heading.voices': 'Voices & consent',
  'lang.groupLabel': 'Interface language',
  'lang.enTitle': 'English interface',
  'lang.ruTitle': 'Russian interface',
  'lang.enAria': 'Switch interface language to English',
  'lang.ruAria': 'Switch interface language to Russian',
  'footer.pipelineNote': "Automatic transcription · video stream copied · edited and clean versions",

  // ---------------------------------------------------------------- common
  'common.apply': 'Apply',
  'common.cancel': 'Cancel',
  'common.close': 'Close',
  'common.delete': 'Delete',
  'common.refresh': 'Refresh',
  'common.refreshing': 'Refreshing…',
  'common.uploading': 'Uploading…',
  'common.uploadAnalyze': 'Upload & analyze',
  'common.saving': 'Saving…',
  'common.loading': 'Loading…',
  'common.download': 'Download',
  'common.copy': 'Copy',
  'common.copied': 'Copied',
  'common.retry': 'Retry',
  'common.adding': 'Adding…',
  'common.starting': 'Starting…',
  'common.update': 'Update',

  // ---------------------------------------------------------------- enums
  'status.uploaded': 'uploaded',
  'status.analyzing': 'analyzing',
  'status.review': 'review',
  'status.rendering': 'rendering',
  'status.rendered': 'rendered',
  'status.failed': 'failed',
  'status.queued': 'queued',
  'status.running': 'running',
  'status.done': 'done',
  'status.pass': 'pass',
  'status.warn': 'warn',
  'status.fail': 'fail',
  'status.skipped': 'skipped',
  'mode.annotate': 'annotate',
  'mode.dub': 'dub',
  'mode.clean': 'clean',
  'action.keep': 'Keep',
  'action.mute': 'Mute',
  'action.bleep': 'Bleep',
  'action.substitute': 'Substitute',
  'action.dub': 'Dub',
  'action.insert': 'Insert',
  'variant.edited': 'Edited',
  'variant.clean': 'Clean',
  'variant.adult': 'Adult master',
  'variantShort.edited': 'Edited',
  'variantShort.clean': 'Clean',
  'variantShort.adult': 'Adult master',
  'quality.draft': 'Draft',
  'quality.final': 'Final',
  'fit.natural': 'natural',
  'fit.fitted': 'fitted',
  'fit.short': 'short',
  'fit.too_long': 'too_long',
  'gender.female': 'Female',
  'gender.male': 'Male',
  'gender.neutral': 'Neutral',
  'vquality.draft': 'draft',
  'vquality.final': 'final',
  'vquality.both': 'draft+final',

  // ---------------------------------------------------------------- upload + projects
  'upload.heading': 'New project',
  'upload.subtitle': "Choose a video to start automatic transcription and analysis.",
  'upload.videoFile': 'Video file',
  'upload.videoHint': 'MP4, MOV, WebM, MKV, AVI, TS… dragged or picked here',
  'upload.title': 'Title',
  'upload.titlePlaceholder': 'Defaults to the file name',
  'upload.workflowMode': 'Workflow mode',
  'upload.modeAnnotate': 'Annotate — detect and review',
  'upload.modeDub': 'Dub — replace or insert phrases',
  'upload.modeClean': 'Clean — make a broadcast-safe cut',
  'upload.languageHint': 'Language hint',
  'upload.langAuto': 'Auto-detect per script',
  'lang.english': 'English',
  'lang.russian': 'Russian',
  'projects.emptyTitle': 'No projects yet',
  'projects.emptyText':
    'Upload a clip above to detect RU/EN profanity, review spans, and render edited / clean / adult masters.',
  'projects.metaDetections': ({ count }) =>
    `${count} ${pluralEn(Number(count), 'detection', 'detections')}`,
  'projects.metaSpans': ({ count }) => `${count} ${pluralEn(Number(count), 'span', 'spans')}`,
  'projects.metaRenders': ({ count }) => `${count} ${pluralEn(Number(count), 'render', 'renders')}`,
  'projects.updated': ({ date }) => `updated ${date}`,
  'projects.open': 'Open →',

  // ---------------------------------------------------------------- project view
  'project.back': '← Back to projects',
  'project.backShort': '← Projects',
  'project.loading': 'Loading project…',
  'project.tabsAria': 'Project sections',
  'project.tabReview': ({ count }) => `Review spans (${count})`,
  'project.tabTranscript': 'Transcript',
  'project.tabCaptions': 'Captions',
  'project.tabSettings': 'Settings',
  'project.jobRendering': 'Rendering',
  'project.jobAnalyzing': 'Analyzing',
  'project.queued': 'Queued…',
  'project.working': 'Working…',
  'project.reanalyzeTitle':
    'Re-run audio prep, detection and slot planning (keeps manual review decisions)',
  'project.reanalyzing': 'Analyzing…',
  'project.reanalyze': 'Re-run analysis',
  'project.connectionIssue': ({ error }) => `Connection issue: ${error}`,
  'project.spansDetections': ({ spans, detections }) =>
    `${spans} ${pluralEn(Number(spans), 'span', 'spans')} · ${detections} ${pluralEn(
      Number(detections),
      'detection',
      'detections',
    )}`,
  'project.playerTitle': 'Source player & timeline',
  'project.playerSubtitle': 'Original audio and picture. Renders always copy this video stream.',
  'project.captionsHeading': 'Captions preview',
  'project.captionsSubtitle':
    'Generated from the transcript and applied to each variant (clean wording replaces detected spans).',
  'project.reanalysisStartedToast': 'Re-analysis started…',
  'project.transcriptUploadedToast': ({ name, cues, words }) =>
    `Transcript "${name}" uploaded (${cues} ${pluralEn(Number(cues), 'cue', 'cues')}, ${words} ${pluralEn(
      Number(words),
      'word',
      'words',
    )}). Analyzing…`,
  'project.deletedToast': 'Project deleted.',
  'project.jobFailed': 'Job failed.',
  'project.renderComplete': 'Render complete.',
  'project.analysisComplete': 'Analysis complete.',

  // ---------------------------------------------------------------- health strip
  'health.apiUnreachable': 'API unreachable',
  'health.noSapiVoices': 'No SAPI voices installed',
  'health.sapiOff': 'off',
  'health.edgeReady': 'ready',
  'health.off': 'off',
  'health.cacheTitle': ({ entries, bytes, hits, misses }) =>
    `TTS cache: ${entries} takes (${bytes}), ${hits} hits / ${misses} misses`,
  'health.ttsCache': ({ entries, hits }) => `TTS cache ${entries} · ${hits} hits`,

  // ---------------------------------------------------------------- voices intro
  'voicesIntro.before': 'Licensed synthetic voices are the default. Any voice marked ',
  'voicesIntro.em': 'consent required',
  'voicesIntro.after': " requires a valid consent record before synthesis.",

  // ---------------------------------------------------------------- slots panel
  'slots.voiceUnavailable': 'unavailable',
  'slots.voiceConsentOk': 'consent ok',
  'slots.voiceConsentRequired': 'consent required',
  'slots.jumpTitle': 'Jump the player to this span',
  'slots.durationTitle': 'Span duration',
  'slots.severityTitle': 'Severity',
  'slots.sev': ({ n }) => `sev ${n}`,
  'slots.confidenceTitle': 'Detector confidence',
  'slots.manual': 'manual',
  'slots.verify': 'verify',
  'slots.reviewed': 'reviewed',
  'slots.reviewedCheck': 'Reviewed',
  'slots.editedAction': 'Edited variant action',
  'slots.cleanAction': 'Clean variant action',
  'slots.phraseToSynthesize': ({ mode }) => `Phrase to synthesize (${mode})`,
  'slots.phraseInserted': 'inserted over the original',
  'slots.phraseReplaces': 'replaces the original',
  'slots.phrasePlaceholder': 'e.g. This is unbelievable!',
  'slots.substitutionLabel': 'Substitution text (clean wording)',
  'slots.substitutionPlaceholder': 'Replacement wording used in captions and audio',
  'slots.suggestions': ({ lang, seconds, sev }) =>
    `Slot-first suggestions (${lang}, ${seconds}s, sev ${sev})`,
  'slots.candidateTitle': ({ intensity, register, tags, duration }) =>
    `Intensity ${intensity} · ${register} · ${tags} · estimated ${duration}s`,
  'slots.candidateMeta': ({ syllables, fit }) => `${syllables} syl · fit ${fit}%`,
  'slots.voice': 'Voice',
  'slots.autoVoice': ({ lang }) => `Auto voice (${lang})`,
  'slots.timingSeconds': 'Timing (seconds)',
  'slots.slotStartAria': 'Slot start in seconds',
  'slots.slotEndAria': 'Slot end in seconds',
  'slots.timingNumeric': 'Enter numeric seconds.',
  'slots.timingMin': 'End must be at least 0.02s after start.',
  'slots.reviewerNotes': 'Reviewer notes',
  'slots.notesPlaceholder': "Optional editing note",
  'slots.deleteTitle': 'Delete this manual span',
  'slots.note': ({ note }) => `Note: ${note}`,
  'slots.fitStatus': ({ status }) => `fit: ${status}`,
  'slots.fitNatural': ({ natural, slot }) => `natural ${natural}s → slot ${slot}s`,
  'slots.fitTempo': ({ tempo }) => `tempo ×${tempo}`,
  'slots.fitFirstTake': 'first take fit',
  'slots.fitAtRate': ({ rate }) => `fitted at rate ${rate}`,
  'slots.fitCacheHits': ({ count }) => `cache hits ${count}`,
  'slots.fitOverflow': ({ overflow }) => `overflow ${overflow}s — pick a shorter phrase`,
  'slots.addSpanHeading': 'New manual span',
  'slots.addSpanSubtitle': 'Add a dub/insert at any moment, or mark a span the transcript missed.',
  'slots.startS': 'Start (s)',
  'slots.endS': 'End (s)',
  'slots.language': 'Language',
  'slots.editedActionShort': 'Edited action',
  'slots.cleanActionShort': 'Clean action',
  'slots.severityIntensity': 'Severity / intensity',
  'slots.sev1': '1 — mild',
  'slots.sev2': '2 — moderate',
  'slots.sev3': '3 — strong',
  'slots.sev4': '4 — strongest',
  'slots.substituteHint':
    'A substitute action always renders its clean wording, so the clean-variant action was set to substitute.',
  'slots.phraseToSynthesizeShort': 'Phrase to synthesize',
  'slots.phraseInputPlaceholder': 'Words the voice will say',
  'slots.cleanWording': 'Clean wording / substitution text',
  'slots.cleanWordingPlaceholder': 'Wording used for substitute and captions',
  'slots.sourceWords': 'Source words (optional)',
  'slots.sourceWordsPlaceholder': 'What is said here',
  'slots.context': 'Context (optional)',
  'slots.contextPlaceholder': 'Surrounding sentence',
  'slots.speaker': 'Speaker (optional)',
  'slots.speakerPlaceholder': 'e.g. Host',
  'slots.notesOptional': 'Notes (optional)',
  'slots.notesWhyPlaceholder': 'Why this span exists',
  'slots.addSpan': 'Add span',
  'slots.filterAll': 'All',
  'slots.filterReview': 'Needs review',
  'slots.filterEdited': 'Edited',
  'slots.filterClean': 'Clean',
  'slots.filterManual': 'Manual',
  'slots.searchPlaceholder': 'Search spans…',
  'slots.searchAria': 'Search spans',
  'slots.addManual': '+ Manual span',
  'slots.emptyTitle': 'No spans yet',
  'slots.emptyText': "Detected spans appear here after analysis. You can also add a span manually.",
  'slots.noMatch': 'No spans match this filter.',
  'slots.errNumbers': 'Start and end must be numbers.',
  'slots.errNegative': 'Start cannot be negative.',
  'slots.errInsideClip': ({ duration }) => `End must stay inside the clip (${duration}s).`,
  'slots.errPhraseRequired': 'Phrase text is required for dub/insert.',
  'slots.errSubstituteRequired': 'Substitution text is required for substitute.',

  'preflight.heading': 'Preflight',
  'preflight.ready': 'ready',
  'preflight.blocked': 'blocked',
  'preflight.blocking': ({ variant }) => `Blocking ${variant}`,

  // ---------------------------------------------------------------- runtime: preflight items (server-generated)
  'pre.item.metadata': 'Title / description / tags',
  'pre.item.clean_plan': 'Clean variant covers every flagged span',
  'pre.item.timing': 'Edited spans do not overlap',
  'pre.item.consent': 'Voice consent',
  'pre.item.tts_provider': 'Speech provider',
  'pre.item.captions': 'Captions source',
  'pre.metadata.flagged': ({ words }) =>
    `Flagged terms in metadata: ${words}. Clean metadata before publishing to broad feeds.`,
  'pre.metadata.emptyTitle': 'Title is empty.',
  'pre.metadata.ok': 'No flagged terms found in metadata.',
  'pre.clean.warn': ({ count }) =>
    `${count} ${pluralEn(Number(count), 'span is', 'spans are')} left as 'keep' in the clean variant.`,
  'pre.clean.ok': 'Every flagged span has a mute, bleep or substitute action in the clean variant.',
  'pre.timing.note': ({ variant, a, b }) => `${variant} variant: slots ${a} and ${b} overlap`,
  'pre.timing.overlap': ({ notes }) => `${notes}. Move or shorten one of the spans.`,
  'pre.timing.ok': 'Every edited span has its own time window.',
  'pre.consent.notFound': ({ slot, voice }) => `${slot}: voice '${voice}' not found`,
  'pre.consent.unavailable': ({ slot, voice }) =>
    `${slot}: voice '${voice}' is not available on this machine`,
  'pre.consent.noRecord': ({ slot, voice }) =>
    `${slot}: voice '${voice}' has no valid consent record`,
  'pre.consent.ok':
    'All selected voices are available and any consent-restricted voice has a valid record.',
  'pre.tts.placeholder':
    'No real TTS engine is available; the placeholder tone voice will be used.',
  'pre.tts.ok': ({ provider }) => `Provider '${provider}' is available.`,
  'pre.tts.none': 'No synthesized speech required by the current plan.',
  'pre.tts.errSapiNoVoices': 'SAPI provider selected but no Windows speech voices are installed.',
  'pre.tts.errEdgeMissing': "Edge TTS provider selected but the 'edge-tts' package is not installed.",
  'pre.captions.ok': 'Transcript available; SRT/VTT will be generated for each variant.',
  'pre.captions.warn':
    'No transcript available: captions will only cover slots and may be empty.',

  // ---------------------------------------------------------------- render panel
  'output.video': 'Video',
  'output.mix': 'Mix WAV',
  'output.srt': 'SRT',
  'output.vtt': 'VTT',
  'output.stem_original': 'Original stem',
  'output.stem_inserts': 'Inserts stem',
  'output.qc_md': 'QC report (md)',
  'output.qc_json': 'QC report (json)',
  'metric.integrated_lufs': 'Integrated loudness (LUFS)',
  'metric.true_peak_dbtp': 'True peak (dBTP)',
  'metric.loudness_range_lu': 'Loudness range (LU)',
  'metric.source_duration_s': 'Source duration (s)',
  'metric.output_duration_s': 'Output duration (s)',
  'metric.edited_spans': 'Edited spans',
  'metric.tts_spans': 'Synthesized spans',
  'metric.render_time_s': 'Render time (s)',
  'metric.video_codec': 'Video codec',
  'metric.back_asr_recall': 'Back-ASR word recall',
  'qcview.head': ({ overall }) => `QC ${overall}`,
  'qcview.meta': ({ variant, quality, date }) =>
    `${variant} · ${quality} · generated ${date}`,
  'qcview.slot': 'Slot',
  'qcview.text': 'Text',
  'qcview.action': 'Action',
  'qcview.natural': 'Natural → slot (s)',
  'qcview.tempo': 'Tempo',
  'qcview.fit': 'Fit',
  'render.provider': ({ provider }) => `Provider: ${provider}`,
  'render.renderTime': ({ seconds }) => `${seconds}s render time`,
  'render.plan': ({ hash }) => `Plan ${hash}`,
  'render.failedDefault': 'Render failed.',
  'render.heading': 'Render',
  'render.subtitle': 'Video stream is copied; only audio is edited and muxed.',
  'render.variant': 'Variant',
  'render.qualityPass': 'Quality pass',
  'render.qualityDraft': 'Draft — fast preview',
  'render.qualityFinal': 'Final — extra takes, full check',
  'render.container': 'Container',
  'render.containerAuto': 'Auto (match source)',
  'render.preflightPassed': ({ variant }) => `Preflight passed for ${variant}.`,
  'render.preflightBlocks': ({ variant, reason }) => `Preflight blocks ${variant}: ${reason}`,
  'render.preflightBlocksFallback': 'see checks above.',
  'render.jobRunning': 'Render job running…',
  'render.renderButton': ({ variant }) => `Render ${variant}`,
  'render.warnings': ({ count }) =>
    `${count} ${pluralEn(Number(count), 'warning', 'warnings')} — review the preflight list.`,
  'renders.heading': 'Renders',
  'renders.empty': "Choose a version to render your first video.",

  // ---------------------------------------------------------------- runtime: QC checks (server-generated)
  'qc.item.consent': 'Voice consent',
  'qc.item.video_copied': 'Video stream copied',
  'qc.item.loudness': 'Integrated loudness',
  'qc.item.true_peak': 'True peak',
  'qc.item.duration': 'Duration match',
  'qc.item.audio_stream': 'Audio stream preserved',
  'qc.item.tts_fits': 'Speech fits slots',
  'qc.item.first_candidate_fit': 'First-candidate fit rate',
  'qc.item.tts_provider': 'Speech provider',
  'qc.item.clicks': 'Edit-boundary click check',
  'qc.item.captions': 'Captions',
  'qc.item.clean_captions': 'Clean captions',
  'qc.item.back_asr': 'Back-ASR intelligibility check',
  'qc.consent.fail': ({ voice }) => `Voice '${voice}' lacks a valid consent record.`,
  'qc.consent.ok': 'No consent-restricted voice is used without a valid record.',
  'qc.video.ok': ({ codec, width, height, fps }) =>
    `Video stream matches source (${codec} ${width}x${height} @ ${fps}) and was muxed with -c:v copy.`,
  'qc.video.mismatch': ({ source, output }) =>
    `Video stream mismatch: source ${source} vs output ${output}.`,
  'qc.video.error': ({ error }) => `Could not verify streams: ${error}`,
  'qc.loudness.unmeasured': 'Could not measure integrated loudness.',
  'qc.loudness.adult': ({ lufs }) =>
    `${lufs} LUFS (original audio preserved; social-ready target is -16 to -14 LUFS).`,
  'qc.loudness.normal': ({ lufs, target }) => `${lufs} LUFS (target ${target} LUFS).`,
  'qc.peak.unmeasured': 'Could not measure true peak.',
  'qc.peak.ok': ({ peak, limit }) => `${peak} dBTP (limit ${limit} dBTP).`,
  'qc.duration.unprobed': 'Could not probe output duration.',
  'qc.duration.ok': ({ output, source, drift }) =>
    `Output ${output}s vs source ${source}s (drift ${drift}s).`,
  'qc.audio.copied': 'Original audio stream copied bit-for-bit.',
  'qc.audio.reencoded':
    'Source audio codec is not valid in the chosen container; audio was re-encoded for the adult master.',
  'qc.tts.tooLong': ({ count, ids }) =>
    `${count} ${pluralEn(Number(count), 'span', 'spans')} needed more than +10% speed-up and ${
      Number(count) === 1 ? 'was' : 'were'
    } trimmed: ${ids}. Pick a shorter phrase or extend the slot.`,
  'qc.tts.ok': ({ count, fitted }) =>
    `All ${count} synthesized ${pluralEn(Number(count), 'span', 'spans')} fit their slots (${fitted} via pitch-preserving stretch ≤ +10%).`,
  'qc.tts.none': 'No synthesized speech in this variant.',
  'qc.firstRate': ({ pct }) =>
    `${pct}% of spans fit on the first (rate 0) take; target is ≥ 90%.`,
  'qc.provider.placeholder':
    'Placeholder tone voice was used for at least one span; assign a real TTS provider for distribution.',
  'qc.provider.ok': ({ providers }) => `Synthesized with: ${providers}.`,
  'qc.clicks': ({ jump, threshold }) =>
    `Largest sample jump near edit boundaries: ${jump} (threshold ${threshold}).`,
  'qc.captions.none': 'No transcript or captionable spans; SRT/VTT files are empty.',
  'qc.captions.cleanWarn': ({ count, words }) =>
    `${count} flagged ${pluralEn(Number(count), 'word', 'words')} remain in clean captions: ${words}. Check spans left as 'keep' or substituted text.`,
  'qc.captions.cleanOk': ({ count }) =>
    `${count} ${pluralEn(Number(count), 'cue', 'cues')} written; no flagged words remain.`,
  'qc.captions.ok': ({ count, slots }) =>
    `${count} ${pluralEn(Number(count), 'cue', 'cues')} written with ${slots} edited ${pluralEn(
      Number(slots),
      'span',
      'spans',
    )} applied.`,
  'qc.backasr.notInstalled':
    'Speech recognition unavailable; automated word-recognition check was not run.',
  'qc.backasr.summary': ({ mean, count, target }) =>
    `Mean word recall ${mean}% across ${count} ${pluralEn(Number(count), 'span', 'spans')} (target ≥ ${target}%).`,
  'qc.backasr.below': ({ misses }) =>
    `Below target: ${misses}. Try a clearer voice or longer slot.`,
  'qc.backasr.noAudio': 'No fitted span audio was available to check.',
  'qc.backasr.error': ({ error }) => `Back-ASR check could not run: ${error}`,

  // ---------------------------------------------------------------- runtime: job messages + warnings
  'job.startingAnalysis': 'Starting analysis',
  'job.analysisComplete': 'Analysis complete',
  'job.analysisFailed': 'Analysis failed',
  'job.startingRender': 'Starting render',
  'job.queued': 'Queued',
  'job.renderComplete': 'Render complete',
  'job.renderFailed': 'Render failed',
  'job.hashAudio': 'Hashing source and preparing analysis audio',
  'job.resolvingTranscript': 'Resolving transcript',
  'job.detecting': 'Detecting RU/EN profanity',
  'job.planning': 'Planning edit slots',
  'job.preparingRender': 'Preparing render',
  'job.synthesizing': ({ count, workers }) =>
    `Synthesizing ${count} ${pluralEn(Number(count), 'span', 'spans')} with up to ${workers} ${pluralEn(
      Number(workers),
      'worker',
      'workers',
    )}`,
  'job.synthesized': ({ slot, done, total }) => `Synthesized ${slot} (${done}/${total})`,
  'job.mixGraph': 'Building FFmpeg mix graph',
  'job.mixing': 'Mixing audio and muxing copied video',
  'job.copyingAdult': 'Copying original streams for adult master',
  'job.writingCaptions': 'Writing captions',
  'job.runningQc': 'Running QC',
  'job.doneQc': ({ overall }) => `Done — QC ${overall}`,
  'warn.noAsr': "Speech recognition is missing. Run BANCUT.bat to install it, then retry analysis.",
  'warn.noMatches':
    'No RU/EN profanity matched the lexicon in this transcript. Add manual spans if needed.',

  // ---------------------------------------------------------------- player / timeline / transcript / captions
  'player.play': '▶ Play',
  'player.pause': '❚❚ Pause',
  'player.playAria': 'Play',
  'player.pauseAria': 'Pause',
  'player.mute': '🔊 Mute',
  'player.unmute': '🔇 Unmute',
  'player.hint': 'Click the waveform to seek · click a marker to select a span',
  'timeline.seekAria': 'Seek within the source clip',
  'timeline.slotTitle': ({ text, action, start, end }) =>
    `${text} — ${action} (${start}s–${end}s)`,
  'timeline.slotAria': ({ text, action }) => `Slot ${text}, ${action}`,
  'transcript.source': ({ value }) => `source: ${value}`,
  'transcript.engine': ({ value }) => `engine: ${value}`,
  'transcript.model': ({ value }) => `model: ${value}`,
  'transcript.lang': ({ value }) => `lang: ${value}`,
  'transcript.cues': ({ count }) => `${count} ${pluralEn(Number(count), 'cue', 'cues')}`,
  'transcript.words': ({ count }) => `${count} ${pluralEn(Number(count), 'word', 'words')}`,
  'transcript.analysisTime': ({ ms }) => `analysis ${ms} ms`,
  'transcript.fileAria': 'Transcript file',
  'transcript.none': 'none',
  'transcript.hint': "BANCUT transcribes speech automatically. You can replace the result with a corrected SRT, VTT or JSON file.",
  'transcript.loading': 'Loading transcript…',
  'transcript.empty': "No transcript available. Retry analysis if speech recognition failed.",
  'transcript.colStart': 'Start',
  'transcript.colEnd': 'End',
  'transcript.colText': 'Cue text',
  'captions.variantAria': 'Caption variant',
  'captions.formatAria': 'Caption format',
  'captions.cueCount': ({ count }) => `${count} ${pluralEn(Number(count), 'cue', 'cues')}`,
  'captions.empty': "No captions for this version yet.",
  'captions.loadingCaptions': 'Loading captions…',

  // ---------------------------------------------------------------- settings
  'settings.heading': 'Project settings',
  'settings.description': 'Description',
  'settings.tags': 'Tags (comma separated)',
  'settings.tagsPlaceholder': 'clip, interview, ru',
  'settings.modeAnnotate': 'Annotate — detect and review only',
  'settings.modeClean': 'Clean — prepare a broadcast-safe variant',
  'settings.langAuto': 'Auto (per script)',
  'settings.defaultCleanAction': 'Default clean action',
  'settings.speechProvider': 'Speech provider',
  'settings.providerAuto': 'Auto (best available)',
  'settings.providerSapi': 'Windows SAPI (offline)',
  'settings.providerEdge': 'Edge Neural (network)',
  'settings.providerPlaceholder': 'Placeholder tone (QC-flagged)',
  'settings.targetLufs': 'Target loudness (LUFS)',
  'settings.maxTruePeak': 'Max true peak (dBTP)',
  'settings.errLufs': 'Target loudness must be between -30 and -5 LUFS.',
  'settings.errPeak': 'Max true peak must be between -6 and 0 dBTP.',
  'settings.save': 'Save settings',
  'settings.saved': 'Saved. Plan hash and preflight refreshed.',
  'settings.source':
    'Source: {filename} · {codec} {width}×{height} @ {fps} · audio {acodec} {rate} Hz / {channels} ch',
  'settings.dangerHeading': 'Danger zone',
  'settings.dangerHint':
    'Deleting the project removes the uploaded video, renders, captions and QC reports from this machine.',
  'settings.deleteProject': 'Delete project',
  'settings.confirmDelete': ({ name }) =>
    `Delete project "${name}" and all of its renders? This cannot be undone.`,

  // ---------------------------------------------------------------- voices panel
  'voices.catalog': 'Voice catalog',
  'voices.addCustom': '+ Custom voice',
  'voices.displayName': 'Display name',
  'voices.displayNamePlaceholder': 'e.g. Studio voice RU',
  'voices.providerVoice': 'Provider voice',
  'voices.language': 'Language',
  'voices.gender': 'Gender',
  'voices.style': 'Style',
  'voices.description': 'Description',
  'voices.requiresConsent':
    'Consent record required before synthesis (recommended for cloned / licensed voices)',
  'voices.create': 'Create custom voice',
  'voices.formHint':
    'Custom voices map a friendly label onto an installed SAPI voice or an Edge neural voice. Default to licensed synthetic voices; a cloned voice of a real person needs an explicit, scoped consent record.',
  'voices.available': 'available',
  'voices.unavailable': 'unavailable',
  'voices.custom': 'custom',
  'voices.consentOk': 'consent ok',
  'voices.consentRequired': 'consent required',
  'voices.hideConsents': 'Hide consents',
  'voices.consentsCount': ({ count }) => `Consents (${count})`,
  'voices.empty': 'No voices reported by the API.',
  'voices.consentHeading': ({ name }) => `Consent records — ${name}`,
  'voices.noConsents': 'No consent records for this voice yet.',
  'voices.signed': ({ date }) => `Signed ${date}`,
  'voices.expires': ({ date }) => `expires ${date}`,
  'voices.noExpiry': 'no expiry',
  'voices.evidence': ({ evidence }) => `evidence: ${evidence}`,
  'voices.signer': 'Signer',
  'voices.subject': 'Subject (voice owner)',
  'voices.scope': 'Scope',
  'voices.scopePlaceholder': 'e.g. Dubbing for online distribution, 2026',
  'voices.evidenceRef': 'Evidence reference',
  'voices.evidencePlaceholder': 'Contract ID / file path',
  'voices.signedDate': 'Signed date',
  'voices.expiresOptional': 'Expires (optional)',
  'voices.notes': 'Notes',
  'voices.addConsent': 'Add consent record',
  'voices.phrasebank': 'Phrase bank',
  'voices.phrases': ({ count }) => `${count} ${pluralEn(Number(count), 'phrase', 'phrases')}`,
  'voices.errVoiceRequired': 'Display name and provider voice are required.',
  'voices.errConsentRequired': 'Signer, subject and scope are required for a consent record.',
  'voices.confirmDeleteVoice': ({ name }) =>
    `Delete custom voice "${name}" and its consent records?`,
  'voices.confirmDeleteConsent':
    'Delete this consent record? Renders using a consent-restricted voice will be blocked.',

  // ---------------------------------------------------------------- api client fallbacks
  'api.validationError': 'Validation error',
  'api.invalidValue': 'invalid value',
  'api.requestFailed': 'Request failed',
  'api.networkError': ({ message }) =>
    `Cannot reach the BANCUT API (${message}). Is the server running?`,
  'api.networkErrorShort': 'network error',
} satisfies Record<string, Entry>;

export type TranslationKey = keyof typeof en;
export type TFunction = (key: TranslationKey, vars?: Vars) => string;

const ru: Record<TranslationKey, Entry> = {
  'pre.text.missing': "Нет текста для фрагментов: {ids}",
  'pre.item.text': "Текст замены",
  'warn.noSpeech': "В видео не обнаружена речь.",
  'job.transcribing': "Распознавание речи",
  'upload.options': "Дополнительные настройки",
  'common.chooseFile': "Выбрать файл",
  'common.noFile': "Файл не выбран",
  'voices.sapi_irina': "Автономный русский голос Windows для черновой и финальной озвучки.",
  'voices.sapi_zira': "Автономный американский голос Windows для черновой и финальной озвучки.",
  'voices.edge_ru_dmitry': "Мужской голос Microsoft Edge на русском языке. Требуется интернет.",
  'voices.edge_ru_svetlana': "Женский голос Microsoft Edge на русском языке. Требуется интернет.",
  'voices.edge_en_guy': "Мужской голос Microsoft Edge на американском английском. Требуется интернет.",
  'voices.edge_en_aria': "Женский голос Microsoft Edge на американском английском. Требуется интернет.",
  'voices.edge_en_ryan': "Мужской голос Microsoft Edge на британском английском. Требуется интернет.",
  'voices.placeholder_tone': "Если синтез речи недоступен, вместо голоса звучит короткий сигнал. В отчёте о качестве появится предупреждение.",
  'pipeline.5': "сведение, сборка и проверка",
  'pipeline.4': "синтез и подгонка по времени",
  'pipeline.3': "анализ лексики и контекста",
  'pipeline.2': "распознавание и синхронизация",
  'pipeline.1': "поиск речи и сегментация",
  'pipeline.0': "загрузка",
  'health.edgeOk': "Модуль edge-tts доступен. Требуется интернет.",
  'health.edge': "Требуется интернет. Для автономной обработки используется SAPI.",
  'health.asr': "Локальное распознавание речи с помощью faster-whisper.",
  'voices.starter': "До начала работы носители языка должны проверить фразы, а редактор — прослушать их в исполнении каждого голоса.",
  'voices.phraseMeta': "слогов: {syllables} · И{intensity}",
  'voices.intensity': "Интенсивность {intensity} · {register} · {tags}",
  // ---------------------------------------------------------------- shell / nav
  'app.documentTitle': 'BANCUT — студия дубляжа с учётом ненормативной лексики',
  'app.brandSub': 'Студия дубляжа с учётом мата · RU / EN',
  'nav.mainAria': 'Основные разделы',
  'nav.projects': 'Проекты',
  'nav.voices': 'Голоса и согласия',
  'heading.projects': 'Проекты',
  'heading.project': 'Проверка и рендер',
  'heading.voices': 'Голоса и согласия',
  'lang.groupLabel': 'Язык интерфейса',
  'lang.enTitle': 'Английский язык интерфейса',
  'lang.ruTitle': 'Русский язык интерфейса',
  'lang.enAria': 'Переключить язык интерфейса на английский',
  'lang.ruAria': 'Переключить язык интерфейса на русский',
  'footer.pipelineNote': "Автоматическая расшифровка · копирование видеопотока · монтаж и очистка речи",

  // ---------------------------------------------------------------- common
  'common.apply': 'Применить',
  'common.cancel': 'Отмена',
  'common.close': 'Закрыть',
  'common.delete': 'Удалить',
  'common.refresh': 'Обновить',
  'common.refreshing': 'Обновление…',
  'common.uploading': 'Загрузка…',
  'common.uploadAnalyze': 'Загрузить и проанализировать',
  'common.saving': 'Сохранение…',
  'common.loading': 'Загрузка…',
  'common.download': 'Скачать',
  'common.copy': 'Копировать',
  'common.copied': 'Скопировано',
  'common.retry': 'Повторить',
  'common.adding': 'Добавление…',
  'common.starting': 'Запуск…',
  'common.update': 'Обновить',

  // ---------------------------------------------------------------- enums
  'status.uploaded': 'загружен',
  'status.analyzing': 'анализ',
  'status.review': 'проверка',
  'status.rendering': 'рендер',
  'status.rendered': 'готов',
  'status.failed': 'ошибка',
  'status.queued': 'в очереди',
  'status.running': 'выполняется',
  'status.done': 'готово',
  'status.pass': 'пройдено',
  'status.warn': 'предупреждение',
  'status.fail': 'ошибка',
  'status.skipped': 'пропущено',
  'mode.annotate': 'разметка',
  'mode.dub': 'дубляж',
  'mode.clean': 'чистка',
  'action.keep': 'Оставить',
  'action.mute': 'Заглушить',
  'action.bleep': 'Запикать',
  'action.substitute': 'Заменить',
  'action.dub': 'Озвучить',
  'action.insert': 'Вставить',
  'variant.edited': 'Изменённая версия',
  'variant.clean': 'Чистая версия',
  'variant.adult': 'Версия 18+',
  'variantShort.edited': 'Изменённая',
  'variantShort.clean': 'Чистая',
  'variantShort.adult': 'Версия 18+',
  'quality.draft': 'Черновик',
  'quality.final': 'Финал',
  'fit.natural': 'естественно',
  'fit.fitted': 'подогнано',
  'fit.short': 'короче',
  'fit.too_long': 'слишком длинно',
  'gender.female': 'Женский',
  'gender.male': 'Мужской',
  'gender.neutral': 'Нейтральный',
  'vquality.draft': 'черновик',
  'vquality.final': 'финал',
  'vquality.both': 'черновик+финал',

  // ---------------------------------------------------------------- upload + projects
  'upload.heading': 'Новый проект',
  'upload.subtitle': "Выберите видео. Расшифровка речи и анализ начнутся автоматически.",
  'upload.videoFile': 'Видеофайл',
  'upload.videoHint': 'MP4, MOV, WebM, MKV, AVI, TS… перетащите или выберите здесь',
  'upload.title': 'Название',
  'upload.titlePlaceholder': 'По умолчанию — имя файла',
  'upload.workflowMode': 'Режим работы',
  'upload.modeAnnotate': 'Разметка — найти и проверить',
  'upload.modeDub': 'Дубляж — заменить или вставить фразы',
  'upload.modeClean': 'Чистка — версия, безопасная для эфира',
  'upload.languageHint': 'Язык речи',
  'upload.langAuto': 'Определять автоматически',
  'lang.english': 'Английский',
  'lang.russian': 'Русский',
  'projects.emptyTitle': 'Проектов пока нет',
  'projects.emptyText':
    'Загрузите клип выше, чтобы найти русский и английский мат, проверить фрагменты и отрендерить изменённую версию, чистую версию или версию 18+.',
  'projects.metaDetections': ({ count }) =>
    `${count} ${pluralRu(Number(count), 'находка', 'находки', 'находок')}`,
  'projects.metaSpans': ({ count }) =>
    `${count} ${pluralRu(Number(count), 'фрагмент', 'фрагмента', 'фрагментов')}`,
  'projects.metaRenders': ({ count }) =>
    `${count} ${pluralRu(Number(count), 'рендер', 'рендера', 'рендеров')}`,
  'projects.updated': ({ date }) => `обновлено ${date}`,
  'projects.open': 'Открыть →',

  // ---------------------------------------------------------------- project view
  'project.back': '← Ко всем проектам',
  'project.backShort': '← Проекты',
  'project.loading': 'Загрузка проекта…',
  'project.tabsAria': 'Разделы проекта',
  'project.tabReview': ({ count }) => `Проверка фрагментов (${count})`,
  'project.tabTranscript': 'Транскрипт',
  'project.tabCaptions': 'Субтитры',
  'project.tabSettings': 'Настройки',
  'project.jobRendering': 'Рендер',
  'project.jobAnalyzing': 'Анализ',
  'project.queued': 'В очереди…',
  'project.working': 'Выполняется…',
  'project.reanalyzeTitle':
    'Повторить подготовку аудио, поиск и планирование фрагментов (ручные правки сохраняются)',
  'project.reanalyzing': 'Анализ…',
  'project.reanalyze': 'Повторить анализ',
  'project.connectionIssue': ({ error }) => `Проблема с соединением: ${error}`,
  'project.spansDetections': ({ spans, detections }) =>
    `${spans} ${pluralRu(Number(spans), 'фрагмент', 'фрагмента', 'фрагментов')} · ${detections} ${pluralRu(
      Number(detections),
      'находка',
      'находки',
      'находок',
    )}`,
  'project.playerTitle': 'Исходник и таймлайн',
  'project.playerSubtitle':
    'Оригинальные звук и картинка. При рендере этот видеопоток всегда копируется без изменений.',
  'project.captionsHeading': 'Предпросмотр субтитров',
  'project.captionsSubtitle':
    'Формируются из транскрипта для каждого варианта (в чистой версии найденные фрагменты заменяются).',
  'project.reanalysisStartedToast': 'Повторный анализ запущен…',
  'project.transcriptUploadedToast': ({ name, cues, words }) =>
    `Транскрипт «${name}» загружен (${cues} ${pluralRu(
      Number(cues),
      'реплика',
      'реплики',
      'реплик',
    )}, ${words} ${pluralRu(Number(words), 'слово', 'слова', 'слов')}). Идёт анализ…`,
  'project.deletedToast': 'Проект удалён.',
  'project.jobFailed': 'Задача завершилась с ошибкой.',
  'project.renderComplete': 'Рендер завершён.',
  'project.analysisComplete': 'Анализ завершён.',

  // ---------------------------------------------------------------- health strip
  'health.apiUnreachable': 'API недоступен',
  'health.noSapiVoices': 'Голоса SAPI не установлены',
  'health.sapiOff': 'нет',
  'health.edgeReady': 'готово',
  'health.off': 'нет',
  'health.cacheTitle': ({ entries, bytes, hits, misses }) =>
    `Кэш TTS: ${entries} дублей (${bytes}), ${hits} попаданий / ${misses} промахов`,
  'health.ttsCache': ({ entries, hits }) => `Кэш TTS ${entries} · ${hits} поп.`,

  // ---------------------------------------------------------------- voices intro
  'voicesIntro.before':
    'По умолчанию используются лицензированные синтетические голоса. Любой голос с пометкой ',
  'voicesIntro.em': 'требуется согласие',
  'voicesIntro.after': " можно использовать только при наличии действующего согласия.",

  // ---------------------------------------------------------------- slots panel
  'slots.voiceUnavailable': 'недоступен',
  'slots.voiceConsentOk': 'согласие есть',
  'slots.voiceConsentRequired': 'нужно согласие',
  'slots.jumpTitle': 'Перейти в плеере к этому фрагменту',
  'slots.durationTitle': 'Длительность фрагмента',
  'slots.severityTitle': 'Серьёзность',
  'slots.sev': ({ n }) => `ур. ${n}`,
  'slots.confidenceTitle': 'Уверенность детектора',
  'slots.manual': 'вручную',
  'slots.verify': 'проверить',
  'slots.reviewed': 'проверено',
  'slots.reviewedCheck': 'Проверено',
  'slots.editedAction': 'Действие в изменённой версии',
  'slots.cleanAction': 'Действие в чистой версии',
  'slots.phraseToSynthesize': ({ mode }) => `Фраза для синтеза (${mode})`,
  'slots.phraseInserted': 'вставляется поверх оригинала',
  'slots.phraseReplaces': 'заменяет оригинал',
  'slots.phrasePlaceholder': 'напр. Вот это поворот!',
  'slots.substitutionLabel': 'Текст замены (чистая формулировка)',
  'slots.substitutionPlaceholder': 'Формулировка замены для субтитров и аудио',
  'slots.suggestions': ({ lang, seconds, sev }) =>
    `Подсказки под фрагмент (${lang}, ${seconds} с, ур. ${sev})`,
  'slots.candidateTitle': ({ intensity, register, tags, duration }) =>
    `Интенсивность ${intensity} · ${register} · ${tags} · ~${duration} с`,
  'slots.candidateMeta': ({ syllables, fit }) => `${syllables} сл. · подходит ${fit}%`,
  'slots.voice': 'Голос',
  'slots.autoVoice': ({ lang }) => `Автоголос (${lang})`,
  'slots.timingSeconds': 'Тайминг (секунды)',
  'slots.slotStartAria': 'Начало фрагмента в секундах',
  'slots.slotEndAria': 'Конец фрагмента в секундах',
  'slots.timingNumeric': 'Введите время в секундах числом.',
  'slots.timingMin': 'Конец должен быть минимум на 0,02 с позже начала.',
  'slots.reviewerNotes': 'Заметки проверяющего',
  'slots.notesPlaceholder': "Заметка о правке",
  'slots.deleteTitle': 'Удалить этот ручной фрагмент',
  'slots.note': ({ note }) => `Заметка: ${note}`,
  'slots.fitStatus': ({ status }) => `подгонка: ${status}`,
  'slots.fitNatural': ({ natural, slot }) => `естественно ${natural} с → слот ${slot} с`,
  'slots.fitTempo': ({ tempo }) => `темп ×${tempo}`,
  'slots.fitFirstTake': 'подошло с первого дубля',
  'slots.fitAtRate': ({ rate }) => `подогнано на скорости ${rate}`,
  'slots.fitCacheHits': ({ count }) => `попаданий в кэш: ${count}`,
  'slots.fitOverflow': ({ overflow }) => `перебор ${overflow} с — выберите фразу короче`,
  'slots.addSpanHeading': 'Новый ручной фрагмент',
  'slots.addSpanSubtitle':
    'Добавьте дубляж или вставку в любой момент либо отметьте фрагмент, пропущенный транскриптом.',
  'slots.startS': 'Начало (с)',
  'slots.endS': 'Конец (с)',
  'slots.language': 'Язык',
  'slots.editedActionShort': 'Действие в изменённой',
  'slots.cleanActionShort': 'Действие в чистой',
  'slots.severityIntensity': 'Серьёзность / интенсивность',
  'slots.sev1': '1 — мягко',
  'slots.sev2': '2 — умеренно',
  'slots.sev3': '3 — сильно',
  'slots.sev4': '4 — максимально',
  'slots.substituteHint':
    'Действие «Заменить» всегда использует чистую формулировку, поэтому для чистой версии выбрано «Заменить».',
  'slots.phraseToSynthesizeShort': 'Фраза для синтеза',
  'slots.phraseInputPlaceholder': 'Слова, которые произнесёт голос',
  'slots.cleanWording': 'Чистая формулировка / текст замены',
  'slots.cleanWordingPlaceholder': 'Формулировка для замены и субтитров',
  'slots.sourceWords': 'Исходные слова (необязательно)',
  'slots.sourceWordsPlaceholder': 'Что здесь сказано',
  'slots.context': 'Контекст (необязательно)',
  'slots.contextPlaceholder': 'Окружающее предложение',
  'slots.speaker': 'Говорящий (необязательно)',
  'slots.speakerPlaceholder': 'напр. Ведущий',
  'slots.notesOptional': 'Заметки (необязательно)',
  'slots.notesWhyPlaceholder': 'Зачем нужен этот фрагмент',
  'slots.addSpan': 'Добавить фрагмент',
  'slots.filterAll': 'Все',
  'slots.filterReview': 'Нужна проверка',
  'slots.filterEdited': 'Изменённые',
  'slots.filterClean': 'Чистые',
  'slots.filterManual': 'Ручные',
  'slots.searchPlaceholder': 'Поиск по фрагментам…',
  'slots.searchAria': 'Поиск по фрагментам',
  'slots.addManual': '+ Ручной фрагмент',
  'slots.emptyTitle': 'Фрагментов пока нет',
  'slots.emptyText': "После анализа здесь появятся найденные фрагменты. Их также можно добавить вручную.",
  'slots.noMatch': 'Ни один фрагмент не подходит под этот фильтр.',
  'slots.errNumbers': 'Начало и конец должны быть числами.',
  'slots.errNegative': 'Начало не может быть отрицательным.',
  'slots.errInsideClip': ({ duration }) => `Конец должен быть внутри клипа (${duration} с).`,
  'slots.errPhraseRequired': 'Для дубляжа/вставки нужен текст фразы.',
  'slots.errSubstituteRequired': 'Для замены нужен текст замены.',

  'preflight.heading': 'Предпроверка',
  'preflight.ready': 'готово',
  'preflight.blocked': 'заблокировано',
  'preflight.blocking': ({ variant }) => `Блокировка: ${variant}`,

  // ---------------------------------------------------------------- runtime: preflight items (server-generated)
  'pre.item.metadata': 'Название / описание / теги',
  'pre.item.clean_plan': 'Чистая версия покрывает все отмеченные фрагменты',
  'pre.item.timing': 'Изменённые фрагменты не пересекаются',
  'pre.item.consent': 'Согласие на голос',
  'pre.item.tts_provider': 'Провайдер речи',
  'pre.item.captions': 'Источник субтитров',
  'pre.metadata.flagged': ({ words }) =>
    `В метаданных найдены отмеченные слова: ${words}. Очистите метаданные перед публикацией в широкие ленты.`,
  'pre.metadata.emptyTitle': 'Название пустое.',
  'pre.metadata.ok': 'Отмеченных слов в метаданных не найдено.',
  'pre.clean.warn': ({ count }) =>
    `В чистой версии ${count} ${pluralRu(
      Number(count),
      'фрагмент оставлен',
      'фрагмента оставлены',
      'фрагментов оставлены',
    )} как «оставить».`,
  'pre.clean.ok':
    'Для каждого отмеченного фрагмента в чистой версии выбрано действие «заглушить», «запикать» или «заменить».',
  'pre.timing.note': ({ variant, a, b }) =>
    `вариант «${variant}»: фрагменты ${a} и ${b} пересекаются`,
  'pre.timing.overlap': ({ notes }) => `${notes}. Сдвиньте или укоротите один из фрагментов.`,
  'pre.timing.ok': 'У каждого изменённого фрагмента своё временное окно.',
  'pre.consent.notFound': ({ slot, voice }) => `${slot}: голос «${voice}» не найден`,
  'pre.consent.unavailable': ({ slot, voice }) =>
    `${slot}: голос «${voice}» недоступен на этом компьютере`,
  'pre.consent.noRecord': ({ slot, voice }) =>
    `${slot}: для голоса «${voice}» нет действующей записи согласия`,
  'pre.consent.ok':
    'Все выбранные голоса доступны, а для голосов, требующих согласия, есть действующие записи.',
  'pre.tts.placeholder':
    'Нет доступного движка TTS; будет использован голос-заглушка (тон).',
  'pre.tts.ok': ({ provider }) => `Провайдер «${provider}» доступен.`,
  'pre.tts.none': 'Текущему плану не требуется синтез речи.',
  'pre.tts.errSapiNoVoices':
    'Выбран провайдер SAPI, но голоса Windows Speech не установлены.',
  'pre.tts.errEdgeMissing':
    "Выбран провайдер Edge TTS, но пакет 'edge-tts' не установлен.",
  'pre.captions.ok': 'Транскрипт доступен; для каждого варианта будут созданы SRT/VTT.',
  'pre.captions.warn':
    'Транскрипта нет: субтитры будут построены только по фрагментам и могут быть пустыми.',

  // ---------------------------------------------------------------- render panel
  'output.video': 'Видео',
  'output.mix': 'Микс WAV',
  'output.srt': 'SRT',
  'output.vtt': 'VTT',
  'output.stem_original': 'Дорожка оригинала',
  'output.stem_inserts': 'Дорожка вставок',
  'output.qc_md': 'Отчёт QC (md)',
  'output.qc_json': 'Отчёт QC (json)',
  'metric.integrated_lufs': 'Интегральная громкость (LUFS)',
  'metric.true_peak_dbtp': 'Истинный пик (dBTP)',
  'metric.loudness_range_lu': 'Диапазон громкости (LU)',
  'metric.source_duration_s': 'Длительность исходника (с)',
  'metric.output_duration_s': 'Длительность результата (с)',
  'metric.edited_spans': 'Изменённые фрагменты',
  'metric.tts_spans': 'Синтезированные фрагменты',
  'metric.render_time_s': 'Время рендера (с)',
  'metric.video_codec': 'Видеокодек',
  'metric.back_asr_recall': 'Распознавание слов (back-ASR)',
  'qcview.head': ({ overall }) => `QC: ${overall}`,
  'qcview.meta': ({ variant, quality, date }) =>
    `${variant} · ${quality} · создано ${date}`,
  'qcview.slot': 'Фрагмент',
  'qcview.text': 'Текст',
  'qcview.action': 'Действие',
  'qcview.natural': 'Естеств. → слот (с)',
  'qcview.tempo': 'Темп',
  'qcview.fit': 'Подгонка',
  'render.provider': ({ provider }) => `Провайдер: ${provider}`,
  'render.renderTime': ({ seconds }) => `время рендера ${seconds} с`,
  'render.plan': ({ hash }) => `План ${hash}`,
  'render.failedDefault': 'Рендер не удался.',
  'render.heading': 'Рендер',
  'render.subtitle':
    'Видеопоток копируется; изменяется и подмешивается только аудио.',
  'render.variant': 'Вариант',
  'render.qualityPass': 'Качество рендера',
  'render.qualityDraft': 'Черновик — быстрое превью',
  'render.qualityFinal': 'Финал — дополнительные дубли и полная проверка',
  'render.container': 'Контейнер',
  'render.containerAuto': 'Авто (как в исходнике)',
  'render.preflightPassed': ({ variant }) => `Предпроверка пройдена: ${variant}.`,
  'render.preflightBlocks': ({ variant, reason }) =>
    `Предпроверка не пропускает: ${variant} — ${reason}`,
  'render.preflightBlocksFallback': 'см. проверки выше.',
  'render.jobRunning': 'Рендер выполняется…',
  'render.renderButton': ({ variant }) => `Запустить рендер: ${variant}`,
  'render.warnings': ({ count }) =>
    `Предупреждений: ${count} — проверьте список предпроверки.`,
  'renders.heading': 'Рендеры',
  'renders.empty': "Выберите версию и запустите рендер.",

  // ---------------------------------------------------------------- runtime: QC checks (server-generated)
  'qc.item.consent': 'Согласие на голос',
  'qc.item.video_copied': 'Видеопоток скопирован',
  'qc.item.loudness': 'Интегральная громкость',
  'qc.item.true_peak': 'Истинный пик',
  'qc.item.duration': 'Совпадение длительности',
  'qc.item.audio_stream': 'Аудиопоток сохранён',
  'qc.item.tts_fits': 'Речь укладывается в слоты',
  'qc.item.first_candidate_fit': 'Доля попаданий с первого дубля',
  'qc.item.tts_provider': 'Провайдер речи',
  'qc.item.clicks': 'Проверка щелчков на границах правок',
  'qc.item.captions': 'Субтитры',
  'qc.item.clean_captions': 'Чистые субтитры',
  'qc.item.back_asr': 'Проверка разборчивости (back-ASR)',
  'qc.consent.fail': ({ voice }) => `Для голоса «${voice}» нет действующей записи согласия.`,
  'qc.consent.ok': 'Ни один голос, требующий согласия, не используется без действующей записи.',
  'qc.video.ok': ({ codec, width, height, fps }) =>
    `Видеопоток совпадает с исходником (${codec} ${width}x${height} @ ${fps}) и смуксирован с -c:v copy.`,
  'qc.video.mismatch': ({ source, output }) =>
    `Несовпадение видеопотока: исходник ${source}, результат ${output}.`,
  'qc.video.error': ({ error }) => `Не удалось проверить потоки: ${error}`,
  'qc.loudness.unmeasured': 'Не удалось измерить интегральную громкость.',
  'qc.loudness.adult': ({ lufs }) =>
    `${lufs} LUFS (оригинальное аудио сохранено; целевой диапазон для соцсетей — от -16 до -14 LUFS).`,
  'qc.loudness.normal': ({ lufs, target }) => `${lufs} LUFS (цель ${target} LUFS).`,
  'qc.peak.unmeasured': 'Не удалось измерить истинный пик.',
  'qc.peak.ok': ({ peak, limit }) => `${peak} dBTP (предел ${limit} dBTP).`,
  'qc.duration.unprobed': 'Не удалось определить длительность результата.',
  'qc.duration.ok': ({ output, source, drift }) =>
    `Результат ${output} с против исходника ${source} с (расхождение ${drift} с).`,
  'qc.audio.copied': 'Оригинальный аудиопоток скопирован бит в бит.',
  'qc.audio.reencoded':
    'Кодек исходного аудио не поддерживается выбранным контейнером; для версии 18+ аудио перекодировано.',
  'qc.tts.tooLong': ({ count, ids }) =>
    `${count} ${pluralRu(
      Number(count),
      'фрагмент потребовал',
      'фрагмента потребовали',
      'фрагментов потребовали',
    )} ускорения более +10% и ${pluralRu(Number(count), 'был обрезан', 'были обрезаны', 'были обрезаны')}: ${ids}. Выберите фразу короче или увеличьте слот.`,
  'qc.tts.ok': ({ count, fitted }) =>
    `Все синтезированные фрагменты (${count}) укладываются в свои слоты (${fitted} — растяжением с сохранением высоты тона ≤ +10%).`,
  'qc.tts.none': 'В этом варианте нет синтезированной речи.',
  'qc.firstRate': ({ pct }) =>
    `${pct}% фрагментов укладываются с первого дубля (скорость 0); цель — ≥ 90%.`,
  'qc.provider.placeholder':
    'Для хотя бы одного фрагмента использован голос-заглушка (тон); для публикации назначьте настоящий TTS-провайдер.',
  'qc.provider.ok': ({ providers }) => `Синтезировано через: ${providers}.`,
  'qc.clicks': ({ jump, threshold }) =>
    `Максимальный скачок сэмпла у границ правок: ${jump} (порог ${threshold}).`,
  'qc.captions.none': 'Нет транскрипта или фрагментов для субтитров; файлы SRT/VTT пусты.',
  'qc.captions.cleanWarn': ({ count, words }) =>
    `В чистых субтитрах осталось отмеченных слов: ${count} (${words}). Проверьте фрагменты, оставленные как «оставить», или текст замены.`,
  'qc.captions.cleanOk': ({ count }) =>
    `Записано реплик: ${count}; отмеченных слов не осталось.`,
  'qc.captions.ok': ({ count, slots }) =>
    `Записано реплик: ${count}, применено изменённых фрагментов: ${slots}.`,
  'qc.backasr.notInstalled':
    'Распознавание речи недоступно; автоматическая проверка распознавания слов не выполнялась.',
  'qc.backasr.summary': ({ mean, count, target }) =>
    `Средняя полнота распознавания слов ${mean}% на ${count} ${pluralRu(
      Number(count),
      'фрагменте',
      'фрагментах',
      'фрагментах',
    )} (цель — ≥ ${target}%).`,
  'qc.backasr.below': ({ misses }) =>
    `Ниже цели: ${misses}. Попробуйте более чёткий голос или более длинный слот.`,
  'qc.backasr.noAudio': 'Не было подходящего аудио фрагментов для проверки.',
  'qc.backasr.error': ({ error }) => `Проверка back-ASR не выполнена: ${error}`,

  // ---------------------------------------------------------------- runtime: job messages + warnings
  'job.startingAnalysis': 'Запуск анализа',
  'job.analysisComplete': 'Анализ завершён',
  'job.analysisFailed': 'Анализ не удался',
  'job.startingRender': 'Запуск рендера',
  'job.queued': 'В очереди',
  'job.renderComplete': 'Рендер завершён',
  'job.renderFailed': 'Рендер не удался',
  'job.hashAudio': 'Хэширование исходника и подготовка аудио для анализа',
  'job.resolvingTranscript': 'Получение транскрипта',
  'job.detecting': 'Поиск русского и английского мата',
  'job.planning': 'Планирование фрагментов',
  'job.preparingRender': 'Подготовка рендера',
  'job.synthesizing': ({ count, workers }) =>
    `Синтез фрагментов (${count}) в ${workers} ${pluralRu(
      Number(workers),
      'поток',
      'потока',
      'потоков',
    )}`,
  'job.synthesized': ({ slot, done, total }) => `Синтезировано ${slot} (${done}/${total})`,
  'job.mixGraph': 'Сборка графа микса FFmpeg',
  'job.mixing': 'Сведение аудио и муксирование скопированного видео',
  'job.copyingAdult': 'Копирование оригинальных потоков для версии 18+',
  'job.writingCaptions': 'Запись субтитров',
  'job.runningQc': 'Запуск QC',
  'job.doneQc': ({ overall }) => `Готово — QC: ${overall}`,
  'warn.noAsr': "Модуль распознавания речи не установлен. Запустите BANCUT.bat и повторите анализ.",
  'warn.noMatches':
    'В этом транскрипте не найдено русского или английского мата по словарю. При необходимости добавьте фрагменты вручную.',

  // ---------------------------------------------------------------- player / timeline / transcript / captions
  'player.play': '▶ Запустить',
  'player.pause': '❚❚ Пауза',
  'player.playAria': 'Воспроизвести',
  'player.pauseAria': 'Пауза',
  'player.mute': '🔊 Выключить звук',
  'player.unmute': '🔇 Включить звук',
  'player.hint': 'Клик по волне — перемотка · клик по маркеру — выбор фрагмента',
  'timeline.seekAria': 'Перемотка по исходному клипу',
  'timeline.slotTitle': ({ text, action, start, end }) =>
    `${text} — ${action} (${start} с–${end} с)`,
  'timeline.slotAria': ({ text, action }) => `Фрагмент ${text}, ${action}`,
  'transcript.source': ({ value }) => `источник: ${value}`,
  'transcript.engine': ({ value }) => `движок: ${value}`,
  'transcript.model': ({ value }) => `модель: ${value}`,
  'transcript.lang': ({ value }) => `язык: ${value}`,
  'transcript.cues': ({ count }) =>
    `${count} ${pluralRu(Number(count), 'реплика', 'реплики', 'реплик')}`,
  'transcript.words': ({ count }) =>
    `${count} ${pluralRu(Number(count), 'слово', 'слова', 'слов')}`,
  'transcript.analysisTime': ({ ms }) => `анализ ${ms} мс`,
  'transcript.fileAria': 'Файл транскрипта',
  'transcript.none': 'нет',
  'transcript.hint': "BANCUT автоматически распознаёт речь. При желании замените расшифровку исправленным файлом SRT, VTT или JSON.",
  'transcript.loading': 'Загрузка транскрипта…',
  'transcript.empty': "Расшифровки пока нет. Если распознавание не удалось, повторите анализ.",
  'transcript.colStart': 'Начало',
  'transcript.colEnd': 'Конец',
  'transcript.colText': 'Текст реплики',
  'captions.variantAria': 'Вариант субтитров',
  'captions.formatAria': 'Формат субтитров',
  'captions.cueCount': ({ count }) =>
    `${count} ${pluralRu(Number(count), 'реплика', 'реплики', 'реплик')}`,
  'captions.empty': "Для этой версии пока нет субтитров.",
  'captions.loadingCaptions': 'Загрузка субтитров…',

  // ---------------------------------------------------------------- settings
  'settings.heading': 'Настройки проекта',
  'settings.description': 'Описание',
  'settings.tags': 'Теги (через запятую)',
  'settings.tagsPlaceholder': 'клип, интервью, ru',
  'settings.modeAnnotate': 'Разметка — только поиск и проверка',
  'settings.modeClean': 'Чистка — подготовить безопасный для эфира вариант',
  'settings.langAuto': 'Авто (по письменности)',
  'settings.defaultCleanAction': 'Действие чистого варианта по умолчанию',
  'settings.speechProvider': 'Провайдер речи',
  'settings.providerAuto': 'Авто (лучший доступный)',
  'settings.providerSapi': 'Windows SAPI (офлайн)',
  'settings.providerEdge': 'Edge Neural (сеть)',
  'settings.providerPlaceholder': 'Заглушка-тон (отмечается в QC)',
  'settings.targetLufs': 'Целевая громкость (LUFS)',
  'settings.maxTruePeak': 'Макс. истинный пик (dBTP)',
  'settings.errLufs': 'Целевая громкость должна быть от -30 до -5 LUFS.',
  'settings.errPeak': 'Макс. истинный пик должен быть от -6 до 0 dBTP.',
  'settings.save': 'Сохранить настройки',
  'settings.saved': 'Сохранено. Хэш плана и предпроверка обновлены.',
  'settings.source':
    'Исходник: {filename} · {codec} {width}×{height} @ {fps} · аудио {acodec} {rate} Гц / {channels} кан.',
  'settings.dangerHeading': 'Опасная зона',
  'settings.dangerHint':
    'Удаление проекта стирает загруженное видео, рендеры, субтитры и QC-отчёты с этого компьютера.',
  'settings.deleteProject': 'Удалить проект',
  'settings.confirmDelete': ({ name }) =>
    `Удалить проект «${name}» и все его рендеры? Это действие необратимо.`,

  // ---------------------------------------------------------------- voices panel
  'voices.catalog': 'Каталог голосов',
  'voices.addCustom': '+ Свой голос',
  'voices.displayName': 'Отображаемое имя',
  'voices.displayNamePlaceholder': 'напр. Студийный голос RU',
  'voices.providerVoice': 'Голос провайдера',
  'voices.language': 'Язык',
  'voices.gender': 'Пол',
  'voices.style': 'Стиль',
  'voices.description': 'Описание',
  'voices.requiresConsent':
    'Перед синтезом нужна запись согласия (рекомендуется для клонированных и лицензированных голосов)',
  'voices.create': 'Создать свой голос',
  'voices.formHint':
    'Свои голоса привязывают понятное название к установленному голосу SAPI или нейросетевому голосу Edge. По умолчанию используйте лицензированные синтетические голоса; клонированный голос реального человека требует явной записи согласия с указанием области использования.',
  'voices.available': 'доступен',
  'voices.unavailable': 'недоступен',
  'voices.custom': 'свой',
  'voices.consentOk': 'согласие есть',
  'voices.consentRequired': 'нужно согласие',
  'voices.hideConsents': 'Скрыть согласия',
  'voices.consentsCount': ({ count }) => `Согласия (${count})`,
  'voices.empty': 'API не вернул ни одного голоса.',
  'voices.consentHeading': ({ name }) => `Записи согласий — ${name}`,
  'voices.noConsents': 'Для этого голоса пока нет записей согласий.',
  'voices.signed': ({ date }) => `Подписано ${date}`,
  'voices.expires': ({ date }) => `действует до ${date}`,
  'voices.noExpiry': 'без срока',
  'voices.evidence': ({ evidence }) => `подтверждение: ${evidence}`,
  'voices.signer': 'Подписант',
  'voices.subject': 'Субъект (владелец голоса)',
  'voices.scope': 'Область действия',
  'voices.scopePlaceholder': 'напр. Дубляж для онлайн-публикации, 2026',
  'voices.evidenceRef': 'Ссылка на подтверждение',
  'voices.evidencePlaceholder': 'Номер договора / путь к файлу',
  'voices.signedDate': 'Дата подписания',
  'voices.expiresOptional': 'Действует до (необязательно)',
  'voices.notes': 'Заметки',
  'voices.addConsent': 'Добавить запись согласия',
  'voices.phrasebank': 'Банк фраз',
  'voices.phrases': ({ count }) =>
    `${count} ${pluralRu(Number(count), 'фраза', 'фразы', 'фраз')}`,
  'voices.errVoiceRequired': 'Нужно указать отображаемое имя и голос провайдера.',
  'voices.errConsentRequired':
    'Для записи согласия нужны подписант, субъект и область действия.',
  'voices.confirmDeleteVoice': ({ name }) =>
    `Удалить свой голос «${name}» и его записи согласий?`,
  'voices.confirmDeleteConsent':
    'Удалить эту запись согласия? Рендеры с голосом, требующим согласия, будут заблокированы.',

  // ---------------------------------------------------------------- api client fallbacks
  'api.validationError': 'Ошибка валидации',
  'api.invalidValue': 'недопустимое значение',
  'api.requestFailed': 'Запрос не выполнен',
  'api.networkError': ({ message }) =>
    `Не удаётся связаться с API BANCUT (${message}). Сервер запущен?`,
  'api.networkErrorShort': 'сетевая ошибка',
};

const dictionaries: Record<UiLang, Record<TranslationKey, Entry>> = { en, ru };

function renderEntry(entry: Entry, vars: Vars): string {
  if (typeof entry === 'function') return entry(vars);
  return entry.replace(/\{(\w+)\}/g, (match, name: string) => (name in vars ? String(vars[name]) : match));
}

export function translate(lang: UiLang, key: TranslationKey, vars: Vars = {}): string {
  return renderEntry(dictionaries[lang][key] ?? en[key], vars);
}

function tFor(lang: UiLang): TFunction {
  return (key, vars) => translate(lang, key, vars);
}

function readSavedLang(): UiLang | null {
  if (typeof window === 'undefined') return null;
  try {
    const saved = window.localStorage.getItem(STORAGE_KEY) ?? window.localStorage.getItem('dubcut.uiLang');
    if (saved === 'en' || saved === 'ru') return saved;
  } catch {
    /* storage can be unavailable in hardened browser modes */
  }
  return null;
}

function detectNavigatorLang(): UiLang {
  if (typeof navigator === 'undefined') return 'en';
  const list = navigator.languages && navigator.languages.length ? navigator.languages : [navigator.language];
  for (const item of list) {
    const primary = item?.toLowerCase().split('-')[0];
    if (primary === 'ru' || primary === 'en') return primary;
  }
  return 'en';
}

function detectInitialLang(): UiLang {
  return readSavedLang() ?? detectNavigatorLang();
}

let activeLang: UiLang = detectInitialLang();

/** Current UI language for non-React helpers (API client error strings). */
export function currentLang(): UiLang {
  return activeLang;
}

export function setCurrentLang(lang: UiLang): void {
  activeLang = lang;
}

interface I18nValue {
  lang: UiLang;
  setLang: (lang: UiLang) => void;
  t: TFunction;
}

const I18nContext = createContext<I18nValue | null>(null);

export function I18nProvider({ children }: { children: ReactNode }) {
  const [lang, setLangState] = useState<UiLang>(detectInitialLang);

  useEffect(() => {
    activeLang = lang;
    document.documentElement.lang = lang;
    document.title = translate(lang, 'app.documentTitle');
    try {
      window.localStorage.setItem(STORAGE_KEY, lang);
    } catch {
      /* ignore persistence failures */
    }
  }, [lang]);

  const setLang = useCallback((next: UiLang) => {
    setLangState(next);
  }, []);

  const value = useMemo<I18nValue>(() => ({ lang, setLang, t: tFor(lang) }), [lang, setLang]);

  return <I18nContext.Provider value={value}>{children}</I18nContext.Provider>;
}

export function useI18n(): I18nValue {
  const ctx = useContext(I18nContext);
  if (!ctx) throw new Error('useI18n must be used inside I18nProvider.');
  return ctx;
}

// ---------------------------------------------------------------- enum label helpers

const STATUS_KEYS: Record<string, TranslationKey> = {
  uploaded: 'status.uploaded',
  analyzing: 'status.analyzing',
  review: 'status.review',
  rendering: 'status.rendering',
  rendered: 'status.rendered',
  failed: 'status.failed',
  queued: 'status.queued',
  running: 'status.running',
  done: 'status.done',
  pass: 'status.pass',
  warn: 'status.warn',
  fail: 'status.fail',
  skipped: 'status.skipped',
};

const MODE_KEYS: Record<string, TranslationKey> = {
  annotate: 'mode.annotate',
  dub: 'mode.dub',
  clean: 'mode.clean',
};

const ACTION_KEYS: Record<string, TranslationKey> = {
  keep: 'action.keep',
  mute: 'action.mute',
  bleep: 'action.bleep',
  substitute: 'action.substitute',
  dub: 'action.dub',
  insert: 'action.insert',
};

const VARIANT_KEYS: Record<string, TranslationKey> = {
  edited: 'variant.edited',
  clean: 'variant.clean',
  adult: 'variant.adult',
};

const VARIANT_SHORT_KEYS: Record<string, TranslationKey> = {
  edited: 'variantShort.edited',
  clean: 'variantShort.clean',
  adult: 'variantShort.adult',
};

const QUALITY_KEYS: Record<string, TranslationKey> = {
  draft: 'quality.draft',
  final: 'quality.final',
};

const FIT_KEYS: Record<string, TranslationKey> = {
  natural: 'fit.natural',
  fitted: 'fit.fitted',
  short: 'fit.short',
  too_long: 'fit.too_long',
};

const GENDER_KEYS: Record<string, TranslationKey> = {
  female: 'gender.female',
  male: 'gender.male',
  neutral: 'gender.neutral',
};

const VOICE_QUALITY_KEYS: Record<string, TranslationKey> = {
  draft: 'vquality.draft',
  final: 'vquality.final',
  both: 'vquality.both',
};

function pickLabel(t: TFunction, keys: Record<string, TranslationKey>, value: string): string {
  const key = Object.hasOwn(keys, value) ? keys[value] : undefined;
  return key ? t(key) : value;
}

export function statusLabel(t: TFunction, status: string): string {
  return pickLabel(t, STATUS_KEYS, status);
}

export function modeLabel(t: TFunction, mode: string): string {
  return pickLabel(t, MODE_KEYS, mode);
}

export function actionLabel(t: TFunction, action: string): string {
  return pickLabel(t, ACTION_KEYS, action);
}

export function variantLabel(t: TFunction, variant: string): string {
  return pickLabel(t, VARIANT_KEYS, variant);
}

export function variantShortLabel(t: TFunction, variant: string): string {
  return pickLabel(t, VARIANT_SHORT_KEYS, variant);
}

export function qualityLabel(t: TFunction, quality: string): string {
  return pickLabel(t, QUALITY_KEYS, quality);
}

export function fitStatusLabel(t: TFunction, status: string): string {
  return pickLabel(t, FIT_KEYS, status);
}

export function genderLabel(t: TFunction, gender: string): string {
  return pickLabel(t, GENDER_KEYS, gender);
}

export function voiceQualityLabel(t: TFunction, quality: string): string {
  return pickLabel(t, VOICE_QUALITY_KEYS, quality);
}

// The API also serves scripts and stored reports. Translate known display messages
// at the UI boundary and preserve unrecognized diagnostics verbatim.
const messageKeys = new Map<string, TranslationKey>();
for (const key of Object.keys(en) as TranslationKey[]) {
  const entry = en[key];
  if (typeof entry === 'string' && /^(pre|qc|job|warn|health|pipeline|voices)\./.test(key)) {
    messageKeys.set(entry, key);
  }
}

const messagePatterns: [RegExp, TranslationKey][] = [
  [/^Synthesizing (?<count>\d+) span\(s\) with up to (?<workers>\d+) worker\(s\)$/, 'job.synthesizing'],
  [/^Synthesized (?<slot>.+) \((?<done>\d+)\/(?<total>\d+)\)$/, 'job.synthesized'],
  [/^Done — QC (?<overall>\w+)$/, 'job.doneQc'],
  [/^Missing text for spans: (?<ids>.+)$/, 'pre.text.missing'],
  [/^Provider '(?<provider>.+)' is available\.$/, 'pre.tts.ok'],
  [/^Flagged terms in metadata: (?<words>.+)\. Clean metadata before publishing to broad feeds\.$/, 'pre.metadata.flagged'],
  [/^(?<count>\d+) span\(s\) are left as 'keep' in the clean variant\.$/, 'pre.clean.warn'],
  [/^Video stream matches source \((?<codec>\S+) (?<width>\d+)x(?<height>\d+) @ (?<fps>.+)\) and was muxed with -c:v copy\.$/, 'qc.video.ok'],
  [/^(?<lufs>[-.\d]+) LUFS \(target (?<target>[-.\d]+) LUFS\)\.$/, 'qc.loudness.normal'],
  [/^(?<lufs>[-.\d]+) LUFS \(original audio preserved; social-ready target is -16 to -14 LUFS\)\.$/, 'qc.loudness.adult'],
  [/^(?<peak>[-.\d]+) dBTP \(limit (?<limit>[-.\d]+) dBTP\)\.$/, 'qc.peak.ok'],
  [/^Output (?<output>[\d.]+)s vs source (?<source>[\d.]+)s \(drift (?<drift>[\d.]+)s\)\.$/, 'qc.duration.ok'],
  [/^Largest sample jump near edit boundaries: (?<jump>[\d.]+) \(threshold (?<threshold>[\d.]+)\)\.$/, 'qc.clicks'],
  [/^(?<count>\d+) cue\(s\) written with (?<slots>\d+) edited span\(s\) applied\.$/, 'qc.captions.ok'],
  [/^(?<count>\d+) cue\(s\) written; no flagged words remain\.$/, 'qc.captions.cleanOk'],
  [/^Synthesized with: (?<providers>.+)\.$/, 'qc.provider.ok'],
  [/^All (?<count>\d+) synthesized span\(s\) fit their slots \((?<fitted>\d+) via pitch-preserving stretch ≤ \+10%\)\.$/, 'qc.tts.ok'],
  [/^(?<pct>\d+)% of spans fit on the first \(rate 0\) take; target is ≥ 90%\.$/, 'qc.firstRate'],
];

export function localizeMessage(t: TFunction, text?: string | null): string {
  if (!text) return '';
  const key = messageKeys.get(text);
  if (key) return t(key);
  const separator = text.indexOf(': ');
  if (separator > 0) {
    const label = messageKeys.get(text.slice(0, separator));
    if (label?.startsWith('pre.item.')) {
      return t(label) + ': ' + localizeMessage(t, text.slice(separator + 2));
    }
  }
  for (const [pattern, translation] of messagePatterns) {
    const vars = pattern.exec(text)?.groups;
    if (vars) {
      if (vars.overall) vars.overall = statusLabel(t, vars.overall);
      return t(translation, vars);
    }
  }
  return text;
}
