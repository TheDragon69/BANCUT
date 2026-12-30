import { fitStatusLabel, localizeMessage, useI18n, type TFunction, actionLabel } from '../i18n';
import { useEffect, useMemo, useRef, useState } from 'react';
import type { CleanAction, Project, Slot, SlotAction, Voice } from '../types';
import { CLEAN_ACTIONS, SLOT_ACTIONS, fmtClock } from '../util';

interface Props {
  project: Project;
  voices: Voice[];
  selectedSlotId: string | null;
  getCurrentTime: () => number;
  onSelectSlot: (slotId: string | null) => void;
  onPatchSlot: (slotId: string, patch: Record<string, unknown>) => Promise<boolean>;
  onAddSlot: (body: Record<string, unknown>) => Promise<boolean>;
  onDeleteSlot: (slotId: string) => Promise<boolean>;
  onSeek: (time: number) => void;
}

type Filter = 'all' | 'review' | 'edited' | 'clean' | 'manual';

function voiceOptionLabel(t: TFunction, v: Voice): string {
  const bits: string[] = [v.provider];
  if (!v.available) bits.push(t('voices.unavailable'));
  if (v.requires_consent) bits.push(v.consent_valid ? t('voices.consentOk') : t('voices.consentRequired'));
  return `${v.display_name} · ${bits.join(' · ')}`;
}

