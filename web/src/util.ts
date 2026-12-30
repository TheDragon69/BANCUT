import { currentLang } from './i18n';
import type { CleanAction, SlotAction, Variant } from './types';

export const SLOT_ACTIONS: SlotAction[] = ['keep', 'mute', 'bleep', 'substitute', 'dub', 'insert'];
export const CLEAN_ACTIONS: CleanAction[] = ['keep', 'mute', 'bleep', 'substitute'];
export const VARIANTS: Variant[] = ['edited', 'clean', 'adult'];

export function actionGlyph(action: string): string {
  switch (action) {
    case 'mute':
      return 'M';
    case 'bleep':
      return 'B';
    case 'substitute':
      return 'S';
    case 'dub':
      return 'D';
    case 'insert':
      return '+';
    default:
      return '';
  }
}

export function fmtClock(seconds: number): string {
  const s = Math.max(0, seconds);
  const m = Math.floor(s / 60);
  const rem = s - m * 60;
  return `${String(m).padStart(2, '0')}:${rem.toFixed(2).padStart(5, '0')}`;
}

export function fmtDuration(seconds: number): string {
  const s = Math.max(0, Math.round(seconds));
  const m = Math.floor(s / 60);
  const rem = s % 60;
  if (m >= 60) {
    const h = Math.floor(m / 60);
    return `${h}:${String(m % 60).padStart(2, '0')}:${String(rem).padStart(2, '0')}`;
  }
  return `${m}:${String(rem).padStart(2, '0')}`;
}

export function fmtDateTime(iso: string | null | undefined): string {
  if (!iso) return '—';
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleString(currentLang(), {
    year: 'numeric',
    month: 'short',
    day: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  });
}

export function fmtBytes(n: number): string {
  if (!Number.isFinite(n) || n <= 0) return '0 B';
  const units = ['B', 'KB', 'MB', 'GB', 'TB'];
  let value = n;
  let i = 0;
  while (value >= 1024 && i < units.length - 1) {
    value /= 1024;
    i += 1;
  }
  return `${value >= 10 || i === 0 ? value.toFixed(0) : value.toFixed(1)} ${units[i]}`;
}

export function fmtNumber(value: unknown, digits = 2): string {
  if (typeof value === 'number' && Number.isFinite(value)) return value.toFixed(digits).replace(/\.?0+$/, '');
  if (value === null || value === undefined) return '—';
  return String(value);
}

export function parseList(text: string): string[] {
  return text
    .split(',')
    .map((part) => part.trim())
    .filter(Boolean);
}

export function niceStep(span: number): number {
  const raw = span / 8;
  const candidates = [0.5, 1, 2, 5, 10, 15, 30, 60, 120, 300, 600];
  return candidates.find((c) => c >= raw) ?? 600;
}
