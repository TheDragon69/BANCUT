import { useI18n } from '../i18n';
import { useState } from 'react';
import type { Project } from '../types';
import { parseList } from '../util';

interface Props {
  project: Project;
  onSave: (patch: Record<string, unknown>) => Promise<boolean>;
  onDelete: () => Promise<void>;
}

export default function ProjectSettings({ project, onSave, onDelete }: Props) {
  const { t } = useI18n();
  const [title, setTitle] = useState(project.title);
  const [description, setDescription] = useState(project.description);
  const [tags, setTags] = useState(project.tags.join(', '));
  const [mode, setMode] = useState(project.mode);
  const [languageHint, setLanguageHint] = useState(project.language_hint);
  const [defaultCleanAction, setDefaultCleanAction] = useState(project.default_clean_action);
  const [provider, setProvider] = useState(project.tts_provider);
  const [targetLufs, setTargetLufs] = useState(String(project.target_lufs));
  const [maxTruePeak, setMaxTruePeak] = useState(String(project.max_true_peak));
  const [saving, setSaving] = useState(false);
  const [saved, setSaved] = useState(false);
  const [localError, setLocalError] = useState<string | null>(null);

  const save = async () => {
    const lufs = Number.parseFloat(targetLufs);
    const peak = Number.parseFloat(maxTruePeak);
    if (!Number.isFinite(lufs) || lufs < -30 || lufs > -5) {
      setLocalError(t('settings.errLufs'));
      return;
    }
    if (!Number.isFinite(peak) || peak < -6 || peak > 0) {
      setLocalError(t('settings.errPeak'));
      return;
    }
    setLocalError(null);
    setSaving(true);
    setSaved(false);
    const ok = await onSave({
      title: title.trim() || project.title,
      description,
      tags: parseList(tags),
      mode,
      language_hint: languageHint,
      default_clean_action: defaultCleanAction,
      tts_provider: provider,
      target_lufs: lufs,
      max_true_peak: peak,
    });
    setSaving(false);
    setSaved(ok);
    if (ok) window.setTimeout(() => setSaved(false), 2500);
  };

  const remove = async () => {
    if (!window.confirm(t('settings.confirmDelete', { name: project.title }))) return;
    await onDelete();
  };

  return (
    <div className="settings-panel">
      <section className="card">
        <div className="card-head">
          <h2>{t('settings.heading')}</h2>
        </div>
        <label className="field">
          <span className="field-label">{t('upload.title')}</span>
          <input type="text" value={title} maxLength={160} onChange={(e) => setTitle(e.target.value)} />
        </label>
        <label className="field">
          <span className="field-label">{t('settings.description')}</span>
          <textarea rows={3} value={description} onChange={(e) => setDescription(e.target.value)} />
        </label>
        <label className="field">
          <span className="field-label">{t('settings.tags')}</span>
          <input type="text" value={tags} onChange={(e) => setTags(e.target.value)} placeholder={t('settings.tagsPlaceholder')} />
        </label>
        <div className="form-grid two">
          <label className="field">
            <span className="field-label">{t('upload.workflowMode')}</span>
            <select value={mode} onChange={(e) => setMode(e.target.value as Project['mode'])}>
              <option value="annotate">{t('settings.modeAnnotate')}</option>
              <option value="dub">{t('upload.modeDub')}</option>
              <option value="clean">{t('settings.modeClean')}</option>
            </select>
          </label>
          <label className="field">
            <span className="field-label">{t('upload.languageHint')}</span>
            <select value={languageHint} onChange={(e) => setLanguageHint(e.target.value as Project['language_hint'])}>
              <option value="auto">{t('settings.langAuto')}</option>
              <option value="ru">{t('lang.russian')}</option>
              <option value="en">{t('lang.english')}</option>
            </select>
          </label>
          <label className="field">
            <span className="field-label">{t('settings.defaultCleanAction')}</span>
            <select
              value={defaultCleanAction}
              onChange={(e) => setDefaultCleanAction(e.target.value as Project['default_clean_action'])}
            >
              <option value="bleep">{t('action.bleep')}</option>
              <option value="mute">{t('action.mute')}</option>
              <option value="substitute">{t('action.substitute')}</option>
            </select>
          </label>
          <label className="field">
            <span className="field-label">{t('settings.speechProvider')}</span>
            <select value={provider} onChange={(e) => setProvider(e.target.value as Project['tts_provider'])}>
              <option value="auto">{t('settings.providerAuto')}</option>
              <option value="sapi">{t('settings.providerSapi')}</option>
              <option value="edge">{t('settings.providerEdge')}</option>
              <option value="placeholder">{t('settings.providerPlaceholder')}</option>
            </select>
          </label>
          <label className="field">
            <span className="field-label">{t('settings.targetLufs')}</span>
            <input type="number" step="0.5" min="-30" max="-5" value={targetLufs} onChange={(e) => setTargetLufs(e.target.value)} />
          </label>
          <label className="field">
            <span className="field-label">{t('settings.maxTruePeak')}</span>
            <input type="number" step="0.5" min="-6" max="0" value={maxTruePeak} onChange={(e) => setMaxTruePeak(e.target.value)} />
          </label>
        </div>
        {localError && <div className="inline-error">{localError}</div>}
        <div className="form-actions">
          <button type="button" className="btn primary" disabled={saving} onClick={save}>
            {saving ? t('common.saving') : t('settings.save')}
          </button>
          {saved && <span className="text-pass small-text">{t('settings.saved')}</span>}
        </div>
        <p className="hint">
          {t('settings.source', {
            filename: project.source_filename, codec: project.media?.video_codec ?? '—',
            width: project.media?.width ?? '?', height: project.media?.height ?? '?',
            fps: project.media?.fps?.toFixed(2) ?? '—', acodec: project.media?.audio_codec ?? '—',
            rate: project.media?.sample_rate ?? '—', channels: project.media?.channels ?? '—',
          })}
        </p>
      </section>

      <section className="card danger-card">
        <div className="card-head">
          <h2>{t('settings.dangerHeading')}</h2>
        </div>
        <p className="hint">{t('settings.dangerHint')}</p>
        <button type="button" className="btn danger" onClick={remove}>
          {t('settings.deleteProject')}
        </button>
      </section>
    </div>
  );
}
