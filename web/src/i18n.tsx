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
  'upload.relink': 'Relink original',
  'upload.missing': 'Relink the original video. If its content changed, import it as a new project.',
  'upload.locating': 'Opening video…',
  'warn.pickOriginal': 'Use Import video to choose the original.',
  'warn.videoOnly': 'Choose a supported video file.',
  'warn.outsideStorage': 'Choose a video outside BANCUT storage.',
  'warn.cannotOpen': 'Unable to open the selected video.',
  'warn.cannotRead': 'Cannot read the selected video.',
  'warn.stableVideo': 'Select a stable video with audio.',
  'warn.original': 'Cannot overwrite a linked original.',
  'project.cancelJob': 'Cancel this job and discard unfinished output?',
  'project.position': 'Queue',
  'project.eta': 'Stage remaining',
  'job.verify': 'Verifying linked original',
  'job.beginPreview': 'Starting preview',
  'job.extract': 'Extracting analysis audio',
  'job.preview': 'Creating 540p preview',
  'job.previewReady': 'Preview ready',
  'player.proxy': 'Use 540p preview',
  'player.original': 'Use original',
  'cue.search': 'Search all cues',
  'cue.go': 'Go to time',
  'cue.jump': 'Jump to cue start',
  'cue.copy': 'Copy cue',
  'render.older': 'Older exports',
  'render.remove': 'Delete export files',
  'render.confirm': 'Delete this export from the library? A video saved via Save As will be kept.',
  'library.title': 'Recent projects',
  'project.resume': 'Resume analysis',
  'project.stopping': 'Stopping after this step…',
  'project.confirmCancel': 'Cancel analysis and discard unfinished transcription progress?',
  'status.paused': 'Paused',
  'status.cancelled': 'Cancelled',
  'health.cached': ({ count }) => `Cached transcripts · ${count}`,
  'timeline.in': 'Zoom in',
  'timeline.out': 'Zoom out',
  'timeline.fit': 'Fit all',
  'timeline.follow': 'Follow playhead',
  'timeline.pan': 'Scroll timeline',
  'timeline.cluster': ({ count, time }) => `Zoom to ${count} detections at ${time}`,
  'pre.item.clock': 'Audio timeline',
  'pre.realign': 'Run analysis again to align the transcript with the video clock.',
  'job.interrupted': 'Interrupted by restart. Start a new export.',
  'qc.clock': ({ mix, expected, gap }) => `Mix ${mix}s, analysis ${expected}s, output discontinuity: ${gap}.`,
  'library.delete': ({ name }) => `Delete project “${name}”`,
  'library.cleanup': 'Clear Cache',
  'library.confirmCleanup': 'Permanently delete all projects and clear the cache? This includes projects hidden by your search.',
  'library.cleanupDetails': 'BANCUT will delete transcripts, reports, internal exports and all video copies, including unfinished ones. Original videos, exports saved outside the projects and installed models will stay on disk.',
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
  'player.loading': 'Loading video…',
  'upload.drop': 'Drop a video here',
  'upload.release': 'Release to import',
  'upload.single': 'Choose one video at a time.',
  'upload.choose': 'Import video',
  'upload.about': 'BANCUT opens the original without copying it. Keep the file in place while you work.',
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
  'warn.noSpeech': "No speech detected in the video.",
  'job.transcribing': "Transcribing audio",
  'transcript.cached': 'Cached transcript',
  'common.chooseFile': "Choose file",
  'common.noFile': "No file selected",
  'pipeline.5': "mix + mux + QC",
  'pipeline.4': 'gradual mute',
  'pipeline.3': "profanity/context planner",
  'pipeline.2': "ASR + alignment",
  'pipeline.1': "VAD/chunking",
  'pipeline.0': "ingest",
  'health.asr': "Local speech recognition with faster-whisper.",
  // ---------------------------------------------------------------- shell / nav
  'app.documentTitle': 'BANCUT — speech cleanup',
  'app.brandSub': 'Speech cleanup · RU / EN',
  'nav.mainAria': 'Main sections',
  'nav.projects': 'Projects',
  'heading.projects': 'Projects',
  'heading.project': 'Review & render',
  'lang.groupLabel': 'Interface language',
  'lang.enTitle': 'English interface',
  'lang.ruTitle': 'Russian interface',
  'lang.enAria': 'Switch interface language to English',
  'lang.ruAria': 'Switch interface language to Russian',
  'footer.pipelineNote': 'Automatic transcription · Local video export',

  // ---------------------------------------------------------------- common
  'common.apply': 'Apply',
  'common.attention': 'Attention',
  'common.confirm': 'OK',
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

  // ---------------------------------------------------------------- upload + projects
  'upload.heading': 'New project',
  'upload.subtitle': "Choose a video to start automatic transcription and analysis.",
  'upload.title': 'Title',
  'upload.languageHint': 'Speech language',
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
  'health.off': 'off',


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
  'pre.item.captions': 'Captions source',
  'pre.metadata.flagged': ({ words }) =>
    `Flagged terms in metadata: ${words}. Clean metadata before publishing to broad feeds.`,
  'pre.metadata.emptyTitle': 'Title is empty.',
  'pre.metadata.ok': 'No flagged terms found in metadata.',
  'pre.timing.ok': 'Every edited span has its own time window.',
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
  'metric.render_time_s': 'Render time (s)',
  'metric.qc_time_s': 'Quality check time (s)',
  'metric.max_jump_time_s': 'Largest jump at (s)',
  'metric.normalization': 'Loudness normalization',
  'metric.measured': 'Measured gain',
  'metric.dynamic': 'Dynamic',
  'metric.off': 'Off',
  'metric.video_codec': 'Video codec',
  'qcview.head': ({ overall }) => `QC ${overall}`,
  'render.failedDefault': 'Render failed.',
  'render.heading': 'Export',
  'render.container': 'Format',
  'render.containerAuto': 'Auto',
  'render.encoder': 'Video',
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
  'render.details': 'Captions & quality report',
  'render.detailsAudio': 'Captions, audio & quality report',

  // ---------------------------------------------------------------- runtime: QC checks (server-generated)
  'qc.item.video_copied': 'Video stream copied',
  'qc.item.loudness': 'Integrated loudness',
  'qc.item.true_peak': 'True peak',
  'qc.item.duration': 'Duration match',
  'qc.item.audio_stream': 'Audio stream preserved',
  'qc.item.clicks': 'Edit-boundary click check',
  'qc.item.captions': 'Captions',
  'qc.item.clean_captions': 'Clean captions',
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
  'qc.clicks': ({ jump, threshold, time }) =>
    `Largest sample jump near edit boundaries: ${jump}${time ? " at " + time : ""} (threshold ${threshold}).`,
  'qc.captions.none': 'No transcript or captionable spans; SRT/VTT files are empty.',
  'qc.captions.cleanWarn': ({ count, words }) =>
    `${count} flagged ${pluralEn(Number(count), 'word', 'words')} remain in clean captions: ${words}. Check transcript timing.`,
  'qc.captions.cleanOk': ({ count }) =>
    `${count} ${pluralEn(Number(count), 'cue', 'cues')} written; no flagged words remain.`,
  'qc.captions.ok': ({ count, slots }) =>
    `${count} ${pluralEn(Number(count), 'cue', 'cues')} written with ${slots} edited ${pluralEn(
      Number(slots),
      'span',
      'spans',
    )} applied.`,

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
  'job.mixGraph': 'Building FFmpeg mix graph',
  'job.mixing': 'Mixing audio and muxing copied video',
  'job.metering': 'Measuring mix loudness',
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
    'Deleting this project removes its internal files. The original video and exports saved outside the project stay on disk.',
  'settings.deleteProject': 'Delete project',
  'settings.confirmDelete': ({ name }) => `Permanently delete the project “${name}”?`,
  'settings.deleteDetails': 'BANCUT will delete the project files and any cached data used only by this project. The original video and exports saved outside the project will stay on disk.',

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
  'upload.relink': 'Указать оригинал',
  'upload.missing': 'Укажите оригинал. Если содержимое изменилось, импортируйте видео в новый проект.',
  'upload.locating': 'Открываем видео…',
  'warn.pickOriginal': 'Нажмите «Импортировать видео» и выберите оригинал.',
  'warn.videoOnly': 'Выберите видеофайл в поддерживаемом формате.',
  'warn.outsideStorage': 'Выберите видео вне папки данных BANCUT.',
  'warn.cannotOpen': 'Не удалось открыть выбранное видео.',
  'warn.cannotRead': 'Не удалось прочитать выбранное видео.',
  'warn.stableVideo': 'Выберите видео со звуком и дождитесь завершения записи файла.',
  'warn.original': 'Нельзя перезаписать оригинал видео.',
  'project.cancelJob': 'Отменить задачу и удалить незавершённый результат?',
  'project.position': 'Очередь',
  'project.eta': 'До конца этапа',
  'job.verify': 'Проверка оригинала',
  'job.beginPreview': 'Подготовка копии для просмотра',
  'job.extract': 'Извлечение аудио',
  'job.preview': 'Создание копии 540p',
  'job.previewReady': 'Копия для просмотра готова',
  'player.proxy': 'Смотреть в 540p',
  'player.original': 'Смотреть оригинал',
  'cue.search': 'Поиск по тексту',
  'cue.go': 'Перейти ко времени',
  'cue.jump': 'К началу реплики',
  'cue.copy': 'Копировать реплику',
  'render.older': 'Ранние экспорты',
  'render.remove': 'Удалить файлы экспорта',
  'render.confirm': 'Удалить этот экспорт из библиотеки? Видео, сохранённое через диалог выбора файла, останется.',
  'library.title': 'Последние проекты',
  'project.resume': 'Продолжить анализ',
  'project.stopping': 'Остановка после текущего этапа…',
  'project.confirmCancel': 'Отменить анализ и удалить промежуточные результаты распознавания?',
  'status.paused': 'Пауза',
  'status.cancelled': 'Отменено',
  'health.cached': ({ count }) => `Расшифровок в кэше · ${count}`,
  'timeline.in': 'Увеличить масштаб',
  'timeline.out': 'Уменьшить масштаб',
  'timeline.fit': 'Показать всё',
  'timeline.follow': 'За курсором',
  'timeline.pan': 'Прокрутка шкалы',
  'timeline.cluster': ({ count, time }) => `Приблизить отметки у ${time} (всего ${count})`,
  'pre.item.clock': 'Синхронизация аудио',
  'pre.realign': 'Повторите анализ, чтобы синхронизировать расшифровку с видео.',
  'job.interrupted': 'Экспорт прерван перезапуском. Запустите экспорт заново.',
  'qc.clock': ({ mix, expected, gap }) => `Микс ${mix} с, анализ ${expected} с. Разрыв: ${gap === 'True' ? 'да' : gap === 'False' ? 'нет' : 'неизвестно'}.`,
  'library.delete': ({ name }) => `Удалить проект «${name}»`,
  'library.cleanup': 'Очистить кэш',
  'library.confirmCleanup': 'Безвозвратно удалить все проекты и очистить кэш? Удалятся даже проекты, которых нет в результатах поиска.',
  'library.cleanupDetails': 'BANCUT удалит расшифровки, отчёты, внутренние файлы экспорта и все копии видео, включая незавершённые. Оригиналы видео, файлы экспорта вне проектов и установленные модели останутся на диске.',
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
  'player.loading': 'Загружаем видео…',
  'upload.drop': 'Перетащите видео сюда',
  'upload.release': 'Отпустите для импорта',
  'upload.single': 'Выберите один видеофайл.',
  'upload.choose': 'Импортировать видео',
  'upload.about': 'BANCUT открывает оригинал без копирования. Оставьте файл на месте, пока работаете с проектом.',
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
  'warn.noSpeech': "В видео не обнаружена речь.",
  'job.transcribing': "Распознавание речи",
  'transcript.cached': 'Транскрипт из кеша',
  'common.chooseFile': "Выбрать файл",
  'common.noFile': "Файл не выбран",
  'pipeline.5': "сведение, сборка и проверка",
  'pipeline.4': 'плавное приглушение',
  'pipeline.3': "анализ лексики и контекста",
  'pipeline.2': "распознавание и синхронизация",
  'pipeline.1': "поиск речи и сегментация",
  'pipeline.0': "загрузка",
  'health.asr': "Локальное распознавание речи с помощью faster-whisper.",
  // ---------------------------------------------------------------- shell / nav
  'app.documentTitle': 'BANCUT — очистка речи',
  'app.brandSub': 'Очистка речи · RU / EN',
  'nav.mainAria': 'Основные разделы',
  'nav.projects': 'Проекты',
  'heading.projects': 'Проекты',
  'heading.project': 'Проверка и рендер',
  'lang.groupLabel': 'Язык интерфейса',
  'lang.enTitle': 'Английский язык интерфейса',
  'lang.ruTitle': 'Русский язык интерфейса',
  'lang.enAria': 'Переключить язык интерфейса на английский',
  'lang.ruAria': 'Переключить язык интерфейса на русский',
  'footer.pipelineNote': 'Автоматическая расшифровка · Локальный экспорт видео',

  // ---------------------------------------------------------------- common
  'common.apply': 'Применить',
  'common.attention': 'Внимание',
  'common.confirm': 'Подтвердить',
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

  // ---------------------------------------------------------------- upload + projects
  'upload.heading': 'Новый проект',
  'upload.subtitle': "Выберите видео. Расшифровка речи и анализ начнутся автоматически.",
  'upload.title': 'Название',
  'upload.languageHint': 'Язык речи',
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
  'health.off': 'нет',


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
  'pre.item.captions': 'Источник субтитров',
  'pre.metadata.flagged': ({ words }) =>
    `В метаданных найдены отмеченные слова: ${words}. Очистите метаданные перед публикацией в широкие ленты.`,
  'pre.metadata.emptyTitle': 'Название пустое.',
  'pre.metadata.ok': 'Отмеченных слов в метаданных не найдено.',
  'pre.timing.ok': 'У каждого изменённого фрагмента своё временное окно.',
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
  'metric.render_time_s': 'Время рендера (с)',
  'metric.qc_time_s': 'Время проверки (с)',
  'metric.max_jump_time_s': 'Момент пикового скачка (с)',
  'metric.normalization': 'Нормализация громкости',
  'metric.measured': 'По замеру громкости',
  'metric.dynamic': 'Динамическая',
  'metric.off': 'Отключена',
  'metric.video_codec': 'Видеокодек',
  'qcview.head': ({ overall }) => `QC: ${overall}`,
  'render.failedDefault': 'Рендер не удался.',
  'render.heading': 'Экспорт',
  'render.container': 'Формат',
  'render.containerAuto': 'Авто',
  'render.encoder': 'Видео',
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
  'render.details': 'Субтитры и отчёт о качестве',
  'render.detailsAudio': 'Субтитры, звук и отчёт о качестве',

  // ---------------------------------------------------------------- runtime: QC checks (server-generated)
  'qc.item.video_copied': 'Видеопоток скопирован',
  'qc.item.loudness': 'Интегральная громкость',
  'qc.item.true_peak': 'Истинный пик',
  'qc.item.duration': 'Совпадение длительности',
  'qc.item.audio_stream': 'Аудиопоток сохранён',
  'qc.item.clicks': 'Проверка щелчков на границах правок',
  'qc.item.captions': 'Субтитры',
  'qc.item.clean_captions': 'Чистые субтитры',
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
  'qc.clicks': ({ jump, threshold, time }) =>
    `Максимальный скачок сэмпла у границ правок: ${jump}${time ? " на " + time : ""} (порог ${threshold}).`,
  'qc.captions.none': 'Нет транскрипта или фрагментов для субтитров; файлы SRT/VTT пусты.',
  'qc.captions.cleanWarn': ({ count, words }) =>
    `В чистых субтитрах осталось отмеченных слов: ${count} (${words}). Проверьте таймкоды расшифровки.`,
  'qc.captions.cleanOk': ({ count }) =>
    `Записано реплик: ${count}; отмеченных слов не осталось.`,
  'qc.captions.ok': ({ count, slots }) =>
    `Записано реплик: ${count}, применено изменённых фрагментов: ${slots}.`,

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
  'job.mixGraph': 'Сборка графа микса FFmpeg',
  'job.mixing': 'Сведение аудио и муксирование скопированного видео',
  'job.metering': 'Измерение громкости микса',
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
    'При удалении проекта удаляются его внутренние файлы. Оригинал видео и файлы экспорта вне проекта останутся на диске.',
  'settings.deleteProject': 'Удалить проект',
  'settings.confirmDelete': ({ name }) => `Безвозвратно удалить проект «${name}»?`,
  'settings.deleteDetails': 'BANCUT удалит файлы проекта и те данные кэша, которые нужны только этому проекту. Оригинал видео и файлы экспорта вне проекта останутся на диске.',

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
  paused: 'status.paused',
  cancelled: 'status.cancelled',
  queued: 'status.queued',
  running: 'status.running',
  done: 'status.done',
  pass: 'status.pass',
  warn: 'status.warn',
  fail: 'status.fail',
  skipped: 'status.skipped',
};

