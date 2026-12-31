export type Language = 'ru' | 'en';
export type SlotAction = 'keep' | 'mute' | 'bleep' | 'substitute' | 'dub' | 'insert';
export type CleanAction = 'keep' | 'mute' | 'bleep' | 'substitute';
export type Variant = 'edited' | 'clean' | 'adult';
export type Quality = 'draft' | 'final';
export type Container = 'mp4' | 'mov' | 'webm';
export type VideoEncoder = 'copy' | 'h264_nvenc';
export type Status = 'pass' | 'warn' | 'fail' | 'skipped';

export interface MediaInfo {
  duration: number;
  width: number | null;
  height: number | null;
  fps: number | null;
  video_codec: string | null;
  audio_codec: string | null;
  sample_rate: number | null;
  channels: number | null;
  container: string;
  size_bytes: number;
  has_video: boolean;
  has_audio: boolean;
}

export interface Word {
  word: string;
  start: number;
  end: number;
  cue_id: number | null;
  speaker: string | null;
}

export interface Cue {
  id: number;
  start: number;
  end: number;
  text: string;
  speaker: string | null;
}

export interface Detection {
  id: string;
  start: number;
  end: number;
  text: string;
  lemma: string;
  language: Language;
  severity: number;
  confidence: number;
  category: string;
  source: string;
  cue_id: number | null;
  speaker: string | null;
  reason: string;
  suggested_clean: string;
  needs_review: boolean;
}

export interface PhraseCandidate {
  text: string;
  syllables: number;
  intensity: number;
  register: string;
  est_duration: number;
  fit_score: number;
  tags: string[];
  source: string;
}

export interface FitTake {
  rate_pct: number;
  raw_duration: number;
  tempo: number;
  status: 'natural' | 'fitted' | 'short' | 'too_long';
  penalty: number;
  cache_hit: boolean;
}

export interface FitInfo {
  text: string;
  provider: string;
  voice_id: string;
  slot_duration: number;
  natural_duration: number;
  tempo: number;
  status: 'natural' | 'fitted' | 'short' | 'too_long';
  overflow: number;
  chosen_rate_pct: number;
  first_candidate_fit: boolean;
  cache_hits: number;
  takes: FitTake[];
  audio_file: string;
}

export interface Slot {
  id: string;
  start: number;
  end: number;
  text: string;
  context: string;
  language: Language;
  severity: number;
  confidence: number;
  speaker: string | null;
  detection_ids: string[];
  source: string;
  action: SlotAction;
  clean_action: CleanAction;
  clean_text: string;
  dub_text: string;
  voice_id: string | null;
  approved: boolean;
  notes: string;
  manual: boolean;
  candidates: PhraseCandidate[];
  fit: FitInfo | null;
}

export interface Job {
  id: string;
  project_id: string | null;
  type: string;
  status: 'queued' | 'running' | 'done' | 'failed';
  progress: number;
  message: string;
  result: Record<string, unknown> | null;
  error: string | null;
  created_at: string;
  updated_at: string;
}

export interface QCCheck {
  id: string;
  label: string;
  status: Status;
  detail: string;
  value: number | string | null;
}

export interface QCReport {
  overall: 'pass' | 'warn' | 'fail';
  variant: Variant;
  quality: Quality;
  generated_at: string;
  metrics: Record<string, unknown>;
  checks: QCCheck[];
  spans: Array<Record<string, unknown>>;
  warnings: string[];
}

export interface RenderOutputs {
  video: string | null;
  srt: string | null;
  vtt: string | null;
  stem_original: string | null;
  stem_inserts: string | null;
  mix: string | null;
  qc_json: string | null;
  qc_md: string | null;
}

