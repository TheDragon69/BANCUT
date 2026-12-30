import { statusLabel, localizeMessage, useI18n, variantLabel, variantShortLabel } from '../i18n';
import { useState } from 'react';
import type { Container, Job, Project, Quality, Variant } from '../types';
import { VARIANTS } from '../util';
import RenderPanel from './RenderPanel';

interface Props {
  project: Project;
  activeJob: Job | null;
  onRender: (req: { variant: Variant; quality: Quality; container: Container | 'auto' }) => Promise<boolean>;
}

function PreflightCard({ project }: { project: Project }) {
  const { t } = useI18n();
  const [variant, setVariant] = useState<Variant>('edited');
  const state = project.preflight.variants[variant];
  const items = project.preflight.items.filter((item) => item.variants.includes(variant));

  return (
    <section className="card">
      <div className="card-head">
        <h2>{t('preflight.heading')}</h2>
        {state && <span className={`pill status-${state.status}`}>{state.ready ? t('preflight.ready') : t('preflight.blocked')}</span>}
      </div>
      <div className="variant-tabs">
        {VARIANTS.map((v) => {
          const st = project.preflight.variants[v];
          return (
            <button
              key={v}
              type="button"
              className={`variant-tab ${variant === v ? 'active' : ''}`}
              onClick={() => setVariant(v)}
            >
              <span className={`status-dot dot-${st?.status ?? 'skipped'}`} aria-hidden="true" />
              {variantShortLabel(t, v)}
            </button>
          );
        })}
      </div>
      {state && state.blocking.length > 0 && (
        <div className="notice error">
          <strong>{t('preflight.blocking', { variant: variantLabel(t, variant) })}</strong>
          <ul>
            {state.blocking.map((line) => (
              <li key={line}>{localizeMessage(t, line)}</li>
            ))}
          </ul>
        </div>
      )}
      <div className="preflight-list">
        {items.map((item) => (
          <div key={`${item.id}-${item.label}`} className={`preflight-item status-${item.status}`}>
            <span className={`status-dot dot-${item.status}`} aria-hidden="true" />
            <div>
              <div className="preflight-label">
                {localizeMessage(t, item.label)} <span className={`pill status-${item.status}`}>{statusLabel(t, item.status)}</span>
              </div>
              <div className="preflight-detail">{localizeMessage(t, item.detail)}</div>
            </div>
          </div>
        ))}
      </div>
    </section>
  );
}

export default function RenderSide({ project, activeJob, onRender }: Props) {
  return (
    <div className="render-side">
      <PreflightCard project={project} />
      <RenderPanel project={project} activeJob={activeJob} onRender={onRender} />
    </div>
  );
}
