import { currentLang, translate } from './i18n';
import type {
  CaptionsPreview,
  Container,
  VideoEncoder,
  Health,
  Job,
  Language,
  Project,
  ProjectSummary,
  RenderRecord,
  Transcript,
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
  clearCacheAndProjects: () => request<void>('/api/cache-and-projects', { method: 'DELETE' }),

  listProjects: () => request<ProjectSummary[]>('/api/projects'),
  getProject: (id: string) => request<Project>(`/api/projects/${id}`),
  createProject: (video: File, title: string, languageHint: string, onProgress: (percent: number) => void) => {
    const query = new URLSearchParams({ filename: video.name, title, language_hint: languageHint });
    // Pass the File through directly. XHR exposes upload progress without reading it into JS.
    return new Promise<{ project: Project; job: Job }>((resolve, reject) => {
      const xhr = new XMLHttpRequest();
      xhr.open('POST', `/api/projects/video?${query}`);
      xhr.responseType = 'json';
      xhr.upload.onprogress = event => {
        if (event.lengthComputable && event.total) onProgress(Math.floor(event.loaded / event.total * 100));
      };
      xhr.onerror = xhr.onabort = () => reject(new ApiError(0, translate(currentLang(), 'api.networkErrorShort')));
      xhr.onload = () => {
        if (xhr.status === 201 && xhr.response?.project && xhr.response?.job) {
          resolve(xhr.response);
        } else {
          const { message, details } = extractDetail(xhr.response);
          reject(new ApiError(xhr.status, message, details));
        }
      };
      xhr.send(video);
    });
  },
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

  waveformRange: (id: string, start: number, end: number, buckets: number, signal: AbortSignal) =>
    request<number[]>(`/api/projects/${id}/waveform?start=${start}&end=${end}&buckets=${buckets}`, { signal }),
  stopAnalysis: (id: string, command: 'pause' | 'cancel') =>
    request<{ requested: string }>(`/api/jobs/${id}/${command}`, { method: 'POST' }),

  startRender: (projectId: string, container: Container | 'auto', video_encoder: VideoEncoder) =>
    request<{ job: Job; render: RenderRecord } | undefined>(
      `/api/projects/${projectId}/render`,
      json('POST', {
        variant: 'clean', quality: 'final', container, video_encoder,
        choose_destination: true, ui_language: currentLang(),
      }),
    ),
  getJob: (jobId: string) => request<Job>(`/api/jobs/${jobId}`),
  listJobs: (projectId: string) => request<Job[]>(`/api/projects/${projectId}/jobs`),
  getRender: (projectId: string, renderId: string) =>
    request<RenderRecord>(`/api/projects/${projectId}/renders/${renderId}`),
  getCaptions: (projectId: string) =>
    request<CaptionsPreview>(`/api/projects/${projectId}/captions?variant=clean`),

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
