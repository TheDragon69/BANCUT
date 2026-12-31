import Icon from './Icon';
import { type TranslationKey, statusLabel, localizeMessage, useI18n, type TFunction } from '../i18n';
import { useEffect, useState, type MouseEvent } from 'react';
import { api, downloadUrl } from '../api';
import type { Container, Job, Project, QCReport, RenderRecord, VideoEncoder } from '../types';
import { fmtDateTime, fmtNumber } from '../util';

const OUTPUT_KINDS: Array<[keyof RenderRecord['outputs'], TranslationKey]> = [
  ['mix', 'output.mix'],
  ['srt', 'output.srt'],
  ['vtt', 'output.vtt'],
  ['stem_original', 'output.stem_original'],
  ['stem_inserts', 'output.stem_inserts'],
  ['qc_md', 'output.qc_md'],
  ['qc_json', 'output.qc_json'],
];

const METRIC_LABELS: Record<string, TranslationKey> = {
  integrated_lufs: 'metric.integrated_lufs',
  true_peak_dbtp: 'metric.true_peak_dbtp',
  loudness_range_lu: 'metric.loudness_range_lu',
  source_duration_s: 'metric.source_duration_s',
  output_duration_s: 'metric.output_duration_s',
  edited_spans: 'metric.edited_spans',
  render_time_s: 'metric.render_time_s',
  video_codec: 'metric.video_codec',
  video_encoder: 'render.encoder',
};

function statusPill(t: TFunction, status: string) {
  return <span className={`pill status-${status}`}>{statusLabel(t, status)}</span>;
}