function SlotCard({
  slot,
  voices,
  selected,
  onSelect,
  onSeek,
  onPatch,
  onDelete,
}: {
  slot: Slot;
  voices: Voice[];
  selected: boolean;
  onSelect: () => void;
  onSeek: (t: number) => void;
  onPatch: (patch: Record<string, unknown>) => Promise<boolean>;
  onDelete: () => void;
}) {
  const { t } = useI18n();
  const [cleanDraft, setCleanDraft] = useState(slot.clean_text);
  const [dubDraft, setDubDraft] = useState(slot.dub_text);
  const [notesDraft, setNotesDraft] = useState(slot.notes);
  const [startDraft, setStartDraft] = useState(String(slot.start));
  const [endDraft, setEndDraft] = useState(String(slot.end));
  const [timingError, setTimingError] = useState<string | null>(null);
  const cardRef = useRef<HTMLDivElement>(null);

  useEffect(() => setCleanDraft(slot.clean_text), [slot.clean_text, slot.id]);
  useEffect(() => setDubDraft(slot.dub_text), [slot.dub_text, slot.id]);
  useEffect(() => setNotesDraft(slot.notes), [slot.notes, slot.id]);
  useEffect(() => {
    setStartDraft(String(slot.start));
    setEndDraft(String(slot.end));
    setTimingError(null);
  }, [slot.start, slot.end, slot.id]);

  useEffect(() => {
    if (selected) cardRef.current?.scrollIntoView({ block: 'nearest', behavior: 'smooth' });
  }, [selected]);

  const apply = (patch: Record<string, unknown>) => {
    void onPatch(patch);
  };

  const needsDub = slot.action === 'dub' || slot.action === 'insert';
  const needsSub = slot.action === 'substitute' || (!slot.manual && slot.clean_action === 'substitute');
  const showCandidates = needsDub || needsSub;
  const cleanDirty = cleanDraft.trim() !== slot.clean_text;
  const dubDirty = dubDraft.trim() !== slot.dub_text;
  const notesDirty = notesDraft.trim() !== slot.notes;
  const voiceChoices = voices.filter((v) => v.language === slot.language || v.id === slot.voice_id);

  const applyCandidate = (text: string) => {
    if (needsDub) {
      setDubDraft(text);
      apply({ dub_text: text });
    } else {
      setCleanDraft(text);
      apply({ clean_text: text });
    }
  };

  const submitTiming = () => {
    const start = Number.parseFloat(startDraft);
    const end = Number.parseFloat(endDraft);
    if (!Number.isFinite(start) || !Number.isFinite(end)) {
      setTimingError(t('slots.timingNumeric'));
      return;
    }
    if (end <= start + 0.02) {
      setTimingError(t('slots.timingMin'));
      return;
    }
    setTimingError(null);
    apply({ start: Number(start.toFixed(3)), end: Number(end.toFixed(3)) });
  };

  const timingDirty =
    Number.parseFloat(startDraft) !== slot.start || Number.parseFloat(endDraft) !== slot.end;
  const needsReview = !slot.approved || slot.confidence < 0.6;

  return (
    <div
      ref={cardRef}
      id={`slot-${slot.id}`}
      className={`slot-card action-${slot.action} ${selected ? 'is-selected' : ''} ${needsReview ? 'needs-review' : ''}`}
      onClick={onSelect}
    >
      <div className="slot-top">
        <button
          type="button"
          className="slot-time"
          title={t('slots.jumpTitle')}
          onClick={(e) => {
            e.stopPropagation();
            onSeek(slot.start);
          }}
        >
          ▶ {fmtClock(slot.start)} – {fmtClock(slot.end)}
        </button>
        <span className="pill subtle" title={t('slots.durationTitle')}>
          {(slot.end - slot.start).toFixed(2)}s
        </span>
        <span className={`pill lang-${slot.language}`}>{slot.language.toUpperCase()}</span>
        <span className={`pill sev-${slot.severity}`} title={t('slots.severityTitle')}>
          {t('slots.sev', { n: slot.severity })}
        </span>
        <span className="pill subtle" title={t('slots.confidenceTitle')}>
          {Math.round(slot.confidence * 100)}%
        </span>
        {slot.speaker && <span className="pill subtle">{slot.speaker}</span>}
        {slot.manual && <span className="pill manual">{t('slots.manual')}</span>}
        {!slot.manual && slot.source && <span className="pill subtle">{slot.source}</span>}
        {slot.confidence < 0.6 && <span className="pill warn">{t('slots.verify')}</span>}
        {slot.approved && <span className="pill pass">{t('slots.reviewed')}</span>}
        <span className="spacer" />
        <label className="check" onClick={(e) => e.stopPropagation()}>
          <input
            type="checkbox"
            checked={slot.approved}
            onChange={(e) => apply({ approved: e.target.checked })}
          />
          {t('slots.reviewedCheck')}
        </label>
      </div>

      <div className="slot-text">
        <div className="slot-quote">{slot.text || '—'}</div>
        {slot.context && slot.context !== slot.text && <div className="slot-context">“{slot.context}”</div>}
      </div>

      <div className="slot-grid">
        <div className="field">
          <span className="field-label">{t('slots.editedAction')}</span>
          <div className="segmented" role="group" aria-label={t('slots.editedAction')}>
            {SLOT_ACTIONS.map((a) => (
              <button
                key={a}
                type="button"
                className={`seg action-${a} ${slot.action === a ? 'active' : ''}`}
                aria-pressed={slot.action === a}
                onClick={(e) => {
                  e.stopPropagation();
                  apply({ action: a as SlotAction });
                }}
              >
                {actionLabel(t, a)}
              </button>
            ))}
          </div>
        </div>
        {!slot.manual && (
          <div className="field">
            <span className="field-label">{t('slots.cleanAction')}</span>
            <div className="segmented" role="group" aria-label={t('slots.cleanAction')}>
              {CLEAN_ACTIONS.map((a) => (
                <button
                  key={a}
                  type="button"
                  className={`seg action-${a} ${slot.clean_action === a ? 'active' : ''}`}
                  aria-pressed={slot.clean_action === a}
                  onClick={(e) => {
                    e.stopPropagation();
                    apply({ clean_action: a as CleanAction });
                  }}
                >
                  {actionLabel(t, a)}
                </button>
              ))}
            </div>
          </div>
        )}
      </div>

      {needsDub && (
        <div className="field">
          <label className="field-label" htmlFor={`dub-${slot.id}`}>
            {t('slots.phraseToSynthesize', { mode: slot.action === 'insert' ? t('slots.phraseInserted') : t('slots.phraseReplaces') })}
          </label>
          <div className="input-row" onClick={(e) => e.stopPropagation()}>
            <input
              id={`dub-${slot.id}`}
              type="text"
              value={dubDraft}
              placeholder={t('slots.phrasePlaceholder')}
              onChange={(e) => setDubDraft(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === 'Enter' && dubDirty) apply({ dub_text: dubDraft });
              }}
            />
            <button type="button" className="btn small" disabled={!dubDirty} onClick={() => apply({ dub_text: dubDraft })}>
              {t('common.apply')}
            </button>
          </div>
        </div>
      )}

      {needsSub && (
        <div className="field">
          <label className="field-label" htmlFor={`clean-${slot.id}`}>
            {t('slots.substitutionLabel')}
          </label>
          <div className="input-row" onClick={(e) => e.stopPropagation()}>
            <input
              id={`clean-${slot.id}`}
              type="text"
              value={cleanDraft}
              placeholder={t('slots.substitutionPlaceholder')}
              onChange={(e) => setCleanDraft(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === 'Enter' && cleanDirty) apply({ clean_text: cleanDraft });
              }}
            />
            <button type="button" className="btn small" disabled={!cleanDirty} onClick={() => apply({ clean_text: cleanDraft })}>
              {t('common.apply')}
            </button>
          </div>
        </div>
      )}

      {showCandidates && slot.candidates.length > 0 && (
        <div className="candidates" onClick={(e) => e.stopPropagation()}>
          <span className="field-label">
            {t('slots.suggestions', { lang: slot.language.toUpperCase(), seconds: (slot.end - slot.start).toFixed(2), sev: slot.severity })}
          </span>
          <div className="chip-row">
            {slot.candidates.map((cand) => (
              <button
                key={cand.text}
                type="button"
                className="chip candidate"
                title={t('slots.candidateTitle', { intensity: cand.intensity, register: cand.register, tags: cand.tags.join(', '), duration: cand.est_duration })}
                onClick={() => applyCandidate(cand.text)}
              >
                <span>{cand.text}</span>
                <em>
                  {t('slots.candidateMeta', { syllables: cand.syllables, fit: Math.round(cand.fit_score * 100) })}
                </em>
              </button>
            ))}
          </div>
        </div>
      )}

      <div className="slot-controls" onClick={(e) => e.stopPropagation()}>
        <div className="field">
          <label className="field-label" htmlFor={`voice-${slot.id}`}>
            {t('slots.voice')}
          </label>
          <select
            id={`voice-${slot.id}`}
            value={slot.voice_id ?? ''}
            onChange={(e) => apply({ voice_id: e.target.value || null })}
          >
            <option value="">{t('slots.autoVoice', { lang: slot.language.toUpperCase() })}</option>
            {voiceChoices.map((v) => (
              <option key={v.id} value={v.id}>
                {voiceOptionLabel(t, v)}
              </option>
            ))}
          </select>
        </div>
        {slot.manual && (
          <div className="field">
            <span className="field-label">{t('slots.timingSeconds')}</span>
            <div className="input-row timing-row">
              <input
                type="number"
                step="0.05"
                min="0"
                value={startDraft}
                aria-label={t('slots.slotStartAria')}
                onChange={(e) => setStartDraft(e.target.value)}
              />
              <span className="muted">→</span>
              <input
                type="number"
                step="0.05"
                min="0"
                value={endDraft}
                aria-label={t('slots.slotEndAria')}
                onChange={(e) => setEndDraft(e.target.value)}
              />
              <button type="button" className="btn small" disabled={!timingDirty} onClick={submitTiming}>
                {t('common.update')}
              </button>
            </div>
            {timingError && <span className="field-error">{timingError}</span>}
          </div>
        )}
      </div>

      {slot.manual && (
        <div className="field" onClick={(e) => e.stopPropagation()}>
          <label className="field-label" htmlFor={`notes-${slot.id}`}>
            {t('slots.reviewerNotes')}
          </label>
          <div className="input-row">
            <input
              id={`notes-${slot.id}`}
              type="text"
              value={notesDraft}
              maxLength={500}
              placeholder={t('slots.notesPlaceholder')}
              onChange={(e) => setNotesDraft(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === 'Enter' && notesDirty) apply({ notes: notesDraft });
              }}
            />
            <button type="button" className="btn small" disabled={!notesDirty} onClick={() => apply({ notes: notesDraft })}>
              {t('common.apply')}
            </button>
            <button type="button" className="btn small danger" onClick={onDelete} title={t('slots.deleteTitle')}>
              {t('common.delete')}
            </button>
          </div>
        </div>
      )}
      {!slot.manual && slot.notes && <div className="slot-note">{t('slots.note', { note: slot.notes })}</div>}

      {slot.fit && (
        <div className="fit-row">
          <span className={`pill fit-${slot.fit.status}`}>{t('slots.fitStatus', { status: fitStatusLabel(t, slot.fit.status) })}</span>
          <span>
            {t('slots.fitNatural', { natural: slot.fit.natural_duration.toFixed(2), slot: slot.fit.slot_duration.toFixed(2) })}
          </span>
          <span>{t('slots.fitTempo', { tempo: slot.fit.tempo.toFixed(2) })}</span>
          <span>
            {slot.fit.provider} · {slot.fit.voice_id}
          </span>
          <span>
            {slot.fit.first_candidate_fit
              ? t('slots.fitFirstTake')
              : t('slots.fitAtRate', { rate: `${slot.fit.chosen_rate_pct > 0 ? '+' : ''}${slot.fit.chosen_rate_pct}%` })}
          </span>
          {slot.fit.cache_hits > 0 && <span>{t('slots.fitCacheHits', { count: slot.fit.cache_hits })}</span>}
          {slot.fit.status === 'too_long' && slot.fit.overflow > 0 && (
            <span className="text-warn">{t('slots.fitOverflow', { overflow: slot.fit.overflow.toFixed(2) })}</span>
          )}
        </div>
      )}
    </div>
  );
}

