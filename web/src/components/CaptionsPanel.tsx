import { useI18n, variantLabel } from '../i18n';
import { useEffect, useState } from 'react';
import { api, errorLines } from '../api';
import type { CaptionsPreview, Variant } from '../types';
import { VARIANTS } from '../util';

interface Props {
  projectId: string;
  refreshToken: string;
  defaultVariant?: Variant;
}

export default function CaptionsPanel({ projectId, refreshToken, defaultVariant = 'clean' }: Props) {
  const { t } = useI18n();
  const [variant, setVariant] = useState<Variant>(defaultVariant);
  const [format, setFormat] = useState<'srt' | 'vtt'>('srt');
  const [data, setData] = useState<CaptionsPreview | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const [copied, setCopied] = useState(false);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    api
      .getCaptions(projectId, variant)
      .then((res) => {
        if (!cancelled) {
          setData(res);
          setError(null);
        }
      })
      .catch((err: unknown) => {
        if (!cancelled) setError(errorLines(err).join(' '));
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [projectId, variant, refreshToken]);

  const text = data ? (format === 'srt' ? data.srt : data.vtt) : '';

  const copy = async () => {
    try {
      await navigator.clipboard.writeText(text);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1500);
    } catch {
      setCopied(false);
    }
  };

  const download = () => {
    const blob = new Blob([text], { type: format === 'srt' ? 'application/x-subrip' : 'text/vtt' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `captions_${variant}.${format}`;
    a.click();
    URL.revokeObjectURL(url);
  };

  return (
    <div className="captions-panel">
      <div className="captions-toolbar">
        <div className="segmented" role="group" aria-label={t('captions.variantAria')}>
          {VARIANTS.map((v) => (
            <button
              key={v}
              type="button"
              className={`seg ${variant === v ? 'active' : ''}`}
              aria-pressed={variant === v}
              onClick={() => setVariant(v)}
            >
              {variantLabel(t, v)}
            </button>
          ))}
        </div>
        <div className="segmented" role="group" aria-label={t('captions.formatAria')}>
          {(['srt', 'vtt'] as const).map((f) => (
            <button
              key={f}
              type="button"
              className={`seg ${format === f ? 'active' : ''}`}
              aria-pressed={format === f}
              onClick={() => setFormat(f)}
            >
              {f.toUpperCase()}
            </button>
          ))}
        </div>
        <span className="muted small-text">{data ? t('captions.cueCount', { count: data.cue_count }) : loading ? t('common.loading') : ''}</span>
        <span className="spacer" />
        <button type="button" className="btn small ghost" onClick={copy} disabled={!text}>
          {copied ? t('common.copied') : t('common.copy')}
        </button>
        <button type="button" className="btn small ghost" onClick={download} disabled={!text}>
          ⬇ {t('common.download')}
        </button>
      </div>
      {error && <div className="inline-error">{error}</div>}
      {data && data.cue_count === 0 && (
        <div className="empty-state small">
          {t('captions.empty')}
        </div>
      )}
      <pre className="captions-pre">{text || (loading ? t('captions.loadingCaptions') : '')}</pre>
    </div>
  );
}
