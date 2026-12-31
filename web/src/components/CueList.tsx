import { useEffect, useRef, useState } from 'react';
import { api, errorLines } from '../api';
import { useI18n } from '../i18n';
import type { CuePage } from '../types';
import { fmtClock } from '../util';

const height = 60;
const windowSize = 60;

export default function CueList({ projectId, format, onSeek, onPage }: {
  projectId: string;
  format?: 'srt' | 'vtt';
  onSeek: (seconds: number) => void;
  onPage?: (page: CuePage) => void;
}) {
  const { t } = useI18n();
  const viewport = useRef<HTMLDivElement>(null);
  const [offset, setOffset] = useState(0);
  const [search, setSearch] = useState('');
  const [at, setAt] = useState<number | null>(null);
  const [time, setTime] = useState('');
  const [selected, setSelected] = useState(0);
  const [page, setPage] = useState<CuePage>();
  const [error, setError] = useState('');
  const [copied, setCopied] = useState<number>();
  const variant = format ? 'clean' : 'transcript';

  useEffect(() => {
    const controller = new AbortController();
    const query = new URLSearchParams({ variant, search, offset: String(offset), limit: String(windowSize) });
    if (at !== null) query.set('at', String(at));
    const timer = window.setTimeout(() => {
      api.cues(projectId, query, controller.signal).then(result => {
        if (controller.signal.aborted) return;
        setError('');
        setPage(result);
        onPage?.(result);
        if (at !== null) {
          setSelected(result.offset);
          viewport.current!.scrollTop = result.offset * height;
          setAt(null);
          setOffset(Math.max(0, result.offset - 15));
        }
      }).catch(e => { if (!controller.signal.aborted) setError(errorLines(e).join(' ')); });
    }, search && offset === 0 && at === null ? 120 : 0);
    return () => { window.clearTimeout(timer); controller.abort(); };
  }, [projectId, variant, search, offset, at, onPage]);

  const total = page?.total ?? 0;
  const current = page?.cues[selected - page.offset];
  const stamp = (value: number) => {
    if (!format) return fmtClock(value);
    const ms = Math.round(value * 1000);
    const two = (x: number) => String(Math.floor(x)).padStart(2, '0');
    return two(ms / 3600000) + ':' + two(ms / 60000 % 60) + ':' + two(ms / 1000 % 60)
      + (format === 'srt' ? ',' : '.') + String(ms % 1000).padStart(3, '0');
  };
  return <div>
    <div className="cue-tools">
      <input type="search" maxLength={500} placeholder={t('cue.search')} aria-label={t('cue.search')}
        value={search} onChange={event => {
          viewport.current!.scrollTop = 0;
          setSearch(event.target.value); setOffset(0); setAt(null); setSelected(0); setPage(undefined);
        }} />
      <form onSubmit={event => {
        event.preventDefault();
        const seconds = time.replace(',', '.').split(':').reduce((n, x) => n * 60 + Number(x), 0);
        if (Number.isFinite(seconds)) setAt(seconds);
      }}>
        <input required pattern="([0-9]+:){0,2}[0-9]+([.,][0-9]+)?" aria-label={t('cue.go')} placeholder="0:00:00"
          value={time} onChange={e => setTime(e.target.value)} />
        <button className="btn small">{t('cue.go')}</button>
      </form>
      <span className="muted">{page ? t('captions.cueCount', { count: total }) : t('common.loading')}</span>
    </div>
    {error && <div role="alert" className="inline-error">{error}</div>}
    <div ref={viewport} className="cue-viewport" tabIndex={0} role="listbox" aria-label={t('transcript.colText')}
      aria-activedescendant={current ? 'cue-' + selected : undefined}
      onScroll={e => {
        const first = Math.floor(e.currentTarget.scrollTop / height);
        if (first < offset + 8 || first > offset + 32) setOffset(Math.max(0, first - 16));
      }}
      onKeyDown={event => {
        if (!total) return;
        const el = event.currentTarget;
        if (event.key === 'Enter' && current) { onSeek(current.start); return; }
        const keys: Record<string, number> = { ArrowUp: selected - 1, ArrowDown: selected + 1,
          PageUp: selected - 6, PageDown: selected + 6, Home: 0, End: total - 1 };
        if (!(event.key in keys)) return;
        event.preventDefault();
        const index = Math.max(0, Math.min(total - 1, keys[event.key]));
        setSelected(index);
        if (index * height < el.scrollTop || (index + 1) * height > el.scrollTop + el.clientHeight)
          el.scrollTop = index * height - height * 2;
      }}>
      {page && !total && <p className="empty-state small">{t(format ? 'captions.empty' : 'transcript.empty')}</p>}
      <div style={{height: total * height, position: 'relative'}}>
        {page?.cues.map((cue, i) => {
          const index = page.offset + i;
          return <div className="cue-row" role="option" key={index} aria-selected={selected === index}
            aria-setsize={total} aria-posinset={index + 1} id={'cue-' + index}
            style={{top: index * height, height}} title={cue.text}
            onClick={() => { setSelected(index); viewport.current?.focus({preventScroll:true}); }}
            onDoubleClick={() => onSeek(cue.start)}>
            <span className="muted">{cue.id + 1}</span>
            <span className="mono">{stamp(cue.start)} → {stamp(cue.end)}</span>
            <span>{cue.text}</span>
          </div>;
        })}
      </div>
    </div>
    {current && <div className="cue-selection">
      <button className="btn small" onClick={() => onSeek(current.start)}>{t('cue.jump')}</button>
      <button className="btn small" onClick={() => void navigator.clipboard.writeText(current.text)
        .then(() => { setCopied(selected); window.setTimeout(() => setCopied(undefined), 1500); })
        .catch(e => setError(String(e)))}>{t(copied === selected ? 'common.copied' : 'cue.copy')}</button>
      <span>{current.text}</span>
    </div>}
  </div>;
}
