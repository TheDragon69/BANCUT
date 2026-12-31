import { useI18n } from '../i18n';
import { useRef, useState } from 'react';
import CueList from './CueList';
import type { Project, CuePage } from '../types';


interface Props {
  project: Project;
  onSeek: (time: number) => void;
  refreshKey: number;
  onUpload: (file: File) => Promise<boolean>;
}

export default function TranscriptPanel({ project, refreshKey, onUpload, onSeek }: Props) {
  const { t } = useI18n();
  const [transcript, setTranscript] = useState<CuePage | null>(null);
  const [uploading, setUploading] = useState(false);
  const [fileName, setFileName] = useState('');
  const fileRef = useRef<HTMLInputElement>(null);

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
          <span className="pill subtle">{t('transcript.cues', { count: Number(analysis.cue_count ?? 0) })}</span>
          <span className="pill subtle">{t('transcript.words', { count: transcript?.word_count ?? 0 })}</span>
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

      <CueList key={project.updated_at + refreshKey} projectId={project.id} onSeek={onSeek} onPage={setTranscript} />
    </div>
  );
}