function AddSlotForm({
  project,
  voices,
  getCurrentTime,
  onAdd,
  onCancel,
}: {
  project: Project;
  voices: Voice[];
  getCurrentTime: () => number;
  onAdd: (body: Record<string, unknown>) => Promise<boolean>;
  onCancel: () => void;
}) {
  const { t } = useI18n();
  const duration = project.media?.duration ?? 0;
  const now = getCurrentTime();
  const defaultStart = Number((now > 0 ? now : 0).toFixed(2));
  const defaultLang = project.language_hint === 'ru' ? 'ru' : 'en';
  const [start, setStart] = useState(String(defaultStart));
  const [end, setEnd] = useState(String(Math.min(duration || defaultStart + 1.2, Number((defaultStart + 1.2).toFixed(2)))));
  const [language, setLanguage] = useState<'ru' | 'en'>(defaultLang);
  const [action, setAction] = useState<SlotAction>('insert');
  const [cleanAction, setCleanAction] = useState<CleanAction>('keep');
  const [dubText, setDubText] = useState('');
  const [cleanText, setCleanText] = useState('');
  const [sourceText, setSourceText] = useState('');
  const [context, setContext] = useState('');
  const [speaker, setSpeaker] = useState('');
  const [severity, setSeverity] = useState(2);
  const [voiceId, setVoiceId] = useState('');
  const [notes, setNotes] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);

  const submit = async () => {
    const s = Number.parseFloat(start);
    const e = Number.parseFloat(end);
    if (!Number.isFinite(s) || !Number.isFinite(e)) return setError(t('slots.errNumbers'));
    if (e <= s + 0.02) return setError(t('slots.timingMin'));
    if (s < 0) return setError(t('slots.errNegative'));
    if (duration && e > duration + 0.05) return setError(t('slots.errInsideClip', { duration: duration.toFixed(2) }));
    if ((action === 'dub' || action === 'insert') && !dubText.trim()) {
      return setError(t('slots.errPhraseRequired'));
    }
    if (action === 'substitute' && !cleanText.trim()) {
      return setError(t('slots.errSubstituteRequired'));
    }
    setSaving(true);
    setError(null);
    const body: Record<string, unknown> = {
      start: Number(s.toFixed(3)),
      end: Number(e.toFixed(3)),
      text: sourceText.trim(),
      context: context.trim(),
      language,
      severity,
      action,
      clean_action: action === 'substitute' ? 'substitute' : cleanAction,
      clean_text: cleanText.trim(),
      dub_text: dubText.trim(),
      voice_id: voiceId || null,
      notes: notes.trim(),
      speaker: speaker.trim() || null,
    };
    const ok = await onAdd(body);
    setSaving(false);
    if (ok) onCancel();
  };

  const voicesForLang = voices.filter((v) => v.language === language);

  return (
    <div className="add-slot-form">
      <div className="card-head compact">
        <strong>{t('slots.addSpanHeading')}</strong>
        <span className="muted">{t('slots.addSpanSubtitle')}</span>
      </div>
      <div className="form-grid three">
        <label className="field">
          <span className="field-label">{t('slots.startS')}</span>
          <input type="number" step="0.05" min="0" value={start} onChange={(e) => setStart(e.target.value)} />
        </label>
        <label className="field">
          <span className="field-label">{t('slots.endS')}</span>
          <input type="number" step="0.05" min="0" value={end} onChange={(e) => setEnd(e.target.value)} />
        </label>
        <label className="field">
          <span className="field-label">{t('voices.language')}</span>
          <select value={language} onChange={(e) => setLanguage(e.target.value as 'ru' | 'en')}>
            <option value="en">{t('lang.english')}</option>
            <option value="ru">{t('lang.russian')}</option>
          </select>
        </label>
        <label className="field">
          <span className="field-label">{t('slots.editedActionShort')}</span>
          <select
            value={action}
            onChange={(e) => {
              const next = e.target.value as SlotAction;
              setAction(next);
              if (next === 'substitute') setCleanAction('substitute');
              else if (cleanAction === 'substitute') setCleanAction('keep');
            }}
          >
            {(['insert', 'dub', 'substitute', 'mute', 'bleep'] as SlotAction[]).map((a) => (
              <option key={a} value={a}>
                {actionLabel(t, a)}
              </option>
            ))}
          </select>
        </label>
        <label className="field">
          <span className="field-label">{t('slots.cleanActionShort')}</span>
          <select value={cleanAction} onChange={(e) => setCleanAction(e.target.value as CleanAction)}>
            {CLEAN_ACTIONS.map((a) => (
              <option key={a} value={a}>
                {actionLabel(t, a)}
              </option>
            ))}
          </select>
        </label>
        <label className="field">
          <span className="field-label">{t('slots.severityIntensity')}</span>
          <select value={severity} onChange={(e) => setSeverity(Number(e.target.value))}>
            <option value={1}>{t('slots.sev1')}</option>
            <option value={2}>{t('slots.sev2')}</option>
            <option value={3}>{t('slots.sev3')}</option>
            <option value={4}>{t('slots.sev4')}</option>
          </select>
        </label>
      </div>
      {action === 'substitute' && cleanAction !== 'substitute' && (
        <p className="hint">{t('slots.substituteHint')}</p>
      )}
      {(action === 'dub' || action === 'insert') && (
        <label className="field">
          <span className="field-label">{t('slots.phraseToSynthesizeShort')}</span>
          <input type="text" value={dubText} onChange={(e) => setDubText(e.target.value)} placeholder={t('slots.phraseInputPlaceholder')} />
        </label>
      )}
      {(action === 'substitute' || cleanAction === 'substitute') && (
        <label className="field">
          <span className="field-label">{t('slots.cleanWording')}</span>
          <input type="text" value={cleanText} onChange={(e) => setCleanText(e.target.value)} placeholder={t('slots.cleanWordingPlaceholder')} />
        </label>
      )}
      <div className="form-grid three">
        <label className="field">
          <span className="field-label">{t('slots.sourceWords')}</span>
          <input type="text" value={sourceText} onChange={(e) => setSourceText(e.target.value)} placeholder={t('slots.sourceWordsPlaceholder')} />
        </label>
        <label className="field">
          <span className="field-label">{t('slots.context')}</span>
          <input type="text" value={context} onChange={(e) => setContext(e.target.value)} placeholder={t('slots.contextPlaceholder')} />
        </label>
        <label className="field">
          <span className="field-label">{t('slots.speaker')}</span>
          <input type="text" value={speaker} onChange={(e) => setSpeaker(e.target.value)} placeholder={t('slots.speakerPlaceholder')} />
        </label>
      </div>
      <div className="form-grid three">
        <label className="field">
          <span className="field-label">{t('slots.voice')}</span>
          <select value={voiceId} onChange={(e) => setVoiceId(e.target.value)}>
            <option value="">{t('slots.autoVoice', { lang: language.toUpperCase() })}</option>
            {voicesForLang.map((v) => (
              <option key={v.id} value={v.id}>
                {voiceOptionLabel(t, v)}
              </option>
            ))}
          </select>
        </label>
        <label className="field span-2">
          <span className="field-label">{t('slots.notesOptional')}</span>
          <input type="text" value={notes} onChange={(e) => setNotes(e.target.value)} maxLength={500} placeholder={t('slots.notesWhyPlaceholder')} />
        </label>
      </div>
      {error && <div className="inline-error">{error}</div>}
      <div className="form-actions">
        <button type="button" className="btn primary" disabled={saving} onClick={submit}>
          {saving ? t('common.adding') : t('slots.addSpan')}
        </button>
        <button type="button" className="btn ghost" onClick={onCancel}>
          {t('common.cancel')}
        </button>
      </div>
    </div>
  );
}

