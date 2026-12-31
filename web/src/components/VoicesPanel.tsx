import { genderLabel, voiceQualityLabel, localizeMessage, useI18n } from '../i18n';
import { useCallback, useEffect, useRef, useState } from 'react';
import { api, errorLines } from '../api';
import type { Consent, Phrasebank, Voice } from '../types';

interface Props {
  onChanged?: () => void;
}

const EMPTY_VOICE = {
  display_name: '',
  provider_voice: '',
  language: 'en' as 'en' | 'ru',
  gender: 'female',
  style: 'neutral',
  description: '',
  requires_consent: true,
};

const EMPTY_CONSENT = {
  signer: '',
  subject: '',
  scope: '',
  evidence: '',
  signed_at: new Date().toISOString().slice(0, 10),
  expires_at: '',
  notes: '',
};

export default function VoicesPanel({ onChanged }: Props) {
  const { t } = useI18n();
  const [voices, setVoices] = useState<Voice[]>([]);
  const [consents, setConsents] = useState<Consent[]>([]);
  const [phrasebank, setPhrasebank] = useState<Phrasebank | null>(null);
  const [selectedVoiceId, setSelectedVoiceId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);

  const [voiceForm, setVoiceForm] = useState(EMPTY_VOICE);
  const [voiceSaving, setVoiceSaving] = useState(false);
  const [showVoiceForm, setShowVoiceForm] = useState(false);

  const [consentForm, setConsentForm] = useState(EMPTY_CONSENT);
  const [consentSaving, setConsentSaving] = useState(false);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const [v, c, p] = await Promise.all([api.listVoices(), api.listConsents(), api.getPhrasebank()]);
      setVoices(v);
      setConsents(c);
      setPhrasebank(p);
      setError(null);
    } catch (err) {
      setError(errorLines(err).join(' · '));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  const changed = async () => {
    await load();
    onChanged?.();
  };

  const submitVoice = async () => {
    if (!voiceForm.display_name.trim() || !voiceForm.provider_voice.trim()) {
      setError(t('voices.errVoiceRequired'));
      return;
    }
    setVoiceSaving(true);
    setError(null);
    try {
      const created = await api.createVoice({
        ...voiceForm,
        display_name: voiceForm.display_name.trim(),
        provider_voice: voiceForm.provider_voice.trim(),
        description: voiceForm.description.trim(),
      });
      setVoiceForm(EMPTY_VOICE);
      setShowVoiceForm(false);
      setSelectedVoiceId(created.id);
      await changed();
    } catch (err) {
      setError(errorLines(err).join(' · '));
    } finally {
      setVoiceSaving(false);
    }
  };

  const removeVoice = async (voice: Voice) => {
    if (!window.confirm(t('voices.confirmDeleteVoice', { name: voice.display_name }))) return;
    try {
      await api.deleteVoice(voice.id);
      if (selectedVoiceId === voice.id) setSelectedVoiceId(null);
      await changed();
    } catch (err) {
      setError(errorLines(err).join(' · '));
    }
  };

  const submitConsent = async () => {
    if (!selectedVoiceId) return;
    if (!consentForm.signer.trim() || !consentForm.subject.trim() || !consentForm.scope.trim()) {
      setError(t('voices.errConsentRequired'));
      return;
    }
    setConsentSaving(true);
    setError(null);
    try {
      await api.addConsent(selectedVoiceId, {
        signer: consentForm.signer.trim(),
        subject: consentForm.subject.trim(),
        scope: consentForm.scope.trim(),
        evidence: consentForm.evidence.trim(),
        signed_at: consentForm.signed_at || null,
        expires_at: consentForm.expires_at || null,
        notes: consentForm.notes.trim(),
      });
      setConsentForm(EMPTY_CONSENT);
      await changed();
    } catch (err) {
      setError(errorLines(err).join(' · '));
    } finally {
      setConsentSaving(false);
    }
  };

  const removeConsent = async (consent: Consent) => {
    if (!window.confirm(t('voices.confirmDeleteConsent'))) return;
    try {
      await api.deleteConsent(consent.id);
      await changed();
    } catch (err) {
      setError(errorLines(err).join(' · '));
    }
  };

  const selectedVoice = voices.find((v) => v.id === selectedVoiceId) ?? null;
  const consentPanel = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (selectedVoiceId) {
      consentPanel.current?.focus({ preventScroll: true });
      consentPanel.current?.scrollIntoView({ block: 'nearest' });
    }
  }, [selectedVoiceId]);
  const selectedConsents = consents.filter((c) => c.voice_id === selectedVoiceId);

  return (
    <div className="voices-panel">
      {error && <div className="inline-error">{error}</div>}

      <div className="card-head">
        <h2>{t('voices.catalog')}</h2>
        <div className="input-row" style={{ marginTop: 0 }}>
          <button type="button" className="btn small ghost" onClick={() => void load()} disabled={loading}>
            {t('common.refresh')}
          </button>
          <button type="button" className="btn small primary" aria-expanded={showVoiceForm} onClick={() => setShowVoiceForm((v) => !v)}>
            {showVoiceForm ? t('common.close') : t('voices.addCustom')}
          </button>
        </div>
      </div>

      {showVoiceForm && (
        <div className="add-slot-form">
          <div className="form-grid two">
            <label className="field">
              <span className="field-label">{t('voices.displayName')}</span>
              <input
                type="text"
                value={voiceForm.display_name}
                maxLength={80}
                placeholder={t('voices.displayNamePlaceholder')}
                onChange={(e) => setVoiceForm({ ...voiceForm, display_name: e.target.value })}
              />
            </label>
            <label className="field">
              <span className="field-label">{t('voices.providerVoice')}</span>
              <input
                type="text"
                value={voiceForm.provider_voice}
                maxLength={160}
                placeholder="sapi:Microsoft Irina Desktop / edge:ru-RU-DmitryNeural"
                onChange={(e) => setVoiceForm({ ...voiceForm, provider_voice: e.target.value })}
              />
            </label>
            <label className="field">
              <span className="field-label">{t('voices.language')}</span>
              <select
                value={voiceForm.language}
                onChange={(e) => setVoiceForm({ ...voiceForm, language: e.target.value as 'en' | 'ru' })}
              >
                <option value="en">{t('lang.english')}</option>
                <option value="ru">{t('lang.russian')}</option>
              </select>
            </label>
            <label className="field">
              <span className="field-label">{t('voices.gender')}</span>
              <select value={voiceForm.gender} onChange={(e) => setVoiceForm({ ...voiceForm, gender: e.target.value })}>
                <option value="female">{t('gender.female')}</option>
                <option value="male">{t('gender.male')}</option>
                <option value="neutral">{t('gender.neutral')}</option>
              </select>
            </label>
            <label className="field">
              <span className="field-label">{t('voices.style')}</span>
              <input type="text" value={voiceForm.style} onChange={(e) => setVoiceForm({ ...voiceForm, style: e.target.value })} />
            </label>
            <label className="field">
              <span className="field-label">{t('voices.description')}</span>
              <input
                type="text"
                value={voiceForm.description}
                onChange={(e) => setVoiceForm({ ...voiceForm, description: e.target.value })}
              />
            </label>
          </div>
          <label className="check">
            <input
              type="checkbox"
              checked={voiceForm.requires_consent}
              onChange={(e) => setVoiceForm({ ...voiceForm, requires_consent: e.target.checked })}
            />
            {t('voices.requiresConsent')}
          </label>
          <div className="form-actions">
            <button type="button" className="btn primary" disabled={voiceSaving} onClick={submitVoice}>
              {voiceSaving ? t('common.saving') : t('voices.create')}
            </button>
          </div>
          <p className="hint">
            {t('voices.formHint')}
          </p>
        </div>
      )}

      <div className="voice-grid">
        {voices.map((voice) => (
          <div key={voice.id} className={`voice-card ${selectedVoiceId === voice.id ? 'is-selected' : ''}`}>
            <div className="voice-head">
              <strong>{voice.display_name}</strong>
              <span className={`pill ${voice.available ? 'status-pass' : 'status-fail'}`}>
                {voice.available ? t('voices.available') : t('voices.unavailable')}
              </span>
            </div>
            <div className="voice-pills">
              <span className="pill subtle">{voice.provider}</span>
              <span className="pill subtle">{voice.language.toUpperCase()}</span>
              <span className="pill subtle">{genderLabel(t, voice.gender)}</span>
              <span className="pill subtle">{voiceQualityLabel(t, voice.quality)}</span>
              {!voice.builtin && <span className="pill manual">{t('voices.custom')}</span>}
              {voice.requires_consent && (
                <span className={`pill ${voice.consent_valid ? 'status-pass' : 'status-fail'}`}>
                  {voice.consent_valid ? t('voices.consentOk') : t('voices.consentRequired')}
                </span>
              )}
            </div>
            <div className="voice-desc">{voice.builtin ? localizeMessage(t, voice.description) : voice.description}</div>
            <div className="voice-license">{voice.license || voice.provider_voice}</div>
            <div className="voice-actions">
              <button
                type="button"
                className="btn small ghost"
                aria-expanded={selectedVoiceId === voice.id}
                onClick={() => setSelectedVoiceId(selectedVoiceId === voice.id ? null : voice.id)}
              >
                {selectedVoiceId === voice.id ? t('voices.hideConsents') : t('voices.consentsCount', { count: consents.filter((c) => c.voice_id === voice.id).length })}
              </button>
              {!voice.builtin && (
                <button type="button" className="btn small danger" onClick={() => void removeVoice(voice)}>
                  {t('common.delete')}
                </button>
              )}
            </div>
          </div>
        ))}
        {voices.length === 0 && !loading && <div className="empty-state small">{t('voices.empty')}</div>}
      </div>

      {selectedVoice && (
        <div className="card consent-card" tabIndex={-1} ref={consentPanel}>
          <div className="card-head">
            <h2>{t('voices.consentHeading', { name: selectedVoice.display_name })}</h2>
            <span className="muted small-text">{selectedVoice.provider_voice}</span>
          </div>
          {selectedConsents.length === 0 && (
            <div className="empty-state small">{t('voices.noConsents')}</div>
          )}
          {selectedConsents.map((c) => (
            <div key={c.id} className="consent-row">
              <div>
                <strong>{c.signer}</strong> → {c.subject} · <span className="muted">{c.scope}</span>
                <div className="muted small-text">
                  {t('voices.signed', { date: c.signed_at })}
                   · {c.expires_at ? t('voices.expires', { date: c.expires_at }) : t('voices.noExpiry')}
                  {c.evidence ? ` · ${t('voices.evidence', { evidence: c.evidence })}` : ''}
                  {c.notes ? ` · ${c.notes}` : ''}
                </div>
              </div>
              <button type="button" className="btn small danger" onClick={() => void removeConsent(c)}>
                {t('common.delete')}
              </button>
            </div>
          ))}
          <div className="consent-form">
            <div className="form-grid three">
              <label className="field">
                <span className="field-label">{t('voices.signer')}</span>
                <input type="text" value={consentForm.signer} onChange={(e) => setConsentForm({ ...consentForm, signer: e.target.value })} />
              </label>
              <label className="field">
                <span className="field-label">{t('voices.subject')}</span>
                <input type="text" value={consentForm.subject} onChange={(e) => setConsentForm({ ...consentForm, subject: e.target.value })} />
              </label>
              <label className="field">
                <span className="field-label">{t('voices.scope')}</span>
                <input
                  type="text"
                  value={consentForm.scope}
                  placeholder={t('voices.scopePlaceholder')}
                  onChange={(e) => setConsentForm({ ...consentForm, scope: e.target.value })}
                />
              </label>
              <label className="field">
                <span className="field-label">{t('voices.evidenceRef')}</span>
                <input type="text" value={consentForm.evidence} onChange={(e) => setConsentForm({ ...consentForm, evidence: e.target.value })} placeholder={t('voices.evidencePlaceholder')} />
              </label>
              <label className="field">
                <span className="field-label">{t('voices.signedDate')}</span>
                <input type="date" value={consentForm.signed_at} onChange={(e) => setConsentForm({ ...consentForm, signed_at: e.target.value })} />
              </label>
              <label className="field">
                <span className="field-label">{t('voices.expiresOptional')}</span>
                <input type="date" value={consentForm.expires_at} onChange={(e) => setConsentForm({ ...consentForm, expires_at: e.target.value })} />
              </label>
            </div>
            <label className="field">
              <span className="field-label">{t('voices.notes')}</span>
              <input type="text" value={consentForm.notes} onChange={(e) => setConsentForm({ ...consentForm, notes: e.target.value })} />
            </label>
            <div className="form-actions">
              <button type="button" className="btn primary small" disabled={consentSaving} onClick={submitConsent}>
                {consentSaving ? t('common.saving') : t('voices.addConsent')}
              </button>
            </div>
          </div>
        </div>
      )}

      {phrasebank && (
        <div className="phrasebank-card">
          <div className="card-head">
            <h2>{t('voices.phrasebank')}</h2>
            <span className="muted small-text">{localizeMessage(t, phrasebank.review_status)}</span>
          </div>
          {Object.entries(phrasebank.languages).map(([lang, entries]) => (
            <div key={lang} className="phrasebank-lang">
              <h3>{lang.toUpperCase()} · {t('voices.phrases', { count: entries.length })}</h3>
              <div className="chip-row">
                {entries.map((p) => (
                  <span key={p.text} className="chip static" title={t('voices.intensity', { intensity: p.intensity, register: p.register, tags: p.tags.join(', ') })}>
                    {p.text} <em>{t('voices.phraseMeta', { syllables: p.syllables, intensity: p.intensity })}</em>
                  </span>
                ))}
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
