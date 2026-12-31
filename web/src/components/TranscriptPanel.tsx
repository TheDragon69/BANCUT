import { useI18n } from '../i18n';
import { useEffect, useRef, useState } from 'react';
import { api } from '../api';
import type { Project, Transcript } from '../types';
import { fmtClock } from '../util';

interface Props {
  project: Project;
  refreshKey: number;
  onUpload: (file: File) => Promise<boolean>;
}

export default function TranscriptPanel({ project, refreshKey, onUpload }: Props) {
  const { t } = useI18n();
  const [transcript, setTranscript] = useState<Transcript | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [uploading, setUploading] = useState(false);
  const [fileName, setFileName] = useState('');
  const fileRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    api
      .getTranscript(project.id)
      .then((data) => {
        if (!cancelled) {
          setTranscript(data);
          setError(null);
        }
      })
      .catch((err: unknown) => {
        if (!cancelled) setError(err instanceof Error ? err.message : String(err));
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [project.id, refreshKey, project.updated_at]);

  const upload = async () => {
    const file = fileRef.current?.files?.[0];
    if (!file) return;
    setUploading(true);
    const ok = await onUpload(file);
    setUploading(false);
    if (ok && fileRef.current) {
      fileRef.current.value = '';
      setFileName('');
    }
  };

  const analysis = project.analysis ?? {};

  return (
    <div className="transcript-panel">
      {error && <div className="inline-error">{error}</div>}
      <div className="transcript-summary">
        <div>
          <span className="pill subtle">{t('transcript.source', { value: transcript?.source ?? project.transcript_filename ?? t('transcript.none') })}</span>
          {transcript?.engine && <span className="pill subtle">{t('transcript.engine', { value: transcript.engine })}</span>}
          {transcript?.model && <span className="pill subtle">{t('transcript.model', { value: transcript.model })}</span>}
          {transcript?.source === 'asr' && analysis.transcript_cached === true && (
            <span className="pill subtle">{t('transcript.cached')}</span>
          )}
          {transcript?.devices?.map((device) => (
            <span key={device} className="pill subtle">{device === 'cuda' ? 'GPU (CUDA)' : 'CPU'}</span>
          ))}
          {transcript?.language && <span className="pill subtle">{t('transcript.lang', { value: transcript.language })}</span>}
          <span className="pill subtle">{t('transcript.cues', { count: transcript?.cues.length ?? 0 })}</span>
          <span className="pill subtle">{t('transcript.words', { count: transcript?.words.length ?? 0 })}</span>
          {typeof analysis.total_ms === 'number' && (
            <span className="pill subtle">{t('transcript.analysisTime', { ms: Math.round(Number(analysis.total_ms)) })}</span>
          )}
        </div>
        <div className="input-row">
          <label className="file-picker">
            <span className="btn small">{t('common.chooseFile')}</span>
            <span className="file-hint">{fileName || t('common.noFile')}</span>
            <input ref={fileRef} type="file" accept=".srt,.vtt,.json,.txt" aria-label={t('transcript.fileAria')}
              onChange={(e) => setFileName(e.target.files?.[0]?.name ?? '')} />
          </label>
          <button type="button" className="btn small" disabled={!project.source_url || !fileName || uploading || project.status === 'analyzing' || project.status === 'rendering'} onClick={upload}>
            {uploading ? t('common.uploading') : t('common.uploadAnalyze')}
          </button>
        </div>
        <p className="hint">
          {t('transcript.hint')}
        </p>
      </div>

      {loading && <div className="empty-state small">{t('transcript.loading')}</div>}
      {!loading && !transcript && (
        <div className="empty-state small">
          {t('transcript.empty')}
        </div>
      )}
      {transcript && transcript.cues.length > 0 && (
        <div className="table-scroll">
          <table className="data-table compact">
            <thead>
              <tr>
                <th>#</th>
                <th>{t('transcript.colStart')}</th>
                <th>{t('transcript.colEnd')}</th>
                <th>{t('transcript.colText')}</th>
              </tr>
            </thead>
            <tbody>
              {transcript.cues.map((cue, index) => (
                <tr key={cue.id} className="cue-row">
                  <td className="muted">{index + 1}</td>
                  <td className="mono">{fmtClock(cue.start)}</td>
                  <td className="mono">{fmtClock(cue.end)}</td>
                  <td>{cue.text}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
