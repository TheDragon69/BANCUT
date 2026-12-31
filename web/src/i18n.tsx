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
  'library.title': 'Recent projects',
  'library.delete': ({ name }) => `Delete project “${name}”`,
  'library.cleanup': 'Clear Cache',
  'library.confirmCleanup': 'Permanently delete ALL projects and clear the entire cache? This includes projects hidden by search, imported copies, transcripts, internal renders and reports. Original files and exports outside BANCUT will stay. This cannot be undone.',
  'library.cleaned': 'All projects deleted and cache cleared.',
  'library.noSource': 'No source',
  'library.reimport': 'To play or render again, import the original video as a new project.',
  'pre.item.video': 'Source video',
  'pre.missingSource': 'Source media is missing.',
  'warn.cleanupBusy': 'Wait for analysis and rendering to finish.',
  'warn.deleteBusy': 'A job is still running for this project.',
  'warn.storageBusy': 'Storage is busy. Try again after the current operation.',
  'warn.cleanupFailed': 'Cleanup incomplete. Close open files and retry.',
  'library.search': 'Search projects',
  'library.none': 'No matching projects',
  'library.name': 'Name',
  'library.duration': 'Duration',
  'library.flags': 'Detections',
  'library.updated': 'Last updated',
  'library.status': 'Status',
  'library.clear': 'Clear search',
  'health.system': 'System',
  'health.checking': 'Checking connection…',
  'upload.drop': 'Drop a video here',
  'upload.release': 'Release to import',
  'upload.single': 'Choose one video at a time.',
  'upload.choose': 'Import video',
  'upload.about': 'Find profanity in English or Russian speech and export a clean video.',
  'player.volume': 'Volume',
  'player.speed': 'Playback speed',
  'player.previous': 'Previous detection',
  'player.next': 'Next detection',
  'player.fullscreen': 'Full screen',
  'player.unsupported': 'The player can’t open this source. Convert the video to a supported format before importing.',
  'render.history': 'Export history',
  'render.autosave': 'Changes save automatically for this project.',
  'render.clean': 'Clean export',
  'project.source': 'Original audio',
  'nav.skip': 'Skip to content',
  'pre.text.missing': "Missing text for spans: {ids}",
  'pre.item.text': "Replacement text",
  'warn.noSpeech': "No speech detected in the video.",
  'job.transcribing': "Transcribing audio",
  'job.transcribingWindow': ({ device, index, total }) => `Transcribing audio · ${device} · ${index}/${total}`,
  'transcript.cached': 'Cached transcript',
  'upload.options': 'Import settings',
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
  'app.documentTitle': 'BANCUT — speech cleanup',
  'app.brandSub': 'Speech cleanup · RU / EN',
  'nav.mainAria': 'Main sections',
  'nav.projects': 'Projects',
  'nav.voices': 'Voices',
  'heading.projects': 'Projects',
  'heading.project': 'Review & render',
  'heading.voices': 'Voices & consent',
  'lang.groupLabel': 'Interface language',
  'lang.enTitle': 'English interface',
  'lang.ruTitle': 'Russian interface',
  'lang.enAria': 'Switch interface language to English',
  'lang.ruAria': 'Switch interface language to Russian',
  'footer.pipelineNote': 'Automatic transcription · Local video export',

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
  'status.review': 'In review',
  'status.rendering': 'rendering',
  'status.rendered': 'Exported',
  'status.failed': 'failed',
  'status.queued': 'queued',
  'status.running': 'running',
  'status.done': 'done',
  'status.pass': 'pass',
  'status.warn': 'warn',
  'status.fail': 'fail',
  'status.skipped': 'skipped',
  'action.mute': 'Gradual mute',
  'action.bleep': 'Bleep',
  'action.substitute': 'Substitute',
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
  'upload.languageHint': 'Speech language',
  'upload.langAuto': 'Auto-detect',
  'lang.english': 'English',
  'lang.russian': 'Russian',
  'projects.emptyTitle': 'No projects yet',
  'projects.emptyText': 'Imported videos will appear here.',
  'projects.metaDetections': ({ count }) =>
    `${count} ${pluralEn(Number(count), 'detection', 'detections')}`,
  'projects.updated': ({ date }) => `updated ${date}`,
  'projects.open': 'Open →',

  // ---------------------------------------------------------------- project view
  'project.back': '← Back to projects',
  'project.backShort': 'Projects',
  'project.loading': 'Loading project…',
  'project.tabsAria': 'Project sections',
  'project.tabReview': 'Timeline',
  'project.tabTranscript': 'Transcript',
  'project.tabCaptions': 'Captions',
  'project.tabSettings': 'Settings',
  'project.jobRendering': 'Rendering',
  'project.jobAnalyzing': 'Analyzing',
  'project.queued': 'Queued…',
  'project.working': 'Working…',
  'project.reanalyzeTitle': 'Run transcription and detection again',
  'project.reanalyzing': 'Analyzing…',
  'project.reanalyze': 'Re-run analysis',
  'project.connectionIssue': ({ error }) => `Connection issue: ${error}`,
  'project.playerTitle': 'Source video',
  'project.playerSubtitle': 'Original picture and sound',
  'project.captionsHeading': 'Captions preview',
  'project.captionsSubtitle': 'These captions match the clean export.',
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

  // ---------------------------------------------------------------- preflight

  'preflight.heading': 'Preflight',
  'preflight.ready': 'ready',
  'preflight.blocked': 'blocked',

  // ---------------------------------------------------------------- runtime: preflight items (server-generated)
  'pre.item.metadata': 'Title / description / tags',
  'pre.item.clean_plan': 'Speech cleanup',
  'pre.timing.conflict': 'Overlapping audio edits. Check the transcript timing and run analysis again.',
  'pre.clean.incomplete': 'Run analysis again before rendering.',
  'pre.item.timing': 'Audio timing',
  'pre.item.consent': 'Voice consent',
  'pre.item.tts_provider': 'Speech provider',
  'pre.item.captions': 'Captions source',
  'pre.metadata.flagged': ({ words }) =>
    `Flagged terms in metadata: ${words}. Clean metadata before publishing to broad feeds.`,
  'pre.metadata.emptyTitle': 'Title is empty.',
  'pre.metadata.ok': 'No flagged terms found in metadata.',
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
  'pre.captions.ok': 'Transcript available for SRT/VTT captions.',
  'pre.captions.warn':
    'No transcript available: captions will only cover slots and may be empty.',

  // ---------------------------------------------------------------- render panel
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
  'render.failedDefault': 'Render failed.',
  'render.heading': 'Export',
  'render.container': 'Format',
  'render.containerAuto': 'Auto',
  'render.encoder': 'Video',
  'render.original': 'Original (fastest)',
  'render.gpuHint': 'NVENC converts video to H.264 on an NVIDIA GPU. Auto selects MP4. Re-encoding can reduce quality.',
  'job.gpuCheck': 'Checking NVIDIA hardware encoding',
  'job.gpuMix': 'Mixing audio and encoding H.264 on GPU (NVENC)',
  'job.gpuUnavailable': 'NVENC could not encode this video. Check FFmpeg and the NVIDIA driver or choose original video.',
  'job.gpuFormat': 'Use original video for HDR, rotated, interlaced or odd-sized footage.',
  'qc.item.video_encoded': 'GPU video encoding',
  'qc.nvenc': 'NVENC produced H.264 at the original resolution.',
  'render.jobRunning': 'Render job running…',
  'render.renderButton': 'Export clean video…',
  'render.choosing': 'Choosing file…',
  'render.chooseHint': 'Choose a filename and click Save to start.',
  'job.dialogUnavailable': 'Could not open the local Save As dialog.',
  'job.dialogLocal': 'Open BANCUT on localhost to choose a destination.',
  'job.dialogProject': "Choose a folder outside BANCUT's project storage.",
  'job.dialogChanged': 'The project changed. Refresh before rendering.',
  'job.dialogFile': 'Choose a regular video file.',
  'render.saveAs': 'Save video as…',
  'render.saved': 'Video saved',
  'render.saveError': 'Could not save the video.',
  'render.saveHint': 'To choose a folder, right-click and select “Save link as…”.',
  'render.details': 'Captions, audio & quality report',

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
  'qc.tts.none': 'No synthesized speech.',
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
  'warn.noAsr': "Speech recognition is missing. Restart BANCUT to install it, then retry analysis.",
  'warn.noMatches':
    'No RU/EN profanity matched the lexicon in this transcript.',

  // ---------------------------------------------------------------- player / timeline / transcript / captions
  'player.play': 'Play',
  'player.pause': 'Pause',
  'player.playAria': 'Play',
  'player.pauseAria': 'Pause',
  'player.mute': 'Mute',
  'player.unmute': 'Unmute',
  'player.hint': 'Drag to seek or select a marker.',
  'timeline.seekAria': 'Seek within the source clip',
  'timeline.marker': ({ start, end }) => `${start}–${end} s`,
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
  'captions.formatAria': 'Caption format',
  'captions.cueCount': ({ count }) => `${count} ${pluralEn(Number(count), 'cue', 'cues')}`,
  'captions.empty': "No captions yet.",
  'captions.loadingCaptions': 'Loading captions…',

  // ---------------------------------------------------------------- settings
  'settings.heading': 'Project settings',
  'settings.description': 'Description',
  'settings.tags': 'Tags (comma separated)',
  'settings.tagsPlaceholder': 'clip, interview, ru',
  'settings.langAuto': 'Auto (per script)',
  'settings.defaultCleanAction': 'Audio cleanup',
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
    `Delete project "${name}", its internal files and its unshared cache? This cannot be undone.`,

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
  'library.title': 'Последние проекты',
  'library.delete': ({ name }) => `Удалить проект «${name}»`,
  'library.cleanup': 'Очистить кэш',
  'library.confirmCleanup': 'Удалить ВСЕ проекты и очистить весь кэш? Будут удалены даже скрытые поиском проекты, копии видео, расшифровки, внутренние рендеры и отчёты. Оригиналы и экспортированные файлы вне BANCUT сохранятся. Это действие необратимо.',
  'library.cleaned': 'Все проекты удалены, кэш очищен.',
  'library.noSource': 'Нет видео',
  'library.reimport': 'Для воспроизведения или повторного экспорта импортируйте оригинал в новый проект.',
  'pre.item.video': 'Исходное видео',
  'pre.missingSource': 'Исходное видео недоступно.',
  'warn.cleanupBusy': 'Дождитесь завершения анализа и рендеринга.',
  'warn.deleteBusy': 'В этом проекте ещё выполняется задача.',
  'warn.storageBusy': 'Дождитесь завершения текущей операции и повторите попытку.',
  'warn.cleanupFailed': 'Очистка не завершена. Закройте открытые файлы и повторите попытку.',
  'library.search': 'Поиск проектов',
  'library.none': 'Совпадений нет',
  'library.name': 'Название',
  'library.duration': 'Длительность',
  'library.flags': 'Найдено',
  'library.updated': 'Изменён',
  'library.status': 'Статус',
  'library.clear': 'Сбросить поиск',
  'health.system': 'Система',
  'health.checking': 'Проверка соединения…',
  'upload.drop': 'Перетащите видео сюда',
  'upload.release': 'Отпустите для импорта',
  'upload.single': 'Выберите один видеофайл.',
  'upload.choose': 'Импортировать видео',
  'upload.about': 'Найдите мат в русской и английской речи и сохраните видео без него.',
  'player.volume': 'Громкость',
  'player.speed': 'Скорость воспроизведения',
  'player.previous': 'Предыдущая отметка',
  'player.next': 'Следующая отметка',
  'player.fullscreen': 'На весь экран',
  'player.unsupported': 'Проигрыватель не может открыть исходник. Перед импортом преобразуйте видео в поддерживаемый формат.',
  'render.history': 'История экспорта',
  'render.autosave': 'Изменения сохраняются в проекте автоматически.',
  'render.clean': 'Экспорт без мата',
  'project.source': 'Исходный звук',
  'nav.skip': 'К содержимому',
  'pre.text.missing': "Нет текста для фрагментов: {ids}",
  'pre.item.text': "Текст замены",
  'warn.noSpeech': "В видео не обнаружена речь.",
  'job.transcribing': "Распознавание речи",
  'job.transcribingWindow': ({ device, index, total }) => `Распознавание речи · ${device} · ${index}/${total}`,
  'transcript.cached': 'Транскрипт из кеша',
  'upload.options': 'Настройки импорта',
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
  'app.documentTitle': 'BANCUT — очистка речи',
  'app.brandSub': 'Очистка речи · RU / EN',
  'nav.mainAria': 'Основные разделы',
  'nav.projects': 'Проекты',
  'nav.voices': 'Голоса',
  'heading.projects': 'Проекты',
  'heading.project': 'Проверка и рендер',
  'heading.voices': 'Голоса и согласия',
  'lang.groupLabel': 'Язык интерфейса',
  'lang.enTitle': 'Английский язык интерфейса',
  'lang.ruTitle': 'Русский язык интерфейса',
  'lang.enAria': 'Переключить язык интерфейса на английский',
  'lang.ruAria': 'Переключить язык интерфейса на русский',
  'footer.pipelineNote': 'Автоматическая расшифровка · Локальный экспорт видео',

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
  'status.review': 'На проверке',
  'status.rendering': 'рендер',
  'status.rendered': 'Экспортирован',
  'status.failed': 'ошибка',
  'status.queued': 'в очереди',
  'status.running': 'выполняется',
  'status.done': 'готово',
  'status.pass': 'пройдено',
  'status.warn': 'предупреждение',
  'status.fail': 'ошибка',
  'status.skipped': 'пропущено',
  'action.mute': 'Плавное приглушение',
  'action.bleep': 'Запикать',
  'action.substitute': 'Заменить',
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
  'upload.languageHint': 'Язык речи',
  'upload.langAuto': 'Автоопределение',
  'lang.english': 'Английский',
  'lang.russian': 'Русский',
  'projects.emptyTitle': 'Проектов пока нет',
  'projects.emptyText': 'Здесь появятся импортированные видео.',
  'projects.metaDetections': ({ count }) =>
    `${count} ${pluralRu(Number(count), 'находка', 'находки', 'находок')}`,
  'projects.updated': ({ date }) => `обновлено ${date}`,
  'projects.open': 'Открыть →',

  // ---------------------------------------------------------------- project view
  'project.back': '← Ко всем проектам',
  'project.backShort': 'Проекты',
  'project.loading': 'Загрузка проекта…',
  'project.tabsAria': 'Разделы проекта',
  'project.tabReview': 'Таймлайн',
  'project.tabTranscript': 'Транскрипт',
  'project.tabCaptions': 'Субтитры',
  'project.tabSettings': 'Настройки',
  'project.jobRendering': 'Рендер',
  'project.jobAnalyzing': 'Анализ',
  'project.queued': 'В очереди…',
  'project.working': 'Выполняется…',
  'project.reanalyzeTitle': 'Повторить расшифровку и поиск',
  'project.reanalyzing': 'Анализ…',
  'project.reanalyze': 'Повторить анализ',
  'project.connectionIssue': ({ error }) => `Проблема с соединением: ${error}`,
  'project.playerTitle': 'Исходное видео',
  'project.playerSubtitle': 'Исходное изображение и звук',
  'project.captionsHeading': 'Предпросмотр субтитров',
  'project.captionsSubtitle': 'Субтитры для готового видео.',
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

  // ---------------------------------------------------------------- preflight

  'preflight.heading': 'Предпроверка',
  'preflight.ready': 'готово',
  'preflight.blocked': 'заблокировано',

  // ---------------------------------------------------------------- runtime: preflight items (server-generated)
  'pre.item.metadata': 'Название / описание / теги',
  'pre.item.clean_plan': 'Очистка речи',
  'pre.timing.conflict': 'Фрагменты пересекаются. Проверьте время в расшифровке и повторите анализ.',
  'pre.clean.incomplete': 'Повторите анализ перед рендером.',
  'pre.item.timing': 'Тайминг звука',
  'pre.item.consent': 'Согласие на голос',
  'pre.item.tts_provider': 'Провайдер речи',
  'pre.item.captions': 'Источник субтитров',
  'pre.metadata.flagged': ({ words }) =>
    `В метаданных найдены отмеченные слова: ${words}. Очистите метаданные перед публикацией в широкие ленты.`,
  'pre.metadata.emptyTitle': 'Название пустое.',
  'pre.metadata.ok': 'Отмеченных слов в метаданных не найдено.',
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
  'pre.captions.ok': 'Транскрипт для субтитров SRT/VTT доступен.',
  'pre.captions.warn':
    'Транскрипта нет: субтитры будут построены только по фрагментам и могут быть пустыми.',

  // ---------------------------------------------------------------- render panel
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
  'render.failedDefault': 'Рендер не удался.',
  'render.heading': 'Экспорт',
  'render.container': 'Формат',
  'render.containerAuto': 'Авто',
  'render.encoder': 'Видео',
  'render.original': 'Оригинал (быстрее)',
  'render.gpuHint': 'NVENC преобразует видео в H.264 на видеокарте NVIDIA. В режиме «Авто» используется MP4. При перекодировании возможна потеря качества.',
  'job.gpuCheck': 'Проверка аппаратного кодирования NVIDIA',
  'job.gpuMix': 'Сведение звука и кодирование H.264 на видеокарте (NVENC)',
  'job.gpuUnavailable': 'NVENC не удалось закодировать видео. Проверьте FFmpeg и драйвер NVIDIA или выберите «Оригинал».',
  'job.gpuFormat': 'Для HDR, видео с поворотом, чересстрочной развёрткой или нечётной шириной либо высотой выберите «Оригинал».',
  'qc.item.video_encoded': 'Кодирование видео на видеокарте',
  'qc.nvenc': 'NVENC закодировал видео в H.264 с исходным разрешением.',
  'render.jobRunning': 'Рендер выполняется…',
  'render.renderButton': 'Экспортировать видео…',
  'render.choosing': 'Выбор файла…',
  'render.chooseHint': 'Выберите имя файла и нажмите «Сохранить».',
  'job.dialogUnavailable': 'Не удалось открыть окно «Сохранить как».',
  'job.dialogLocal': 'Откройте BANCUT на localhost, чтобы выбрать папку.',
  'job.dialogProject': 'Выберите папку вне хранилища проектов BANCUT.',
  'job.dialogChanged': 'Проект изменился. Обновите страницу перед рендером.',
  'job.dialogFile': 'Выберите обычный видеофайл.',
  'render.saveAs': 'Сохранить видео как…',
  'render.saved': 'Видео сохранено',
  'render.saveError': 'Не удалось сохранить видео.',
  'render.saveHint': 'Чтобы выбрать папку, нажмите правой кнопкой и выберите «Сохранить ссылку как…».',
  'render.details': 'Субтитры, звук и отчёт о качестве',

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
  'qc.tts.none': 'Синтез речи не использовался.',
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
  'warn.noAsr': "Модуль распознавания речи не установлен. Перезапустите BANCUT и повторите анализ.",
  'warn.noMatches':
    'В этом транскрипте не найдено русского или английского мата по словарю.',

  // ---------------------------------------------------------------- player / timeline / transcript / captions
  'player.play': 'Запустить',
  'player.pause': 'Пауза',
  'player.playAria': 'Воспроизвести',
  'player.pauseAria': 'Пауза',
  'player.mute': 'Выключить звук',
  'player.unmute': 'Включить звук',
  'player.hint': 'Перетащите указатель или нажмите на отметку.',
  'timeline.seekAria': 'Перемотка по исходному клипу',
  'timeline.marker': ({ start, end }) => `${start}–${end} с`,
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
  'captions.formatAria': 'Формат субтитров',
  'captions.cueCount': ({ count }) =>
    `${count} ${pluralRu(Number(count), 'реплика', 'реплики', 'реплик')}`,
  'captions.empty': "Субтитров пока нет.",
  'captions.loadingCaptions': 'Загрузка субтитров…',

  // ---------------------------------------------------------------- settings
  'settings.heading': 'Настройки проекта',
  'settings.description': 'Описание',
  'settings.tags': 'Теги (через запятую)',
  'settings.tagsPlaceholder': 'клип, интервью, ru',
  'settings.langAuto': 'Авто (по письменности)',
  'settings.defaultCleanAction': 'Очистка звука',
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
    `Удалить проект «${name}», его внутренние файлы и кэш, который не используют другие проекты? Это действие необратимо.`,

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
  [/^Transcribing audio · (?<device>GPU \(CUDA\)|CPU) · (?<index>\d+)\/(?<total>\d+)$/, 'job.transcribingWindow'],
  [/^Synthesizing (?<count>\d+) span\(s\) with up to (?<workers>\d+) worker\(s\)$/, 'job.synthesizing'],
  [/^Synthesized (?<slot>.+) \((?<done>\d+)\/(?<total>\d+)\)$/, 'job.synthesized'],
  [/^Done — QC (?<overall>\w+)$/, 'job.doneQc'],
  [/^Missing text for spans: (?<ids>.+)$/, 'pre.text.missing'],
  [/^Provider '(?<provider>.+)' is available\.$/, 'pre.tts.ok'],
  [/^Flagged terms in metadata: (?<words>.+)\. Clean metadata before publishing to broad feeds\.$/, 'pre.metadata.flagged'],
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
