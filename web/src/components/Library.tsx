import { useCallback, useRef, useState } from 'react';
import { api, errorLines } from '../api';
import { localizeMessage, statusLabel, useI18n } from '../i18n';
import type { Job, Project, ProjectSummary } from '../types';
import { fmtBytes, fmtDateTime, fmtDuration } from '../util';
import Icon from './Icon';

interface Props {
  summaries: ProjectSummary[];
  loading: boolean;
  onRefresh: () => void;
  onStorageChanged: () => void;
  notify: (kind: 'success' | 'error', lines: string[]) => void;
  onOpen: (id: string) => void;
  onCreated: (project: Project, job: Job) => void;
}

// Engraved sound waves frame the import target. Only the editor displays sample data.
function Signal({ right = false }: { right?: boolean }) {
  return (
    <svg aria-hidden="true" className={right ? 'signal right' : 'signal'} viewBox="0 0 400 240" preserveAspectRatio="none">
      {Array.from({ length: 28 }, (_, i) => {
        const f = i / 27;
        const path = right
          ? `M-8 ${80 + 110*f} C75 ${245 - 320*f} 98 ${-100 + 370*f} 178 ${99 + 45*f} S264 ${86 + 42*f} 316 ${118 + 4*f} Q365 122 400 120`
          : `M-8 ${66+90*f} C48 ${84 + 186*f} 82 ${-84 + 280*f} 160 ${105+25*f} S247 ${68+77*f} 304 ${117+6*f} Q352 120 400 120`;
        return <path key={i} d={path} fill="none" stroke="currentColor" strokeOpacity={0.24 + 0.48*f} />;
      })}
    </svg>
  );
}

