import { currentLang, translate } from './i18n';
import type {
  CaptionsPreview,
  Consent,
  Container,
  Health,
  Job,
  Language,
  Project,
  ProjectSummary,
  Quality,
  RenderRecord,
  Transcript,
  Variant,
  Voice,
  Phrasebank,
  CacheStats,
} from './types';

export class ApiError extends Error {
  status: number;
  details: string[];

  constructor(status: number, message: string, details: string[] = []) {
    super(message);
    this.status = status;
    this.details = details;
  }
}

function extractDetail(body: unknown): { message: string; details: string[] } {
  const detail = (body as { detail?: unknown } | null)?.detail;
  if (typeof detail === 'string') return { message: detail, details: [] };
  if (Array.isArray(detail)) {
    // FastAPI validation errors
    const lines = detail.map((item) => {
      if (item && typeof item === 'object') {
        const rec = item as { loc?: unknown[]; msg?: string };
        const loc = Array.isArray(rec.loc) ? rec.loc.filter((p) => p !== 'body').join('.') : '';
        return loc ? `${loc}: ${rec.msg ?? translate(currentLang(), 'api.invalidValue')}` : rec.msg ?? translate(currentLang(), 'api.invalidValue');
      }
      return String(item);
    });
    return { message: lines[0] ?? translate(currentLang(), 'api.validationError'), details: lines };
  }
  if (detail && typeof detail === 'object') {
    const rec = detail as { message?: string; errors?: string[]; blocking?: string[] };
    const details = rec.errors ?? rec.blocking ?? [];
    return { message: rec.message ?? translate(currentLang(), 'api.requestFailed'), details };
  }
  return { message: translate(currentLang(), 'api.requestFailed'), details: [] };
}

async function request<T>(url: string, init?: RequestInit): Promise<T> {
  let res: Response;
  try {
    res = await fetch(url, init);
  } catch (err) {
    throw new ApiError(0, translate(currentLang(), 'api.networkError', { message: err instanceof Error ? err.message : translate(currentLang(), 'api.networkErrorShort') }));
  }
  if (res.status === 204) return undefined as T;
  const text = await res.text();
  let body: unknown = null;
  if (text) {
    try {
      body = JSON.parse(text);
    } catch {
      body = null;
    }
  }
  if (!res.ok) {
    const { message, details } = extractDetail(body);
    throw new ApiError(res.status, message, details);
  }
  return body as T;
}

function json(method: string, payload: unknown): RequestInit {
  return {
    method,
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  };
}

export const api = {
  health: () => request<Health>('/api/health'),
  cacheStats: () => request<CacheStats>('/api/cache/stats'),
  clearTtsCache: () => request<{ removed: number }>('/api/cache/tts', { method: 'DELETE' }),

  listProjects: () => request<ProjectSummary[]>('/api/projects'),
  getProject: (id: string) => request<Project>(`/api/projects/${id}`),
  createProject: (form: FormData) => request<{ project: Project; job: Job }>('/api/projects', { method: 'POST', body: form }),
  patchProject: (id: string, patch: Record<string, unknown>) => request<Project>(`/api/projects/${id}`, json('PATCH', patch)),
  deleteProject: (id: string) => request<void>(`/api/projects/${id}`, { method: 'DELETE' }),
  analyzeProject: (id: string) => request<{ job: Job }>(`/api/projects/${id}/analyze`, { method: 'POST' }),
  uploadTranscript: (id: string, file: File) => {
    const form = new FormData();
    form.append('file', file);
    return request<{ job: Job; cues: number; words: number }>(`/api/projects/${id}/transcript`, { method: 'POST', body: form });
  },
  getTranscript: async (id: string): Promise<Transcript | null> => {
    try {
      return await request<Transcript>(`/api/projects/${id}/transcript`);
    } catch (err) {
      if (err instanceof ApiError && err.status === 404) return null;
      throw err;
    }
  },
  getWaveform: (id: string) => request<number[]>(`/api/projects/${id}/waveform`),

  patchSlot: (projectId: string, slotId: string, patch: Record<string, unknown>) =>
    request<Project>(`/api/projects/${projectId}/slots/${slotId}`, json('PATCH', patch)),
  addSlot: (projectId: string, body: Record<string, unknown>) =>
    request<Project>(`/api/projects/${projectId}/slots`, json('POST', body)),
  deleteSlot: (projectId: string, slotId: string) =>
    request<Project>(`/api/projects/${projectId}/slots/${slotId}`, { method: 'DELETE' }),


  startRender: (projectId: string, body: { variant: Variant; quality: Quality; container: Container | 'auto' }) =>
    request<{ job: Job; render: RenderRecord }>(`/api/projects/${projectId}/render`, json('POST', body)),
  getJob: (jobId: string) => request<Job>(`/api/jobs/${jobId}`),
  listJobs: (projectId: string) => request<Job[]>(`/api/projects/${projectId}/jobs`),
  getRender: (projectId: string, renderId: string) =>
    request<RenderRecord>(`/api/projects/${projectId}/renders/${renderId}`),
  getCaptions: (projectId: string, variant: Variant) =>
    request<CaptionsPreview>(`/api/projects/${projectId}/captions?variant=${variant}`),

  listVoices: () => request<Voice[]>('/api/voices'),
  createVoice: (body: {
    display_name: string;
    provider_voice: string;
    language: Language;
    gender: string;
    style: string;
    description: string;
    requires_consent: boolean;
  }) => request<Voice>('/api/voices', json('POST', body)),
  deleteVoice: (voiceId: string) => request<void>(`/api/voices/${encodeURIComponent(voiceId)}`, { method: 'DELETE' }),
  listConsents: () => request<Consent[]>('/api/consents'),
  addConsent: (
    voiceId: string,
    body: {
      signer: string;
      subject: string;
      scope: string;
      evidence: string;
      signed_at: string | null;
      expires_at: string | null;
      notes: string;
    },
  ) => request<Consent>(`/api/voices/${encodeURIComponent(voiceId)}/consents`, json('POST', body)),
  deleteConsent: (consentId: string) => request<void>(`/api/consents/${consentId}`, { method: 'DELETE' }),

  getPhrasebank: () => request<Phrasebank>('/api/phrasebank'),
};

export function sourceUrl(projectId: string): string {
  return `/api/projects/${projectId}/source`;
}

export function downloadUrl(projectId: string, renderId: string, kind: string): string {
  return `/api/projects/${projectId}/renders/${renderId}/download/${kind}`;
}

export function errorLines(err: unknown): string[] {
  if (err instanceof ApiError) {
    return err.details.length ? [err.message, ...err.details] : [err.message];
  }
  return [err instanceof Error ? err.message : String(err)];
}