export interface RenderRecord {
  id: string;
  variant: Variant;
  quality: Quality;
  container: Container;
  video_encoder: VideoEncoder;
  status: 'queued' | 'running' | 'done' | 'failed';
  progress: number;
  message: string;
  error: string | null;
  provider: string | null;
  plan_hash: string | null;
  export_filename: string | null;
  outputs: RenderOutputs;
  qc: QCReport | null;
  created_at: string;
  finished_at: string | null;
  duration_ms: number | null;
}

export interface PreflightItem {
  id: string;
  label: string;
  status: 'pass' | 'warn' | 'fail';
  detail: string;
  variants: Variant[];
}

export interface PreflightVariantState {
  status: 'pass' | 'warn' | 'fail';
  ready: boolean;
  blocking: string[];
  warnings: string[];
}

export interface PreflightReport {
  generated_at: string;
  items: PreflightItem[];
  variants: Record<string, PreflightVariantState>;
}

export interface Project {
  id: string;
  title: string;
  description: string;
  tags: string[];
  mode: 'annotate' | 'dub' | 'clean';
  language_hint: 'auto' | 'ru' | 'en';
  source_filename: string;
  source_path: string;
  media: MediaInfo | null;
  status: 'uploaded' | 'analyzing' | 'review' | 'rendering' | 'rendered' | 'failed';
  detections: Detection[];
  slots: Slot[];
  warnings: string[];
  analysis: Record<string, unknown> | null;
  transcript_filename: string | null;
  default_clean_action: CleanAction;
  tts_provider: 'auto' | 'sapi' | 'edge' | 'placeholder';
  approved: boolean;
  approved_by: string | null;
  approved_at: string | null;
  approval_hash: string | null;
  rights_confirmed: boolean;
  age_restricted: boolean;
  labels: string[];
  target_lufs: number;
  max_true_peak: number;
  renders: RenderRecord[];
  created_at: string;
  updated_at: string;
  // enriched by the API payload
  plan_hash: string;
  approval_valid: boolean;
  preflight: PreflightReport;
  source_url: string | null;
}

export interface ProjectSummary {
  id: string;
  title: string;
  status: string;
  mode: string;
  duration: number;
  detections: number;
  slots: number;
  approved: boolean;
  approval_valid: boolean;
  renders: number;
  has_video: boolean;
  created_at: string;
  updated_at: string;
}

export interface Voice {
  id: string;
  display_name: string;
  provider: 'sapi' | 'edge' | 'placeholder' | 'custom';
  provider_voice: string;
  language: Language;
  gender: 'male' | 'female' | 'neutral';
  style: string;
  description: string;
  requires_consent: boolean;
  builtin: boolean;
  available: boolean;
  quality: 'draft' | 'final' | 'both';
  license: string;
  consent_valid: boolean | null;
}

export interface Consent {
  id: string;
  voice_id: string;
  signer: string;
  subject: string;
  scope: string;
  evidence: string;
  signed_at: string;
  expires_at: string | null;
  notes: string;
  created_at: string;
}

export interface Health {
  status: string;
  version: string;
  python: string;
  ffmpeg: string;
  providers: Record<string, { available: boolean; note?: string; installed_voices?: string[] }>;
  asr: { available: boolean; model: string; note: string };
  pipeline: string[];
  cache: CacheStats;
  voices: Voice[];
}

export interface CacheStats {
  tts_entries: number;
  tts_bytes: number;
  asr_entries: number;
  detect_entries: number;
  audio_entries: number;
  tts_hits: number;
  tts_misses: number;
  tts_synthesized: number;
}

export interface Transcript {
  source: string;
  devices?: string[];
  engine?: string | null;
  model?: string | null;
  language?: string | null;
  cues: Cue[];
  words: Word[];
}

export interface CaptionsPreview {
  variant: Variant;
  srt: string;
  vtt: string;
  cue_count: number;
}

export interface PhrasebankEntry {
  text: string;
  syllables: number;
  intensity: number;
  register: string;
  tags: string[];
}

export interface Phrasebank {
  review_status: string;
  languages: Record<string, PhrasebankEntry[]>;
}
