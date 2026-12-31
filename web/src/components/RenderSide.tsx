import { localizeMessage, statusLabel, useI18n } from '../i18n';
import Icon from './Icon';
import RenderPanel, { type RenderProps } from './RenderPanel';

export default function RenderSide(props: RenderProps) {
  const { t } = useI18n();
  const { preflight } = props.project;
  const state = preflight.variants.clean;
  const analyzing = props.project.status === 'analyzing';
  const items = preflight.items.filter((item) =>
    item.variants.includes('clean') &&
    (item.status !== 'pass' || !['consent', 'tts_provider'].includes(item.id)),
  );

  return (
    <div className="render-side">
      <RenderPanel {...props}>
        <section className="card preflight">
          <div className="card-head">
            <h2>{t('preflight.heading')}</h2>
            {analyzing ? (
              <span className="pill status-analyzing">{t('project.jobAnalyzing')}</span>
            ) : (
              <span className={`pill status-${state.status}`}>{state.ready ? t('preflight.ready') : t('preflight.blocked')}</span>
            )}
          </div>
          <div className="preflight-list">
            {!analyzing && items.map((item) => (
              <div key={item.id} className={`preflight-item status-${item.status}`}>
                <div className="preflight-label">
                  {localizeMessage(t, item.label)}
                  <span className={`pill status-${item.status}`}>
                    {item.status === 'pass' && <Icon name="check" size={17} />}
                    <span className={item.status === 'pass' ? 'sr' : undefined}>{statusLabel(t, item.status)}</span>
                  </span>
                </div>
                {item.status !== 'pass' && <div className="preflight-detail">{localizeMessage(t, item.detail)}</div>}
              </div>
            ))}
          </div>
        </section>
      </RenderPanel>
    </div>
  );
}
