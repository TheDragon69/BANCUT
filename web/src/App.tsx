import { modeLabel, statusLabel, localizeMessage, useI18n } from './i18n';
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { api, errorLines } from './api';
import type {
  Container,
  Health,
  Job,
  Project,
  ProjectSummary,
  Quality,
  Variant,
  Voice,
} from './types';
import CaptionsPanel from './components/CaptionsPanel';
import PlayerPanel, { type SeekRequest } from './components/PlayerPanel';
import ProjectSettings from './components/ProjectSettings';
import RenderSide from './components/RenderSide';
import SlotsPanel from './components/SlotsPanel';
import TranscriptPanel from './components/TranscriptPanel';
import VoicesPanel from './components/VoicesPanel';
import { fmtBytes, fmtDateTime, fmtDuration, fmtNumber } from './util';

type View = 'projects' | 'project' | 'voices';
type ToastKind = 'error' | 'success' | 'info';
type ProjectTab = 'review' | 'transcript' | 'captions' | 'settings';

interface Toast {
  id: number;
  kind: ToastKind;
  lines: string[];
}

type Notify = (kind: ToastKind, lines: string[]) => void;

function StatusPill({ status }: { status: string }) {
  const { t } = useI18n();
  return <span className={`pill status-${status}`}>{statusLabel(t, status)}</span>;
}

// ------------------------------------------------------------------ projects list