function ImportVideo({ onCreated }: Pick<Props, 'onCreated'>) {
  const { t } = useI18n();
  const picker = useRef<HTMLInputElement>(null);
  const [file, setFile] = useState<File | null>(null);
  const [title, setTitle] = useState('');
  const [language, setLanguage] = useState('auto');
  const [bytes, setBytes] = useState(0);
  const [speed, setSpeed] = useState(0);
  const controller = useRef<AbortController | null>(null);
  const percent = file?.size ? Math.floor(bytes / file.size * 100) : 0;
  const [submitting, setSubmitting] = useState(false);
  const [dragging, setDragging] = useState(false);
  const [options, setOptions] = useState(false);
  const [error, setError] = useState('');

  const submit = async (video: File | null) => {
    if (submitting) return;
    setFile(video);
    setError('');
    setBytes(0);
    setSpeed(0);
    const task = new AbortController();
    controller.current = task;
    setSubmitting(true);
    try {
      const result = video ? await api.createProject(video, title.trim(), language, task.signal,
        (n, rate) => { setBytes(n); setSpeed(rate); }) : await api.link(title.trim(), language);
      if (result) onCreated(result.project, result.job);
    } catch (err) {
      if (task.signal.aborted) {
        if (task.signal.reason === 'pause') setError(t('upload.paused'));
        else setFile(null);
      } else setError(errorLines(err).join(' '));
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <section className={dragging ? 'import dragging' : 'import'}
      onDragOver={event => {
        event.preventDefault();
        if (!submitting && event.dataTransfer.types.includes('Files')) setDragging(true);
      }}
      onDragLeave={event => {
        if (!event.currentTarget.contains(event.relatedTarget as Node | null)) setDragging(false);
      }}
      onDrop={event => {
        event.preventDefault();
        setDragging(false);
        if (submitting) return;
        const files = event.dataTransfer.files;
        if (files.length === 1) void submit(files[0]);
        else {
          setFile(null);
          setError(t('upload.single'));
        }
      }}>
      <div className="import-target" aria-live="polite">
        <Signal /><Signal right />
        <h1>{submitting
          ? !file ? t('upload.locating') : percent === 100 ? t('upload.checking') : `${t('common.uploading')} ${percent}%`
          : dragging ? t('upload.release') : t('upload.drop')}</h1>
        {submitting && file && <progress aria-label={t('common.uploading')} value={percent} max={100} />}
        <p>{file ? `${file.name} (${fmtBytes(file.size)})` : t('upload.about')}</p>
        {submitting && file && speed > 0 && <p className="mono">{fmtBytes(bytes)} · {fmtBytes(speed)}/s · {fmtDuration((file.size - bytes) / speed)}</p>}
        <div className="import-actions">
          <input type="file" hidden ref={picker} accept="video/*,.mkv,.mov,.webm,.avi,.ts,.m4v,.wmv,.mpg,.mpeg,.flv"
            onChange={event => {
              const video = event.target.files?.[0];
              event.target.value = '';
              if (video) void submit(video);
            }} />
          {submitting && file ? <>
            {percent < 100 && <button className="btn" onClick={() => controller.current?.abort('pause')}>{t('player.pause')}</button>}
            <button className="btn" onClick={() => controller.current?.abort('cancel')}>{t('common.cancel')}</button>
          </> : <>
          <button className="btn primary" disabled={submitting} onClick={() => picker.current?.click()}>
            <Icon name="upload" />{t('upload.choose')}
          </button>
          <button className="btn" disabled={submitting} onClick={() => void submit(null)}>{t('upload.link')}</button>
          <button className="btn square" title={t('upload.options')} aria-label={t('upload.options')}
            aria-expanded={options} disabled={submitting} onClick={() => setOptions(!options)}>
            <Icon name="settings" />
          </button></>}
        </div>
        <span className="formats">MP4, MOV, WebM, MKV, AVI, TS, M4V, FLV, WMV, MPG, MPEG</span>
      </div>
      {options && <div className="import-options form-grid two">
        <label className="field">{t('upload.title')}
          <input type="text" disabled={submitting} maxLength={160} value={title} onChange={e => setTitle(e.target.value)}
            placeholder={t('upload.titlePlaceholder')} />
        </label>
        <label className="field">{t('upload.languageHint')}
          <select value={language} disabled={submitting} onChange={e => setLanguage(e.target.value)}>
            <option value="auto">{t('upload.langAuto')}</option>
            <option value="ru">{t('lang.russian')}</option>
            <option value="en">{t('lang.english')}</option>
          </select>
        </label>
      </div>}
      {error && <div className="inline-error" role="alert">
        {error} {file && <button className="btn small" onClick={() => void submit(file)}>{t('common.retry')}</button>}
      </div>}
    </section>
  );
}

function Thumbnail({ project }: { project: ProjectSummary }) {
  const [ready, setReady] = useState(false);
  const [visible, setVisible] = useState(false);
  return (
    <span className="thumbnail" ref={useCallback((node: HTMLSpanElement | null) => {
      if (!node || !project.has_video) return;
      const observer = new IntersectionObserver(([entry]) => setVisible(entry.isIntersecting));
      observer.observe(node);
      return () => observer.disconnect();
    }, [project.has_video])}>
      <Icon name="film" size={22} />
      {visible && <img alt="" loading="lazy"
        src={'/api/projects/' + project.id + '/thumbnail'} className={ready ? 'loaded' : ''}
        onLoad={() => setReady(true)} onError={() => setReady(false)} />}
    </span>
  );
}

export default function Library({ summaries, loading, onRefresh, onStorageChanged, notify, onOpen, onCreated }: Props) {
  const { t } = useI18n();
  const [query, setQuery] = useState('');
  const [deleting, setDeleting] = useState(false);

  const remove = async (project?: ProjectSummary) => {
    const prompt = project ? t('settings.confirmDelete', { name: project.title }) : t('library.confirmCleanup');
    if (deleting || !window.confirm(prompt)) return;
    setDeleting(true);
    try {
      if (project) await api.deleteProject(project.id);
      else {
        await api.clearCacheAndProjects();
        setQuery('');
      }
      notify('success', [t(project ? 'project.deletedToast' : 'library.cleaned')]);
    } catch (err) {
      notify('error', errorLines(err).map(line => localizeMessage(t, line)));
    } finally {
      setDeleting(false);
      onStorageChanged();
    }
  };

  const results = summaries.filter(p => p.title.toLowerCase().includes(query.trim().toLowerCase()));
  return (
    <div className="library">
      <ImportVideo onCreated={onCreated} />
      <section>
        <div className="library-head">
          <h2>{t('library.title')} {summaries.length > 0 && <span className="count">{summaries.length}</span>}</h2>
          {summaries.length > 0 && <label className="search"><Icon name="search" size={16} />
            <input type="search" value={query} aria-label={t('library.search')} placeholder={t('library.search')}
              onChange={e => setQuery(e.target.value)} />
          </label>}
          <button className="btn small ghost" onClick={() => void remove()} disabled={loading || deleting}>
            {t('library.cleanup')}
          </button>
          <button className="btn square small ghost" onClick={onRefresh} disabled={loading || deleting}
            aria-label={t('common.refresh')} title={t('common.refresh')}><Icon name="refresh" /></button>
        </div>
        {!results.length && <div className="empty-state" role="status">
          <Icon name={summaries.length ? 'search' : 'projects'} size={32} />
          <h3>{loading ? t('common.loading') : summaries.length ? t('library.none') : t('projects.emptyTitle')}</h3>
          {!loading && (summaries.length
            ? <button className="btn small" onClick={() => setQuery('')}>{t('library.clear')}</button>
            : <p>{t('projects.emptyText')}</p>)}
        </div>}
        {results.length > 0 && <div className="project-list">
          <div className="project-row columns">
            <span>{t('library.name')}</span><span>{t('library.duration')}</span><span>{t('library.flags')}</span>
            <span>{t('library.status')}</span><span>{t('library.updated')}</span>
          </div>
          {results.map(p => (
            <div className="project-entry" key={p.id}>
              <button className="project-row" disabled={deleting} onClick={() => onOpen(p.id)}>
                <span className="clip-title"><Thumbnail project={p} /><strong title={p.title}>{p.title}</strong></span>
                <span className="mono">{fmtDuration(p.duration)}</span>
                <span className="hits"><Icon name="flag" size={14} /><span aria-hidden="true">{p.detections}</span><span className="sr">{t('projects.metaDetections', { count: p.detections })}</span></span>
                {p.has_video ? <span className={`pill status-${p.status}`}>{statusLabel(t, p.status)}</span>
                  : <span className="pill status-warn">{t('library.noSource')}</span>}
                <span className="updated">{fmtDateTime(p.updated_at)}</span>
                <Icon name="right" size={16} />
              </button>
              <button className="btn square small ghost" disabled={loading || deleting}
                aria-label={t('library.delete', { name: p.title })} title={t('settings.deleteProject')}
                onClick={() => void remove(p)}><Icon name="trash" size={16} /></button>
            </div>
          ))}
        </div>}
      </section>
    </div>
  );
}