function pickLabel(t: TFunction, keys: Record<string, TranslationKey>, value: string): string {
  const key = Object.hasOwn(keys, value) ? keys[value] : undefined;
  return key ? t(key) : value;
}

export function statusLabel(t: TFunction, status: string): string {
  return pickLabel(t, STATUS_KEYS, status);
}

// The API also serves scripts and stored reports. Translate known display messages
// at the UI boundary and preserve unrecognized diagnostics verbatim.
const messageKeys = new Map<string, TranslationKey>();
for (const key of Object.keys(en) as TranslationKey[]) {
  const entry = en[key];
  if (typeof entry === 'string' && /^(pre|qc|job|warn|health|pipeline)\./.test(key)) {
    messageKeys.set(entry, key);
  }
}

const messagePatterns: [RegExp, TranslationKey][] = [
  [/^Mix (?<mix>[\d.]+)s, analysis (?<expected>[\d.]+)s, output discontinuity: (?<gap>\w+)\.$/, 'qc.clock'],
  [/^Done — QC (?<overall>\w+)$/, 'job.doneQc'],
  [/^Flagged terms in metadata: (?<words>.+)\. Clean metadata before publishing to broad feeds\.$/, 'pre.metadata.flagged'],
  [/^Video stream matches source \((?<codec>\S+) (?<width>\d+)x(?<height>\d+) @ (?<fps>.+)\) and was muxed with -c:v copy\.$/, 'qc.video.ok'],
  [/^(?<lufs>[-.\d]+) LUFS \(target (?<target>[-.\d]+) LUFS\)\.$/, 'qc.loudness.normal'],
  [/^(?<lufs>[-.\d]+) LUFS \(original audio preserved; social-ready target is -16 to -14 LUFS\)\.$/, 'qc.loudness.adult'],
  [/^(?<peak>[-.\d]+) dBTP \(limit (?<limit>[-.\d]+) dBTP\)\.$/, 'qc.peak.ok'],
  [/^Output (?<output>[\d.]+)s vs source (?<source>[\d.]+)s \(drift (?<drift>[\d.]+)s\)\.$/, 'qc.duration.ok'],
  [/^Largest sample jump near edit boundaries: (?<jump>[\d.]+)(?: at (?<time>[\d:.]+))? \(threshold (?<threshold>[\d.]+)\)\.$/, 'qc.clicks'],
  [/^(?<count>\d+) flagged word\(s\) remain in clean captions: (?<words>.+)\. Check transcript timing\.$/, 'qc.captions.cleanWarn'],
  [/^(?<count>\d+) cue\(s\) written with (?<slots>\d+) edited span\(s\) applied\.$/, 'qc.captions.ok'],
  [/^(?<count>\d+) cue\(s\) written; no flagged words remain\.$/, 'qc.captions.cleanOk'],
];

export function localizeMessage(t: TFunction, text?: string | null): string {
  if (!text) return '';
  if (text.startsWith('Transcribing audio · ')) return t('job.transcribing');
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