function UploadCard({ onCreated, notify }: { onCreated: (project: Project, job: Job) => void; notify: Notify }) {
  const { t } = useI18n();
  const [file, setFile] = useState<File | null>(null);
  const [title, setTitle] = useState('');
  const [mode, setMode] = useState<'annotate' | 'dub' | 'clean'>('dub');
  const [languageHint, setLanguageHint] = useState<'auto' | 'ru' | 'en'>('auto');
  const [submitting, setSubmitting] = useState(false);
  const [localError, setLocalError] = useState<string | null>(null);

  const submit = async (video: File) => {
    if (submitting) return;
    setFile(video);
    setLocalError(null);
    setSubmitting(true);
    const form = new FormData();
    form.append('file', video);
    if (title.trim()) form.append('title', title.trim());
    form.append('mode', mode);
    form.append('language_hint', languageHint);
    try {
      const res = await api.createProject(form);
      onCreated(res.project, res.job);
    } catch (err) {
      const lines = errorLines(err);
      setLocalError(lines.join(' · '));
      notify('error', lines);
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <section className="card upload-card">
      <div className="card-head">
        <h2>{t('upload.heading')}</h2>
        <span className="muted small-text">{t('upload.subtitle')}</span>
      </div>
      <div className="upload-grid">
        <label className="file-drop">
          <span className="field-label">{t('upload.videoFile')}</span>
          <span className="file-picker">
            <span className="btn small">{t('common.chooseFile')}</span>
            <input
              type="file"
              accept="video/*,.mkv,.mov,.webm,.avi,.ts,.m4v,.wmv,.mpg,.mpeg,.flv"
              disabled={submitting}
              onChange={(e) => {
                const video = e.target.files?.[0];
                e.target.value = '';
                if (video) void submit(video);
              }}
            />
          </span>
          <span className="file-hint">
            {file ? `${file.name} · ${fmtBytes(file.size)}` : t('upload.videoHint')}
          </span>
        </label>
      </div>
      <details className="upload-options">
        <summary>{t('upload.options')}</summary>
        <div className="form-grid three">
          <label className="field">
            <span className="field-label">{t('upload.title')}</span>
            <input
              type="text"
              value={title}
              maxLength={160}
              placeholder={t('upload.titlePlaceholder')}
              onChange={(e) => setTitle(e.target.value)}
            />
          </label>
          <label className="field">
            <span className="field-label">{t('upload.workflowMode')}</span>
            <select value={mode} onChange={(e) => setMode(e.target.value as typeof mode)}>
              <option value="annotate">{t('upload.modeAnnotate')}</option>
              <option value="dub">{t('upload.modeDub')}</option>
              <option value="clean">{t('upload.modeClean')}</option>
            </select>
          </label>
          <label className="field">
            <span className="field-label">{t('upload.languageHint')}</span>
            <select value={languageHint} onChange={(e) => setLanguageHint(e.target.value as typeof languageHint)}>
              <option value="auto">{t('upload.langAuto')}</option>
              <option value="ru">{t('lang.russian')}</option>
              <option value="en">{t('lang.english')}</option>
            </select>
          </label>
        </div>
      </details>
      {submitting && <p role="status">{t('common.uploading')}</p>}
      {localError && file && (
        <div className="inline-error">
          {localError} <button type="button" className="btn small" onClick={() => void submit(file)}>{t('common.retry')}</button>
        </div>
      )}
    </section>
  );
}

function ProjectsView({
  summaries,
  loading,
  onRefresh,
  onOpen,
  onCreated,
  notify,
}: {
  summaries: ProjectSummary[];
  loading: boolean;
  onRefresh: () => void;
  onOpen: (id: string) => void;
  onCreated: (project: Project, job: Job) => void;
  notify: Notify;
}) {
  const { t } = useI18n();
  return (
    <div className="projects-view">
      <UploadCard onCreated={onCreated} notify={notify} />
      <section className="card">
        <div className="card-head">
          <h2>
            {t('heading.projects')} <span className="count">{summaries.length}</span>
          </h2>
          <button type="button" className="btn small ghost" onClick={onRefresh} disabled={loading}>
            {loading ? t('common.refreshing') : t('common.refresh')}
          </button>
        </div>
        {summaries.length === 0 && !loading && (
          <div className="empty-state">
            <h3>{t('projects.emptyTitle')}</h3>
            <p>{t('projects.emptyText')}</p>
          </div>
        )}
        <div className="project-list">
          {summaries.map((p) => (
            <button key={p.id} type="button" className="project-row" onClick={() => onOpen(p.id)}>
              <div className="project-row-main">
                <div className="project-row-title">
                  <strong>{p.title}</strong>
                  <StatusPill status={p.status} />
                  <span className="pill subtle">{modeLabel(t, p.mode)}</span>
                </div>
                <div className="project-row-meta">
                  <span>{fmtDuration(p.duration)}</span>
                  <span>{t('projects.metaDetections', { count: p.detections })}</span>
                  <span>{t('projects.metaSpans', { count: p.slots })}</span>
                  <span>{t('projects.metaRenders', { count: p.renders })}</span>
                  <span>{t('projects.updated', { date: fmtDateTime(p.updated_at) })}</span>
                </div>
              </div>
              <span className="btn small ghost">{t('projects.open')}</span>
            </button>
          ))}
        </div>
      </section>
    </div>
  );
}

// ------------------------------------------------------------------ project view

function ProjectView({
  projectId,
  initialJob,
  onBack,
  onProjectDeleted,
  notify,
}: {
  projectId: string;
  initialJob: Job | null;
  onBack: () => void;
  onProjectDeleted: () => void;
  notify: Notify;
}) {
  const { t } = useI18n();
  const [project, setProject] = useState<Project | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [job, setJob] = useState<Job | null>(initialJob);
  const [voices, setVoices] = useState<Voice[]>([]);
  const [waveform, setWaveform] = useState<number[]>([]);
  const [waveformNonce, setWaveformNonce] = useState(0);
  const [tab, setTab] = useState<ProjectTab>('review');
  const [selectedSlotId, setSelectedSlotId] = useState<string | null>(null);
  const [seekRequest, setSeekRequest] = useState<SeekRequest | null>(null);
  const currentTimeRef = useRef(0);
  const requestSeq = useRef(0);

  const loadProject = useCallback(async () => {
    try {
      const p = await api.getProject(projectId);
      requestSeq.current += 1;
      setProject(p);
      setLoadError(null);
    } catch (err) {
      setLoadError(errorLines(err).join(' '));
    }
  }, [projectId]);

  useEffect(() => {
    void loadProject();
    api
      .listVoices()
      .then(setVoices)
      .catch(() => setVoices([]));
  }, [loadProject]);

  // Waveform for the timeline: fetch once the project has finished analyzing (or is already reviewable).
  const projectStatus = project?.status;
  useEffect(() => {
    if (!project || !project.media?.has_audio) return;
    if (projectStatus === 'analyzing' || projectStatus === 'uploaded') return;
    let cancelled = false;
    api
      .getWaveform(project.id)
      .then((w) => {
        if (!cancelled) setWaveform(w);
      })
      .catch(() => undefined);
    return () => {
      cancelled = true;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [project?.id, projectStatus, waveformNonce]);

  const jobActive = Boolean(job && (job.status === 'queued' || job.status === 'running'));
  const projectActive = project?.status === 'analyzing' || project?.status === 'rendering';
  const shouldPoll = jobActive || projectActive;
  const jobId = job?.id ?? null;
  const jobStatus = job?.status ?? null;

  useEffect(() => {
    if (!shouldPoll) return;
    let cancelled = false;
    let timer: number | null = null;

    const tick = async () => {
      const seqAtStart = requestSeq.current;
      try {
        const jobIsTerminal = jobStatus === 'done' || jobStatus === 'failed';
        const [p, j] = await Promise.all([
          api.getProject(projectId),
          jobId && !jobIsTerminal ? api.getJob(jobId) : Promise.resolve(null),
        ]);
        if (cancelled) return;
        if (seqAtStart === requestSeq.current) {
          setProject(p);
          setLoadError(null);
        }
        if (j) {
          if (j.status === 'done' || j.status === 'failed') {
            setJob(null);
            requestSeq.current += 1;
            if (j.status === 'failed') {
              notify('error', [localizeMessage(t, j.error) || localizeMessage(t, j.message) || t('project.jobFailed')]);
            } else {
              notify('success', [localizeMessage(t, j.message) || (j.type === 'render' ? t('project.renderComplete') : t('project.analysisComplete'))]);
            }
          } else {
            setJob(j);
          }
        }
        if (!cancelled && (j === null ? p.status === 'analyzing' || p.status === 'rendering' : true)) {
          timer = window.setTimeout(() => {
            void tick();
          }, 900);
        }
      } catch (err) {
        if (!cancelled) {
          setLoadError(errorLines(err).join(' '));
          timer = window.setTimeout(() => {
            void tick();
          }, 2500);
        }
      }
    };

    timer = window.setTimeout(() => {
      void tick();
    }, 350);
    return () => {
      cancelled = true;
      if (timer !== null) window.clearTimeout(timer);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [shouldPoll, projectId, jobId, jobStatus, notify, t]);

  // Keep the selection valid when the span list changes (e.g. re-analysis).
  useEffect(() => {
    if (project && selectedSlotId && !project.slots.some((s) => s.id === selectedSlotId)) {
      setSelectedSlotId(null);
    }
  }, [project, selectedSlotId]);

  const mutate = useCallback(
    async (fn: () => Promise<Project>): Promise<boolean> => {
      const mySeq = ++requestSeq.current;
      try {
        const p = await fn();
        if (mySeq === requestSeq.current) setProject(p);
        return true;
      } catch (err) {
        notify('error', errorLines(err));
        return false;
      }
    },
    [notify],
  );

  const busy = jobActive || projectActive;

  const patchSlot = useCallback(
    (slotId: string, patch: Record<string, unknown>) => mutate(() => api.patchSlot(projectId, slotId, patch)),
    [mutate, projectId],
  );

  const addSlot = useCallback(
    (body: Record<string, unknown>) => mutate(() => api.addSlot(projectId, body)),
    [mutate, projectId],
  );

  const deleteSlot = useCallback(
    async (slotId: string) => {
      const ok = await mutate(() => api.deleteSlot(projectId, slotId));
      if (ok) setSelectedSlotId((cur) => (cur === slotId ? null : cur));
      return ok;
    },
    [mutate, projectId],
  );

  const patchProject = useCallback(
    (patch: Record<string, unknown>) => mutate(() => api.patchProject(projectId, patch)),
    [mutate, projectId],
  );

  const startRender = useCallback(
    async (req: { variant: Variant; quality: Quality; container: Container | 'auto' }): Promise<boolean> => {
      try {
        const res = await api.startRender(projectId, req);
        requestSeq.current += 1;
        setJob(res.job);
        setProject((cur) =>
          cur
            ? {
                ...cur,
                status: 'rendering',
                renders: [res.render, ...cur.renders.filter((r) => r.id !== res.render.id)],
              }
            : cur,
        );
        return true;
      } catch (err) {
        notify('error', errorLines(err));
        return false;
      }
    },
    [notify, projectId, t],
  );

  const reanalyze = useCallback(async () => {
    try {
      const res = await api.analyzeProject(projectId);
      setJob(res.job);
      setProject((cur) => (cur ? { ...cur, status: 'analyzing' } : cur));
      setWaveformNonce((n) => n + 1);
      notify('info', [t('project.reanalysisStartedToast')]);
    } catch (err) {
      notify('error', errorLines(err));
    }
  }, [notify, projectId, t]);

  const uploadTranscript = useCallback(
    async (file: File): Promise<boolean> => {
      try {
        const res = await api.uploadTranscript(projectId, file);
        setJob(res.job);
        setProject((cur) => (cur ? { ...cur, status: 'analyzing', transcript_filename: file.name } : cur));
        setWaveformNonce((n) => n + 1);
        notify('info', [t('project.transcriptUploadedToast', { name: file.name, cues: res.cues, words: res.words })]);
        return true;
      } catch (err) {
        notify('error', errorLines(err));
        return false;
      }
    },
    [notify, projectId, t],
  );

  const removeProject = useCallback(async () => {
    try {
      await api.deleteProject(projectId);
      notify('success', [t('project.deletedToast')]);
      onProjectDeleted();
    } catch (err) {
      notify('error', errorLines(err));
    }
  }, [notify, onProjectDeleted, projectId, t]);

  const handleTime = useCallback((t: number) => {
    currentTimeRef.current = t;
  }, []);
  const getCurrentTime = useCallback(() => currentTimeRef.current, []);
  const requestSeek = useCallback((t: number) => {
    setSeekRequest((prev) => ({ time: t, nonce: (prev?.nonce ?? 0) + 1 }));
  }, []);
  const handleSelectSlot = useCallback((slotId: string | null) => {
    setSelectedSlotId(slotId);
  }, []);

  if (!project) {
    return (
      <div className="project-view">
        {loadError ? (
          <div className="card">
            <div className="inline-error">{loadError}</div>
            <div className="form-actions">
              <button type="button" className="btn primary" onClick={() => void loadProject()}>
                {t('common.retry')}
              </button>
              <button type="button" className="btn ghost" onClick={onBack}>
                {t('project.back')}
              </button>
            </div>
          </div>
        ) : (
          <div className="card">
            <div className="empty-state small">{t('project.loading')}</div>
          </div>
        )}
      </div>
    );
  }

  const tabs: Array<[ProjectTab, string]> = [
    ['review', t('project.tabReview', { count: project.slots.length })],
    ['transcript', t('project.tabTranscript')],
    ['captions', t('project.tabCaptions')],
    ['settings', t('project.tabSettings')],
  ];

  const tabsBar = (
    <div className="project-tabs" role="tablist" aria-label={t('project.tabsAria')}>
      {tabs.map(([key, label]) => (
        <button
          key={key}
          type="button"
          role="tab"
          aria-selected={tab === key}
          className={`project-tab ${tab === key ? 'active' : ''}`}
          onClick={() => setTab(key)}
        >
          {label}
        </button>
      ))}
    </div>
  );

  const jobBanner = job && (job.status === 'queued' || job.status === 'running') && (
    <div className="job-banner" role="status">
      <div className="job-banner-head">
        <span className="spinner" aria-hidden="true" />
        <strong>{job.type === 'render' ? t('project.jobRendering') : t('project.jobAnalyzing')}</strong>
        <span className="muted">{localizeMessage(t, job.message) || (job.status === 'queued' ? t('project.queued') : t('project.working'))}</span>
        <span className="spacer" />
        <span className="mono">{Math.round(job.progress * 100)}%</span>
      </div>
      <div className="progress-line">
        <div className="progress-fill" style={{ width: `${Math.round(job.progress * 100)}%` }} />
      </div>
    </div>
  );

  return (
    <div className="project-view">
      <div className="project-header">
        <div className="project-header-main">
          <button type="button" className="btn ghost small" onClick={onBack}>
            {t('project.backShort')}
          </button>
          <h1 className="project-title">{project.title}</h1>
          <div className="project-meta">
            <StatusPill status={project.status} />
            <span className="pill subtle">{modeLabel(t, project.mode)}</span>
            <span className="pill subtle">{fmtDuration(project.media?.duration ?? 0)}</span>
            {project.media?.width && project.media?.height && (
              <span className="pill subtle">
                {project.media.width}×{project.media.height}
                {project.media.fps ? ` @ ${fmtNumber(project.media.fps, 2)} fps` : ''}
              </span>
            )}
            {project.media?.video_codec && <span className="pill subtle">{project.media.video_codec}</span>}
            <span className="pill subtle">{project.source_filename}</span>
            {project.slots.length > 0 && (
              <span className="pill subtle">
                {t('project.spansDetections', { spans: project.slots.length, detections: project.detections.length })}
              </span>
            )}
          </div>
        </div>
        <div className="project-header-actions">
          <button
            type="button"
            className="btn small ghost"
            disabled={busy}
            title={t('project.reanalyzeTitle')}
            onClick={() => void reanalyze()}
          >
            {project.status === 'analyzing' ? t('project.reanalyzing') : t('project.reanalyze')}
          </button>
          <button type="button" className="btn small ghost" onClick={() => void loadProject()} disabled={busy}>
            {t('common.refresh')}
          </button>
        </div>
      </div>

      {jobBanner}
      {loadError && project && <div className="notice error">{t('project.connectionIssue', { error: loadError })}</div>}

      {tabsBar}

      {tab === 'review' && (
        <div className="review-layout">
          <div className="review-main">
            <section className="card player-card">
              <div className="card-head compact">
                <h2>{t('project.playerTitle')}</h2>
                <span className="muted small-text">{t('project.playerSubtitle')}</span>
              </div>
              <PlayerPanel
                projectId={project.id}
                duration={project.media?.duration ?? 0}
                waveform={waveform}
                slots={project.slots}
                selectedSlotId={selectedSlotId}
                seekRequest={seekRequest}
                onSelectSlot={handleSelectSlot}
                onTime={handleTime}
              />
            </section>
            <SlotsPanel
              project={project}
              voices={voices}
              selectedSlotId={selectedSlotId}
              getCurrentTime={getCurrentTime}
              onSelectSlot={handleSelectSlot}
              onPatchSlot={patchSlot}
              onAddSlot={addSlot}
              onDeleteSlot={deleteSlot}
              onSeek={requestSeek}
            />
          </div>
          <aside className="review-side">
            <RenderSide
              project={project}
              activeJob={job}
              onRender={startRender}
            />
          </aside>
        </div>
      )}

      {tab === 'transcript' && (
        <section className="card">
          <div className="card-head">
            <h2>{t('project.tabTranscript')}</h2>
          </div>
          <TranscriptPanel project={project} refreshKey={waveformNonce} onUpload={uploadTranscript} />
        </section>
      )}

      {tab === 'captions' && (
        <section className="card">
          <div className="card-head">
            <h2>{t('project.captionsHeading')}</h2>
            <span className="muted small-text">
              {t('project.captionsSubtitle')}
            </span>
          </div>
          <CaptionsPanel
            projectId={project.id}
            refreshToken={`${project.plan_hash}:${project.updated_at}:${waveformNonce}`}
          />
        </section>
      )}

      {tab === 'settings' && (
        <ProjectSettings project={project} onSave={patchProject} onDelete={removeProject} />
      )}
    </div>
  );
}

// ------------------------------------------------------------------ shell

function HealthStrip({ health }: { health: Health | null }) {
  const { t } = useI18n();
  if (!health) {
    return (
      <div className="health-strip">
        <span className="pill status-failed">{t('health.apiUnreachable')}</span>
      </div>
    );
  }
  const sapi = health.providers.sapi;
  const edge = health.providers.edge;
  const cache = health.cache;
  return (
    <div className="health-strip" title={`BANCUT ${health.version} · Python ${health.python}`}>
      <span className="pill subtle" title={health.ffmpeg}>
        {health.ffmpeg.split(' ').slice(0, 3).join(' ') || 'FFmpeg'}
      </span>
      <span className={`pill ${sapi.available ? 'status-pass' : 'status-warn'}`} title={sapi.installed_voices?.join(', ') || t('health.noSapiVoices')}>
        SAPI {sapi.available ? `(${sapi.installed_voices?.length ?? 0})` : t('health.off')}
      </span>
      <span className={`pill ${edge.available ? 'status-pass' : 'status-warn'}`} title={localizeMessage(t, edge.note)}>
        Edge {edge.available ? t('health.edgeReady') : t('health.off')}
      </span>
      <span className={`pill ${health.asr.available ? 'status-pass' : 'status-warn'}`} title={localizeMessage(t, health.asr.note)}>
        ASR {health.asr.available ? health.asr.model : t('health.off')}
      </span>
      <span
        className="pill subtle"
        title={t('health.cacheTitle', { entries: cache.tts_entries, bytes: fmtBytes(cache.tts_bytes), hits: cache.tts_hits, misses: cache.tts_misses })}
      >
        {t('health.ttsCache', { entries: cache.tts_entries, hits: cache.tts_hits })}
      </span>
    </div>
  );
}

export default function App() {
  const { t, lang, setLang } = useI18n();
  const [view, setView] = useState<View>('projects');
  const [projectId, setProjectId] = useState<string | null>(null);
  const [initialJob, setInitialJob] = useState<Job | null>(null);
  const [health, setHealth] = useState<Health | null>(null);
  const [summaries, setSummaries] = useState<ProjectSummary[]>([]);
  const [summariesLoading, setSummariesLoading] = useState(false);
  const [toast, setToast] = useState<Toast | null>(null);
  const toastSeq = useRef(0);

  const notify = useCallback<Notify>((kind, lines) => {
    toastSeq.current += 1;
    setToast({ id: toastSeq.current, kind, lines: lines.filter(Boolean) });
  }, []);

  useEffect(() => {
    if (!toast || toast.kind === 'error') return;
    const id = toast.id;
    const timer = window.setTimeout(() => {
      setToast((cur) => (cur && cur.id === id ? null : cur));
    }, 5000);
    return () => window.clearTimeout(timer);
  }, [toast]);

  const refreshHealth = useCallback(() => {
    api
      .health()
      .then(setHealth)
      .catch(() => setHealth(null));
  }, []);

  const refreshSummaries = useCallback(() => {
    setSummariesLoading(true);
    api
      .listProjects()
      .then((list) => setSummaries(list))
      .catch((err: unknown) => notify('error', errorLines(err)))
      .finally(() => setSummariesLoading(false));
  }, [notify]);

  useEffect(() => {
    refreshHealth();
    refreshSummaries();
  }, [refreshHealth, refreshSummaries]);

  const openProject = useCallback((id: string, job: Job | null = null) => {
    setProjectId(id);
    setInitialJob(job);
    setView('project');
  }, []);

  const backToProjects = useCallback(() => {
    setView('projects');
    setProjectId(null);
    setInitialJob(null);
    refreshSummaries();
    refreshHealth();
  }, [refreshHealth, refreshSummaries]);

  const handleCreated = useCallback(
    (project: Project, job: Job) => {
      openProject(project.id, job);
      refreshSummaries();
    },
    [openProject, refreshSummaries],
  );

  const headerTitle = useMemo(() => {
    if (view === 'voices') return t('heading.voices');
    if (view === 'project') return t('heading.project');
    return t('heading.projects');
  }, [view, t]);

  return (
    <div className="app-shell">
      <header className="topbar">
        <div className="brand">
          <span className="brand-mark" aria-hidden="true">
            ✂
          </span>
          <div>
            <div className="brand-name">BANCUT</div>
            <div className="brand-sub">{t('app.brandSub')}</div>
          </div>
        </div>
        <nav className="nav-tabs" aria-label={t('nav.mainAria')}>
          <button
            type="button"
            className={`nav-tab ${view !== 'voices' ? 'active' : ''}`}
            onClick={() => {
              if (view === 'project') backToProjects();
              else setView('projects');
            }}
          >
            {t('nav.projects')}
          </button>
          <button
            type="button"
            className={`nav-tab ${view === 'voices' ? 'active' : ''}`}
            onClick={() => setView('voices')}
          >
            {t('nav.voices')}
          </button>
        </nav>
        <div className="nav-tabs" role="group" aria-label={t('lang.groupLabel')}>
          {(['en', 'ru'] as const).map((code) => (
            <button
              key={code}
              type="button"
              className={`nav-tab ${lang === code ? 'active' : ''}`}
              aria-pressed={lang === code}
              aria-label={t(`lang.${code}Aria`)}
              title={t(`lang.${code}Title`)}
              onClick={() => setLang(code)}
            >
              {code.toUpperCase()}
            </button>
          ))}
        </div>
        <HealthStrip health={health} />
      </header>

      {toast && (
        <div className={`toast toast-${toast.kind}`} role={toast.kind === 'error' ? 'alert' : 'status'}>
          <div className="toast-body">
            {toast.lines.map((line, index) => (
              <div key={`${index}-${line}`}>{line}</div>
            ))}
          </div>
          <button type="button" className="toast-close" aria-label={t('common.close')} onClick={() => setToast(null)}>
            ×
          </button>
        </div>
      )}

      <main className="main">
        <div className="page-heading">
          <h1>{headerTitle}</h1>
        </div>

        {view === 'projects' && (
          <ProjectsView
            summaries={summaries}
            loading={summariesLoading}
            onRefresh={refreshSummaries}
            onOpen={(id) => openProject(id)}
            onCreated={handleCreated}
            notify={notify}
          />
        )}

        {view === 'project' && projectId && (
          <ProjectView
            key={projectId}
            projectId={projectId}
            initialJob={initialJob}
            onBack={backToProjects}
            onProjectDeleted={backToProjects}
            notify={notify}
          />
        )}

        {view === 'voices' && (
          <div className="voices-view">
            <p className="page-intro">
              {t('voicesIntro.before')}<em>{t('voicesIntro.em')}</em>{t('voicesIntro.after')}
            </p>
            <VoicesPanel onChanged={refreshHealth} />
          </div>
        )}
      </main>

      <footer className="footer">
        <span>
          BANCUT {health?.version ?? ''} · {health?.pipeline.map((stage) => localizeMessage(t, stage)).join(' → ') ?? ''}
        </span>
        <span className="muted">
          {t('footer.pipelineNote')}
        </span>
      </footer>
    </div>
  );
}
