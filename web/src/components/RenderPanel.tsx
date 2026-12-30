import { type TranslationKey, actionLabel, fitStatusLabel, statusLabel, localizeMessage, useI18n, type TFunction, qualityLabel, variantLabel } from '../i18n';
import { useMemo, useState } from 'react';
import { downloadUrl } from '../api';
import type { Container, Job, Project, QCReport, Quality, RenderRecord, Variant } from '../types';
import { VARIANTS, fmtDateTime, fmtNumber } from '../util';

const OUTPUT_KINDS: Array<[keyof RenderRecord['outputs'], TranslationKey]> = [
  ['video', 'output.video'],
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
  tts_spans: 'metric.tts_spans',
  render_time_s: 'metric.render_time_s',
  video_codec: 'metric.video_codec',
  back_asr_recall: 'metric.back_asr_recall',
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
        <span className="muted">
          {t('qcview.meta', { variant: variantLabel(t, qc.variant), quality: qualityLabel(t, qc.quality), date: fmtDateTime(qc.generated_at) })}
        </span>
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
      {qc.spans.length > 0 && (
        <div className="table-scroll">
          <table className="data-table compact">
            <thead>
              <tr>
                <th>{t('qcview.slot')}</th>
                <th>{t('qcview.text')}</th>
                <th>{t('qcview.action')}</th>
                <th>{t('qcview.natural')}</th>
                <th>{t('qcview.tempo')}</th>
                <th>{t('qcview.fit')}</th>
              </tr>
            </thead>
            <tbody>
              {qc.spans.map((span, index) => (
                <tr key={`${String(span.slot_id)}-${index}`}>
                  <td>{String(span.slot_id ?? '—')}</td>
                  <td>{String(span.text ?? '')}</td>
                  <td>{actionLabel(t, String(span.action ?? ''))}</td>
                  <td>
                    {span.natural_duration !== undefined
                      ? `${fmtNumber(span.natural_duration, 2)} → ${fmtNumber(span.slot_duration, 2)}`
                      : '—'}
                  </td>
                  <td>{span.tempo !== undefined ? `×${fmtNumber(span.tempo, 2)}` : '—'}</td>
                  <td>{span.status !== undefined ? fitStatusLabel(t, String(span.status)) : '—'}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}

function RenderRow({
  projectId,
  render,
  defaultOpen,
}: {
  projectId: string;
  render: RenderRecord;
  defaultOpen: boolean;
}) {
  const { t } = useI18n();
  const [override, setOverride] = useState<boolean | null>(null);
  const open = override ?? defaultOpen;
  const outputs = OUTPUT_KINDS.filter(([kind]) => Boolean(render.outputs[kind]));
  return (
    <div className={`render-row status-${render.status}`}>
      <button type="button" className="render-head" onClick={() => setOverride(!open)} aria-expanded={open}>
        <span className={`pill v-${render.variant}`}>{variantLabel(t, render.variant)}</span>
        <span className="pill subtle">{qualityLabel(t, render.quality)}</span>
        <span className="pill subtle">{render.container}</span>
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
      {render.status === 'running' && <div className="render-message">{localizeMessage(t, render.message)}</div>}
      {render.status === 'failed' && <div className="inline-error">{render.error ?? render.message ?? t('render.failedDefault')}</div>}
      {open && (
        <div className="render-body">
          <div className="render-meta">
            <span>ID {render.id}</span>
            {render.provider && <span>{t('render.provider', { provider: render.provider })}</span>}
            {render.duration_ms !== null && <span>{t('render.renderTime', { seconds: (render.duration_ms / 1000).toFixed(1) })}</span>}
            {render.plan_hash && <span title={render.plan_hash}>{t('render.plan', { hash: render.plan_hash.slice(0, 8) })}</span>}
          </div>
          {outputs.length > 0 && (
            <div className="downloads">
              {outputs.map(([kind, label]) => (
                <a
                  key={kind}
                  className="btn small ghost"
                  href={downloadUrl(projectId, render.id, kind)}
                  title={render.outputs[kind] ?? ''}
                >
                  ⬇ {t(label)}
                </a>
              ))}
            </div>
          )}
          {render.qc && <QCView qc={render.qc} />}
        </div>
      )}
    </div>
  );
}

interface Props {
  project: Project;
  activeJob: Job | null;
  onRender: (req: { variant: Variant; quality: Quality; container: Container | 'auto' }) => Promise<boolean>;
}

export default function RenderPanel({ project, activeJob, onRender }: Props) {
  const { t } = useI18n();
  const [variant, setVariant] = useState<Variant>('edited');
  const [quality, setQuality] = useState<Quality>('draft');
  const [container, setContainer] = useState<Container | 'auto'>('auto');
  const [submitting, setSubmitting] = useState(false);

  const variantState = project.preflight.variants[variant];
  const jobBusy = Boolean(activeJob && (activeJob.status === 'queued' || activeJob.status === 'running'));
  const busy = submitting || jobBusy || project.status === 'analyzing' || project.status === 'rendering';
  const renders = project.renders;

  const newestDoneId = useMemo(() => renders.find((r) => r.status === 'done')?.id ?? null, [renders]);

  const submit = async () => {
    setSubmitting(true);
    try {
      await onRender({ variant, quality, container });
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <section className="card">
      <div className="card-head">
        <h2>{t('render.heading')}</h2>
        <span className="muted small-text">{t('render.subtitle')}</span>
      </div>
      <div className="form-grid three render-options">
        <label className="field">
          <span className="field-label">{t('render.variant')}</span>
          <select value={variant} onChange={(e) => setVariant(e.target.value as Variant)}>
            {VARIANTS.map((v) => (
              <option key={v} value={v}>
                {variantLabel(t, v)}
              </option>
            ))}
          </select>
        </label>
        <label className="field">
          <span className="field-label">{t('render.qualityPass')}</span>
          <select value={quality} onChange={(e) => setQuality(e.target.value as Quality)}>
            <option value="draft">{t('render.qualityDraft')}</option>
            <option value="final">{t('render.qualityFinal')}</option>
          </select>
        </label>
        <label className="field">
          <span className="field-label">{t('render.container')}</span>
          <select value={container} onChange={(e) => setContainer(e.target.value as Container | 'auto')}>
            <option value="auto">{t('render.containerAuto')}</option>
            <option value="mp4">MP4</option>
            <option value="mov">MOV</option>
            <option value="webm">WebM</option>
          </select>
        </label>
      </div>
      <div className="render-variant-note">
        {variantState?.ready ? (
          <span className="text-pass">{t('render.preflightPassed', { variant: variantLabel(t, variant) })}</span>
        ) : (
          <span className="text-fail">
            {t('render.preflightBlocks', { variant: variantLabel(t, variant), reason: localizeMessage(t, variantState?.blocking[0]) || t('render.preflightBlocksFallback') })}
          </span>
        )}
      </div>
      <div className="form-actions">
        <button type="button" className="btn primary" disabled={busy || !variantState?.ready} onClick={submit}>
          {busy ? (jobBusy ? t('render.jobRunning') : t('common.starting')) : t('render.renderButton', { variant: variantLabel(t, variant) })}
        </button>
        {project.preflight.variants[variant]?.warnings.length ? (
          <span className="text-warn small-text">
            {t('render.warnings', { count: project.preflight.variants[variant].warnings.length })}
          </span>
        ) : null}
      </div>

      <div className="renders-list">
        <h3>
          {t('renders.heading')} <span className="count">{renders.length}</span>
        </h3>
        {renders.length === 0 && <div className="empty-state small">{t('renders.empty')}</div>}
        {renders.map((r) => (
          <RenderRow key={r.id} projectId={project.id} render={r} defaultOpen={r.id === newestDoneId} />
        ))}
      </div>
    </section>
  );
}