function QCView({ qc }: { qc: QCReport }) {
  const { t } = useI18n();
  return (
    <div className="qc-view">
      <div className="qc-head">
        <span className={`pill qc-${qc.overall}`}>{t('qcview.head', { overall: statusLabel(t, qc.overall) })}</span>
      </div>
      <div className="qc-checks">
        {qc.checks.filter((check) => check.id !== 'approval').map((check) => (
          <div key={check.id} className={`qc-check status-${check.status}`}>
            <span className={`status-dot dot-${check.status}`} aria-hidden="true" />
            <div className="qc-check-body">
              <div className="qc-check-label">
                {localizeMessage(t, check.label)} <span className={`pill status-${check.status}`}>{statusLabel(t, check.status)}</span>
              </div>
              <div className="qc-check-detail">{localizeMessage(t, check.detail)}</div>
            </div>
          </div>
        ))}
      </div>
      {Object.keys(qc.metrics).length > 0 && (
        <div className="qc-metrics">
          {Object.entries(qc.metrics).map(([key, value]) => (
            <div key={key} className="metric">
              <span className="metric-label">{Object.hasOwn(METRIC_LABELS, key) ? t(METRIC_LABELS[key]) : key}</span>
              <span className="metric-value">{typeof value === 'number' ? fmtNumber(value, 3) : String(value ?? '—')}</span>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

type SavePicker = (options: {
  suggestedName: string;
  types: { description: string; accept: Record<string, string[]> }[];
}) => Promise<FileSystemFileHandle>;

function SaveVideo({ project, render }: { project: Project; render: RenderRecord }) {
  const { t } = useI18n();
  const [status, setStatus] = useState<'idle' | 'saving' | 'saved' | 'error'>('idle');
  const picker = (window as Window & { showSaveFilePicker?: SavePicker }).showSaveFilePicker;
  const url = downloadUrl(project.id, render.id, 'video');
  const ext = render.container;
  const name = project.title.replace(/[<>:"/\\|?*\x00-\x1f]/g, '_').trim().slice(0, 120) || 'BANCUT';
  const fileName = `${name}_clean.${ext}`;

  const save = async (event: MouseEvent<HTMLAnchorElement>) => {
    if (!picker || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
    event.preventDefault();
    if (status === 'saving') return;
    setStatus('saving');
    try {
      const mime = ext === 'mov' ? 'video/quicktime' : `video/${ext}`;
      const file = await picker.call(window, {
        suggestedName: fileName,
        types: [{ description: ext.toUpperCase(), accept: { [mime]: [`.${ext}`] } }],
      });
      const response = await fetch(url);
      if (!response.ok || !response.body) throw new Error(response.statusText);
      // Stream directly to disk, even for multi-gigabyte uploads.
      await response.body.pipeTo(await file.createWritable());
      setStatus('saved');
    } catch (error) {
      setStatus(error instanceof DOMException && error.name === 'AbortError' ? 'idle' : 'error');
    }
  };

  return (
    <div className="save-video">
      <a className="btn primary" href={url} download={fileName} onClick={save} aria-disabled={status === 'saving'}>
        {status === 'saving' ? t('common.saving') : t('render.saveAs')}
      </a>
      {status === 'saved' && <span role="status" className="text-pass">{t('render.saved')}</span>}
      {!picker && <span className="muted small-text">{t('render.saveHint')}</span>}
      {status === 'error' && (
        <div role="alert" className="inline-error">
          {t('render.saveError')} <a href={url} download={fileName}>{t('common.download')}</a>
        </div>
      )}
    </div>
  );
}

function RenderRow({ project, render, defaultOpen, remove }: { remove?: () => void; project: Project; render: RenderRecord; defaultOpen: boolean }) {
  const { t } = useI18n();
  const [override, setOverride] = useState<boolean | null>(null);
  const open = override ?? defaultOpen;
  const [report, setReport] = useState<QCReport | null>(null);
  const [reportError, setReportError] = useState(false);
  const outputs = OUTPUT_KINDS.filter(([kind]) => Boolean(render.outputs[kind]));
  return (
    <div className={`render-row status-${render.status}`}>
      <button type="button" className="render-head" onClick={() => setOverride(!open)} aria-expanded={open}>
        <span className="pill subtle">{render.container}</span>
        {render.video_encoder === 'h264_nvenc' && <span className="pill subtle">NVENC</span>}
        {statusPill(t, render.status)}
        <span className="muted small-text">{fmtDateTime(render.created_at)}</span>
        <span className="spacer" />
        {render.qc && <span className={`pill qc-${render.qc.overall}`}>{t('qcview.head', { overall: statusLabel(t, render.qc.overall) })}</span>}
        <span className="chevron">{open ? '▾' : '▸'}</span>
      </button>
      {(render.status === 'queued' || render.status === 'running') && (
        <div className="progress-line">
          <div className="progress-fill" style={{ width: `${Math.round(render.progress * 100)}%` }} />
        </div>
      )}
      {render.export_filename && render.status === 'done' && (
        <div className="render-message export-filename">
          {render.status === 'done' && <span className="text-pass">{t('render.saved')} · </span>}
          {render.export_filename}
        </div>
      )}
      {render.status === 'running' && <div className="render-message">{localizeMessage(t, render.message)}</div>}
      {render.status === 'failed' && <div className="inline-error">{localizeMessage(t, render.error ?? render.message) || t('render.failedDefault')}</div>}
      {open && (
        <div className="render-body">
          {render.status === 'done' && render.outputs.video && <SaveVideo project={project} render={render} />}
          {(outputs.length > 0 || render.qc) && (
            <details className="render-details" onToggle={event => {
              if (event.currentTarget.open && render.qc && !report) {
                setReportError(false);
                void api.getRender(project.id, render.id).then(result => setReport(result.qc))
                  .catch(() => setReportError(true));
              }
            }}>
              <summary>{t('render.details')}</summary>
              <div className="downloads">
                {outputs.map(([kind, label]) => (
                  <a key={kind} className="btn small ghost" href={downloadUrl(project.id, render.id, kind)}>
                    <Icon name="download" size={15} />{t(label)}
                  </a>
                ))}
              </div>
              {report && <QCView qc={report} />}
              {reportError && <p className="inline-error">{t('api.requestFailed')}</p>}
            </details>
          )}
          {remove && <button className="btn small ghost" onClick={remove}>{t('render.remove')}</button>}
        </div>
      )}
    </div>
  );
}

export interface RenderProps {
  project: Project;
  activeJob: Job | null;
  onRender: (container: Container | 'auto', encoder: VideoEncoder, keep: boolean) => Promise<boolean>;
  onRefresh: () => Promise<void>;
  onError: (e: unknown) => void;
}

export default function RenderPanel({ project, activeJob, onRender, onRefresh, onError, children }: React.PropsWithChildren<RenderProps>) {
  const { t } = useI18n();
  const [container, setContainer] = useState<Container | 'auto'>('auto');
  const [encoder, setEncoder] = useState<VideoEncoder>('copy');
  const [keep, setKeep] = useState(true);
  const [older, setOlder] = useState<RenderRecord[]>([]);
  const [end, setEnd] = useState(false);
  useEffect(() => { setOlder([]); setEnd(false); }, [project.renders]);
  const [submitting, setSubmitting] = useState(false);
  const busy = submitting || activeJob?.status === 'queued' || activeJob?.status === 'running'
    || project.status === 'analyzing' || project.status === 'rendering';
  const history = [...project.renders, ...older];
  const more = history.length >= 20 && !end;
  const renders = history.filter((r) => r.variant === 'clean' && r.quality === 'final')
    .map((r) => activeJob?.type === 'render' && (activeJob.status === 'queued' || activeJob.status === 'running')
      && (r.status === 'queued' || r.status === 'running')
      ? { ...r, status: activeJob.status, progress: activeJob.progress, message: activeJob.message }
      : r);
  const newestDoneId = renders.find((r) => r.status === 'done')?.id;

  const submit = async () => {
    setSubmitting(true);
    try {
      await onRender(container, encoder, keep);
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <>
      <section className="card export">
        <div className="card-head">
          <h2>{t('render.clean')}</h2>
        </div>
        <div className="render-options">
          <div className="cleanup"><span className="pill subtle">{t('action.mute')}</span></div>
          <label className="field">
            <span className="field-label">{t('render.encoder')}</span>
            <select value={encoder} disabled={busy} onChange={(e) => {
              const value = e.target.value as VideoEncoder;
              setEncoder(value);
              if (value === 'h264_nvenc' && container === 'webm') setContainer('auto');
            }}>
              <option value="copy">{t('render.original')}</option>
              <option value="h264_nvenc">GPU · H.264 (NVENC)</option>
            </select>
          </label>
          <label className="field">
            <span className="field-label">{t('render.container')}</span>
            <select value={container} disabled={busy} onChange={(e) => setContainer(e.target.value as Container | 'auto')}>
              <option value="auto">{t('render.containerAuto')}</option>
              <option value="mp4">MP4</option>
              <option value="mov">MOV</option>
              {encoder === 'copy' && <option value="webm">WebM</option>}
            </select>
          </label>
          <label><input type="checkbox" checked={keep} disabled={busy} onChange={e => setKeep(e.target.checked)} /> {t('render.keep')}</label>
          <button type="button" className="btn primary" disabled={busy || !project.preflight.variants.clean.ready} onClick={submit}>
            <Icon name="export" />{submitting ? t('render.choosing') : project.status === 'rendering' ? t('render.jobRunning') : t('render.renderButton')}
          </button>
        </div>
        {encoder === 'h264_nvenc' && <p className="hint">{t('render.gpuHint')}</p>}
        <p className="hint">{t('render.chooseHint')}</p>
      </section>
      {children}
      {(renders.length > 0 || more) && (
        <section className="card renders-list">
          <h2>{t('render.history')}</h2>
          {renders.map((r) => (
            <RenderRow key={r.id} project={project} render={r} defaultOpen={r.id === newestDoneId}
              remove={busy ? undefined : () => {
                if (window.confirm(t('render.confirm'))) void api.removeRender(project.id, r.id).then(onRefresh).catch(onError);
              }} />
          ))}
          {more && <button className="btn small" disabled={busy} onClick={() => void api.history(project.id, history.length)
            .then(rows => { setOlder([...older, ...rows]); setEnd(rows.length < 20); }).catch(onError)}>{t('render.older')}</button>}
        </section>
      )}
    </>
  );
}
