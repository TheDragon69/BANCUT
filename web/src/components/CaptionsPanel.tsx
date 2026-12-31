import Icon from './Icon';
import { useI18n } from '../i18n';
import CueList from './CueList';
import { useState } from 'react';
import { api, errorLines } from '../api';

interface Props {
  projectId: string;
  onSeek: (time: number) => void;
  refreshToken: string;
}

export default function CaptionsPanel({ projectId, refreshToken, onSeek }: Props) {
  const { t } = useI18n();
  const [format, setFormat] = useState<'srt' | 'vtt'>('srt');
  const [error, setError] = useState('');
  const [copied, setCopied] = useState(false);
  const [loading, setLoading] = useState(false);

  const full = async (copy: boolean) => {
    setLoading(true);
    setError('');
    try {
      const text = (await api.getCaptions(projectId, format))[format];
      if (copy) {
        await navigator.clipboard.writeText(text);
        setCopied(true);
        window.setTimeout(() => setCopied(false), 1500);
        return;
      }
      const blob = new Blob([text], { type: format === 'srt' ? 'application/x-subrip' : 'text/vtt' });
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = `captions_clean.${format}`;
      a.click();
      URL.revokeObjectURL(url);
    } catch (e) {
      setError(errorLines(e).join(' '));
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="captions-panel">
      <div className="captions-toolbar">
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
        <span className="spacer" />
        <button type="button" className="btn small ghost" onClick={() => void full(true)} disabled={loading}>
          {copied ? t('common.copied') : t('common.copy')}
        </button>
        <button type="button" className="btn small ghost" onClick={() => void full(false)} disabled={loading}>
          <Icon name="download" size={15} />{t('common.download')}
        </button>
      </div>
      {error && <div className="inline-error">{error}</div>}
      <CueList key={refreshToken} projectId={projectId} format={format} onSeek={onSeek} />
    </div>
  );
}
