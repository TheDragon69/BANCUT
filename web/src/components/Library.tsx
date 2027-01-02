import { useCallback, useState } from 'react';
import { api, errorLines } from '../api';
import { localizeMessage, statusLabel, useI18n } from '../i18n';
import type { Job, Project, ProjectSummary } from '../types';
import { fmtDateTime, fmtDuration } from '../util';
import DeleteDialog from './DeleteDialog';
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

// A web File has no local path. The desktop drop handler supplies a one-use
// reference to the original. Never fall back to uploading the file.
function dropReference(event: DragEvent): Promise<string> {
  const requestId = crypto.randomUUID().replaceAll('-', '');
  const name = 'bancut-drop-' + requestId;
  return new Promise(resolve => {
    const finish = (event?: Event) => {
      window.clearTimeout(timer);
      window.removeEventListener(name, finish);
      resolve((event as CustomEvent<string> | undefined)?.detail || '');
    };
    const timer = window.setTimeout(finish, 4000);
    window.addEventListener(name, finish);
    Object.assign(event, { bancutDrop: requestId });
  });
}

const videoFormats = ['MP4', 'MOV', 'WebM', 'MKV', 'AVI', 'TS', 'M4V', 'FLV', 'WMV', 'MPG', 'MPEG'];

function ImportVideo({ onCreated }: Pick<Props, 'onCreated'>) {
  const { t } = useI18n();
  const [submitting, setSubmitting] = useState(false);
  const [dragging, setDragging] = useState(false);
  const [error, setError] = useState('');

  const submit = async (drop?: DragEvent) => {
    if (submitting) return;
    setError('');
    setSubmitting(true);
    try {
      const dropId = drop && document.documentElement.dataset.desktopDrop ? await dropReference(drop) : undefined;
      if (drop && !dropId) {
        setError(t('warn.pickOriginal'));
        return;
      }
      const result = await api.importVideo(dropId);
      if (result) onCreated(result.project, result.job);
    } catch (err) {
      setError(errorLines(err).map(line => localizeMessage(t, line)).join(' '));
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <section className={dragging ? 'import dragging' : 'import'}
      onDragOver={event => {
        event.preventDefault();
        if (!submitting && document.documentElement.dataset.desktopDrop && event.dataTransfer.types.includes('Files')) setDragging(true);
      }}
      onDragLeave={event => {
        if (!event.currentTarget.contains(event.relatedTarget as Node | null)) setDragging(false);
      }}
      onDrop={event => {
        event.preventDefault();
        setDragging(false);
        if (submitting) return;
        const files = event.dataTransfer.files;
        if (files.length !== 1) setError(t('upload.single'));
        else if (!videoFormats.some(format => files[0].name.toLowerCase().endsWith('.' + format.toLowerCase()))) {
          setError(t('warn.videoOnly'));
        } else void submit(event.nativeEvent);
      }}>
      <div className="import-target" aria-live="polite">
        <Signal /><Signal right />
        <h1>{submitting ? t('upload.locating') : dragging ? t('upload.release') : <>
          <span className="drop-title">{t('upload.drop')}</span>
          <span className="picker-title">{t('upload.heading')}</span>
        </>}</h1>
        <p>{t('upload.about')}</p>
        <button id="import-video" className="btn primary" disabled={submitting} onClick={() => void submit()}>
          <Icon name="upload" />{t('upload.choose')}
        </button>
        <span className="formats">{videoFormats.join(', ')}</span>
      </div>
      {error && <div className="inline-error" role="alert">{error}</div>}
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
  const [deleteTarget, setDeleteTarget] = useState<ProjectSummary | 'all' | null>(null);
  const [deleting, setDeleting] = useState(false);

  const remove = async (confirmed: boolean) => {
    setDeleteTarget(null);
    if (!confirmed || !deleteTarget || deleting) return;
    setDeleting(true);
    try {
      if (deleteTarget === 'all') {
        await api.clearCacheAndProjects();
        setQuery('');
      } else await api.deleteProject(deleteTarget.id);
      notify('success', [t(deleteTarget === 'all' ? 'library.cleaned' : 'project.deletedToast')]);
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
          <button className="btn small ghost" onClick={() => setDeleteTarget('all')} disabled={loading || deleting}>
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
                onClick={() => setDeleteTarget(p)}><Icon name="trash" size={16} /></button>
            </div>
          ))}
        </div>}
      </section>
      {deleteTarget && <DeleteDialog target={deleteTarget} onDecision={remove} />}
    </div>
  );
}