export default function SlotsPanel({
  project,
  voices,
  selectedSlotId,
  getCurrentTime,
  onSelectSlot,
  onPatchSlot,
  onAddSlot,
  onDeleteSlot,
  onSeek,
}: Props) {
  const { t } = useI18n();
  const [filter, setFilter] = useState<Filter>('all');
  const [query, setQuery] = useState('');
  const [adding, setAdding] = useState(false);

  const slots = useMemo(() => [...project.slots].sort((a, b) => a.start - b.start), [project.slots]);
  const counts = useMemo(
    () => ({
      all: slots.length,
      review: slots.filter((s) => !s.approved || s.confidence < 0.6).length,
      edited: slots.filter((s) => s.action !== 'keep').length,
      clean: slots.filter((s) => !s.manual && s.clean_action !== 'keep').length,
      manual: slots.filter((s) => s.manual).length,
    }),
    [slots],
  );

  const visible = slots.filter((slot) => {
    if (filter === 'review' && !(!slot.approved || slot.confidence < 0.6)) return false;
    if (filter === 'edited' && slot.action === 'keep') return false;
    if (filter === 'clean' && (slot.manual || slot.clean_action === 'keep')) return false;
    if (filter === 'manual' && !slot.manual) return false;
    if (query.trim()) {
      const hay = `${slot.text} ${slot.context} ${slot.clean_text} ${slot.dub_text} ${slot.notes} ${slot.id}`.toLowerCase();
      if (!hay.includes(query.trim().toLowerCase())) return false;
    }
    return true;
  });

  const filters: Array<[Filter, string]> = [
    ['all', t('slots.filterAll')],
    ['review', t('slots.filterReview')],
    ['edited', t('slots.filterEdited')],
    ['clean', t('slots.filterClean')],
    ['manual', t('slots.filterManual')],
  ];

  return (
    <div className="slots-panel">
      <div className="slots-toolbar">
        <div className="chip-row">
          {filters.map(([key, label]) => (
            <button
              key={key}
              type="button"
              className={`chip filter ${filter === key ? 'active' : ''}`}
              onClick={() => setFilter(key)}
            >
              {label} <span className="count">{counts[key]}</span>
            </button>
          ))}
        </div>
        <div className="toolbar-right">
          <input
            type="search"
            className="search"
            placeholder={t('slots.searchPlaceholder')}
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            aria-label={t('slots.searchAria')}
          />
          <button type="button" className="btn primary small" onClick={() => setAdding((v) => !v)}>
            {adding ? t('common.close') : t('slots.addManual')}
          </button>
        </div>
      </div>

      {adding && (
        <AddSlotForm
          project={project}
          voices={voices}
          getCurrentTime={getCurrentTime}
          onAdd={onAddSlot}
          onCancel={() => setAdding(false)}
        />
      )}

      {project.warnings.length > 0 && (
        <div className="notice warn">
          {project.warnings.map((w) => (
            <div key={w}>{localizeMessage(t, w)}</div>
          ))}
        </div>
      )}

      {slots.length === 0 && project.status !== 'analyzing' && (
        <div className="empty-state">
          <h3>{t('slots.emptyTitle')}</h3>
          <p>
            {t('slots.emptyText')}
          </p>
        </div>
      )}

      {slots.length > 0 && visible.length === 0 && <div className="empty-state small">{t('slots.noMatch')}</div>}

      <div className="slot-list">
        {visible.map((slot) => (
          <SlotCard
            key={slot.id}
            slot={slot}
            voices={voices}
            selected={slot.id === selectedSlotId}
            onSelect={() => onSelectSlot(slot.id)}
            onSeek={onSeek}
            onPatch={(patch) => onPatchSlot(slot.id, patch)}
            onDelete={() => {
              void onDeleteSlot(slot.id);
            }}
          />
        ))}
      </div>
    </div>
  );
}
