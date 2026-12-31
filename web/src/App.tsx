import { statusLabel, localizeMessage, useI18n } from './i18n';
import { useCallback, useEffect, useRef, useState } from 'react';
import { api, errorLines } from './api';
import type {
  Container,
  Health,
  Job,
  Project,
  ProjectSummary,
} from './types';
import Icon from './components/Icon';
import Library from './components/Library';
import CaptionsPanel from './components/CaptionsPanel';
import PlayerPanel from './components/PlayerPanel';
import ProjectSettings from './components/ProjectSettings';
import RenderSide from './components/RenderSide';
import TranscriptPanel from './components/TranscriptPanel';
import { fmtDuration, fmtNumber } from './util';

type View = 'projects' | 'project';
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

// Project editor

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
  const [waveform, setWaveform] = useState<number[]>([]);
  const [waveformNonce, setWaveformNonce] = useState(0);
  const [seekRequest, setSeekRequest] = useState<{time: number} | null>(null);
  const [proxy, setProxy] = useState(false);
  const jump = (time: number) => { setSeekRequest({time}); setTab('review'); };
  const [stopping, setStopping] = useState(false);
  const [tab, setTab] = useState<ProjectTab>('review');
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
  }, [loadProject]);

  // Waveform for the timeline: fetch once the project has finished analyzing (or is already reviewable).
  const projectStatus = project?.status;
  useEffect(() => {
    if (!project?.source_url || !project.media?.has_audio) return;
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
  const projectActive = project?.preview_busy || project?.status === 'analyzing' || project?.status === 'rendering';
  const busy = jobActive || projectActive;
  const jobId = job?.id ?? null;
  const jobStatus = job?.status ?? null;

  useEffect(() => {
    if (!busy) { setStopping(false); return; }
    let cancelled = false;
    let timer: number | null = null;

    const tick = async () => {
      const seqAtStart = requestSeq.current;
      try {
        const jobIsTerminal = jobStatus !== 'queued' && jobStatus !== 'running';
        // A project can contain thousands of slots and full QC reports.
        // Poll the small job record until it is time to refresh the plan.
        const j = jobId && !jobIsTerminal ? await api.getJob(jobId)
          : (await api.listJobs(projectId)).find(item => item.status === 'queued' || item.status === 'running');
        if (cancelled) return;
        if (j && (j.status === 'queued' || j.status === 'running')) {
          setJob(j);
          setLoadError(null);
          timer = window.setTimeout(tick, 900);
          return;
        }
        const p = await api.getProject(projectId);
        if (cancelled) return;
        if (seqAtStart === requestSeq.current) {
          setProject(p);
          setLoadError(null);
        }
        if (j) {
          setJob(null);
          requestSeq.current += 1;
          if (j.status === 'paused' || j.status === 'cancelled') {
            notify('info', [statusLabel(t, j.status)]);
          } else if (j.status === 'failed') {
            notify('error', [localizeMessage(t, j.error) || localizeMessage(t, j.message) || t('project.jobFailed')]);
          } else {
            notify('success', [j.type === 'render'
              ? t('render.saved')
              : localizeMessage(t, j.message) || t('project.analysisComplete')]);
          }
        }
        if (p.status === 'analyzing' || p.status === 'rendering') {
          timer = window.setTimeout(tick, 900);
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
  }, [busy, projectId, jobId, jobStatus, notify, t]);

  const patchProject = useCallback(
    async (patch: Record<string, unknown>): Promise<boolean> => {
      const mySeq = ++requestSeq.current;
      try {
        const p = await api.patchProject(projectId, patch);
        if (mySeq === requestSeq.current) setProject(p);
        return true;
      } catch (err) {
        notify('error', errorLines(err));
        return false;
      }
    },
    [notify, projectId],
  );

  const startRender = useCallback(
    async (container: Container | 'auto'): Promise<boolean> => {
      try {
        const res = await api.startRender(projectId, container);
        if (!res) return false; // Cancelled the native Save As dialog.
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
        notify('error', errorLines(err).map((line) => localizeMessage(t, line)));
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
    ['review', t('project.tabReview')],
    ['transcript', t('project.tabTranscript')],
    ['captions', t('project.tabCaptions')],
    ['settings', t('project.tabSettings')],
  ];

  const tabsBar = (
    <div className="project-tabs" role="group" aria-label={t('project.tabsAria')}>
      {tabs.map(([key, label]) => (
        <button
          key={key}
          type="button"
          aria-pressed={tab === key}
          className={`project-tab ${tab === key ? 'active' : ''}`}
          onClick={() => setTab(key)}
        >
          <Icon name={key === 'review' ? 'waveform' : key} size={16} />{label}
        </button>
      ))}
    </div>
  );

  const stop = async (command: 'pause' | 'cancel') => {
    if (!job) return;
    if (command === 'cancel' && !window.confirm(t(job.type === 'analyze' ? 'project.confirmCancel' : 'project.cancelJob'))) return;
    setStopping(true);
    try {
      await api.stopAnalysis(job.id, command);
    } catch (error) {
      setStopping(false);
      notify('error', errorLines(error));
    }
  };

  const percent = Math.round((job?.progress ?? 0) * 100) + '%';
  const jobBanner = job && (job.status === 'queued' || job.status === 'running') && (
    <div className="job-banner" role="status">
      <div className="job-banner-head">
        <Icon name="waveform" />
        <strong>{job.type === 'preview' ? t('job.preview') : job.type === 'render' ? t('project.jobRendering') : t('project.jobAnalyzing')}</strong>
        <span className="muted">{localizeMessage(t, job.message) || (job.status === 'queued' ? t('project.queued') : t('project.working'))}</span>
        <div className="job-controls">
          {!!job.queue_position && <span>{t('project.position')} #{job.queue_position}</span>}
          {job.eta_seconds != null && <span className="job-eta" title={t('project.eta')}>
            <span>{t('project.eta')} </span>{fmtDuration(job.eta_seconds)}
          </span>}
          {stopping ? <span>{t('project.stopping')}</span> : <>
            {job.type === 'analyze' && <button type="button" className="btn small" onClick={() => void stop('pause')}>{t('player.pause')}</button>}
            <button type="button" className="btn small ghost" onClick={() => void stop('cancel')}>{t('common.cancel')}</button>
          </>}
          <span className="mono">{percent}</span>
        </div>
      </div>
      <div className="progress-line">
        <div className="progress-fill" style={{ width: percent }} />
      </div>
    </div>
  );

  return (
    <div className="project-view">
      <div className="project-header">
        <div className="project-header-main">
          <button type="button" className="btn ghost small" onClick={onBack}
            aria-label={t('project.backShort')} title={t('project.backShort')}>
            <Icon name="back" />
          </button>
          <h1 className="project-title" title={project.title}>{project.title}</h1>
          <div className="project-meta">
            <StatusPill status={project.status} />
            <span className="pill subtle">{fmtDuration(project.media?.duration ?? 0)}</span>
            {project.media?.width && project.media?.height && (
              <span className="pill subtle">
                {project.media.width}×{project.media.height}
                {project.media.fps ? ` @ ${fmtNumber(project.media.fps, 2)} fps` : ''}
              </span>
            )}
            {project.media?.video_codec && <span className="pill subtle">{project.media.video_codec}</span>}
            <span className="pill subtle filename" title={project.source_filename}>{project.source_filename}</span>
          </div>
        </div>
        <div className="project-header-actions">
          {project.linked && !project.source_url && (
            <button className="btn small" disabled={busy} onClick={() => void api.relink(projectId)
              .then(p => { if (p) setProject(p); }).catch(e => notify('error', errorLines(e)))}>{t('upload.relink')}</button>
          )}
          <button
            type="button"
            className="btn small ghost"
            disabled={!project.source_url || busy}
            title={t('project.reanalyzeTitle')}
            onClick={() => void reanalyze()}
          >
            {project.status === 'analyzing' ? t('project.reanalyzing') : (project.resumable || project.status === 'paused') ? t('project.resume') : t('project.reanalyze')}
          </button>
          <button type="button" className="btn small ghost" onClick={() => void loadProject()} disabled={busy}>
            <Icon name="refresh" size={16} />{t('common.refresh')}
          </button>
        </div>
      </div>

      {jobBanner}
      {loadError && project && <div className="notice error">{t('project.connectionIssue', { error: loadError })}</div>}

      {tabsBar}

      <div hidden={tab !== 'review'}>
        <div className="review-layout">
          <div className="review-main">
            <section className="card player-card">
              <div className="card-head compact">
                <h2>{t('project.playerTitle')}</h2>
                {project.source_url && (project.preview_ready ?
                  <button className="btn small" onClick={() => setProxy(!proxy)}>{t(proxy ? 'player.original' : 'player.proxy')}</button> :
                  <button className="btn small" disabled={busy} onClick={() => void api.preview(projectId)
                    .then(({job}) => setJob(job)).catch(e => notify('error', errorLines(e)))}>{t('player.make')}</button>)}
              </div>
              {project.source_url ? <PlayerPanel
                active={tab === 'review'} proxy={proxy && project.preview_ready} seekRequest={seekRequest}
                projectId={project.id}
                duration={project.media?.duration ?? 0}
                waveform={waveform}
                detections={project.detections}
              /> : <p className="hint">{t(project.linked ? 'upload.missing' : 'library.reimport')}</p>}
            </section>
          </div>
          <aside className="review-side">
            <RenderSide
              project={project}
              activeJob={job}
              onRender={startRender} onRefresh={loadProject} onError={e => notify('error', errorLines(e))}
            />
          </aside>
        </div>
      </div>

      {tab === 'transcript' && (
        <section className="card">
          <div className="card-head">
            <h2>{t('project.tabTranscript')}</h2>
          </div>
          <TranscriptPanel onSeek={jump} project={project} refreshKey={waveformNonce} onUpload={uploadTranscript} />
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
          <CaptionsPanel onSeek={jump}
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
  const cache = health.cache;
  return (
    <div className="health-strip" title={`BANCUT ${health.version} · Python ${health.python}`}>
      <span className="pill subtle" title={health.ffmpeg}>
        {health.ffmpeg.split(' ').slice(0, 3).join(' ') || 'FFmpeg'}
      </span>
      <span className={`pill ${health.asr.available ? 'status-pass' : 'status-warn'}`} title={localizeMessage(t, health.asr.note)}>
        ASR {health.asr.available ? health.asr.model : t('health.off')}
      </span>
      <span className="pill subtle">{t('health.cached', { count: cache.asr_entries })}</span>
    </div>
  );
}

export default function App() {
  const { t, lang, setLang } = useI18n();
  const [view, setView] = useState<View>('projects');
  const [projectId, setProjectId] = useState<string | null>(null);
  const [initialJob, setInitialJob] = useState<Job | null>(null);
  const [health, setHealth] = useState<Health | null>();
  const [summaries, setSummaries] = useState<ProjectSummary[]>([]);
  const [summariesLoading, setSummariesLoading] = useState(true);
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

  const workspace = useRef<HTMLElement>(null);
  const lastView = useRef(view);
  useEffect(() => {
    if (view === lastView.current) return;
    lastView.current = view;
    workspace.current?.focus({ preventScroll: true });
    window.scrollTo(0, 0);
  }, [view]);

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

  return (
    <div className="app-shell">
      <a className="skip" href="#workspace">{t('nav.skip')}</a>
      <header className="topbar">
        <div className="brand">
          <svg width="35" height="32" viewBox="0 0 35 32" fill="currentColor" aria-hidden="true">
            <path d="M1 12h4v8H1zM8 7h4v18H8zM18 2h4l-5 28h-4zM23 7h4v18h-4zM30 12h4v8h-4z" />
          </svg>BANCUT
        </div>
        <div className="spacer" />
        <details className="system" onBlur={e => {
          if (!e.currentTarget.contains(e.relatedTarget)) e.currentTarget.open = false;
        }} onKeyDown={e => {
          if (e.key === 'Escape') {
            e.currentTarget.open = false;
            e.currentTarget.querySelector('summary')?.focus();
          }
        }}>
          <summary aria-label={t('health.system')} className={health === null ? 'text-fail' : ''}>
            <Icon name="monitor" /><span>{t('health.system')}</span><Icon name="down" size={14} />
          </summary>
          <div className="system-panel">
            <strong>BANCUT {health?.version}</strong>
            {health === undefined ? t('health.checking') : <HealthStrip health={health} />}
            {health && <p className="hint">{health.pipeline.map(stage => localizeMessage(t, stage)).join(' → ')}</p>}
            <button className="btn small" onClick={refreshHealth}>{t('common.refresh')}</button>
          </div>
        </details>
        <div className="segmented" role="group" aria-label={t('lang.groupLabel')}>
          {(['en', 'ru'] as const).map(code => (
            <button key={code} className="seg" aria-pressed={lang === code}
              aria-label={t(`lang.${code}Aria`)} title={t(`lang.${code}Title`)}
              onClick={() => setLang(code)}>{code.toUpperCase()}</button>
          ))}
        </div>
      </header>

      {toast && (
        <div className={`toast toast-${toast.kind}`} role={toast.kind === 'error' ? 'alert' : 'status'}>
          <div className="toast-body">
            {toast.lines.map((line, index) => (
              <div key={`${index}-${line}`}>{line}</div>
            ))}
          </div>
          <button type="button" className="toast-close" aria-label={t('common.close')} onClick={() => setToast(null)}>
            <Icon name="close" />
          </button>
        </div>
      )}

      <main ref={workspace} className="main" id="workspace" tabIndex={-1}>
        {view === 'projects' && (
          <Library
            summaries={summaries}
            loading={summariesLoading}
            onRefresh={refreshSummaries}
            onStorageChanged={backToProjects}
            notify={notify}
            onOpen={(id) => openProject(id)}
            onCreated={handleCreated}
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

      </main>
    </div>
  );
}
