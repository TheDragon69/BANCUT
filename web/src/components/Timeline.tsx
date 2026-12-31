import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { api } from '../api';
import { useI18n } from '../i18n';
import type { Detection } from '../types';
import { fmtClock, fmtDuration, niceStep } from '../util';
import Icon from './Icon';

interface Props {
  projectId: string;
  duration: number;
  waveform: number[];
  detections: Pick<Detection, 'id' | 'start' | 'end'>[];
  currentTime: number;
  onSeek: (time: number) => void;
}

const clamp = (x: number, max: number) => Math.min(max, Math.max(0, x));

export default function Timeline({ projectId, duration, waveform, detections, currentTime, onSeek }: Props) {
  const { t } = useI18n();
  const track = useRef<HTMLDivElement>(null);
  const canvas = useRef<HTMLCanvasElement>(null);
  const [width, setWidth] = useState(0);
  const [preview, setPreview] = useState<number | null>(null);
  const drag = useRef<number | null>(null);
  const [scrub, setScrub] = useState<number | null>(null);
  const frame = useRef(0);
  useEffect(() => () => cancelAnimationFrame(frame.current), []);
  const [follow, setFollow] = useState(true);
  const [view, setView] = useState({ start: 0, span: Infinity });
  const [detail, setDetail] = useState<{ key: string; peaks: number[] } | null>(null);
  const total = Math.max(.1, duration);
  const span = Math.min(total, view.span);
  const start = clamp(view.start, total - span);
  const end = start + span;
  const percent = (time: number) => clamp((time - start) / span, 1) * 100 + '%';
  const columns = Math.max(1, Math.min(4096, Math.floor(width / 3)));
  const key = [projectId, start, end, columns].join('/');

  useEffect(() => {
    const observer = new ResizeObserver(([entry]) => setWidth(entry.contentRect.width));
    observer.observe(track.current!);
    return () => observer.disconnect();
  }, []);

  const zoom = useCallback((factor: number, anchor: number) => {
    const next = Math.min(total, Math.max(1, span * factor));
    const left = clamp(anchor - (anchor - start) * next / span, total - next);
    setView({ start: left, span: next === total ? Infinity : next });
  }, [total, start, span]);

  useEffect(() => {
    const el = track.current!;
    const wheel = (event: WheelEvent) => {
      if (event.ctrlKey || event.metaKey) return;
      event.preventDefault();
      const rect = el.getBoundingClientRect();
      if (event.shiftKey || Math.abs(event.deltaX) > Math.abs(event.deltaY)) {
        const shift = (event.deltaX || event.deltaY) * span / rect.width;
        setView({ start: clamp(start + shift, total - span), span });
        setFollow(false);
      } else {
        zoom(event.deltaY < 0 ? .5 : 2, start + span * (event.clientX - rect.left) / rect.width);
      }
      setPreview(null);
    };
    el.addEventListener('wheel', wheel, { passive: false });
    return () => el.removeEventListener('wheel', wheel);
  }, [zoom, start, span, total]);

  // Follow playback changes without undoing a deliberate pan or pointer zoom.
  const lastTime = useRef(currentTime);
  useEffect(() => {
    if (lastTime.current === currentTime) return;
    lastTime.current = currentTime;
    if (follow && span < total && (currentTime < start || currentTime >= end)) {
      setView({ start: clamp(currentTime - .2 * span, total - span), span });
    }
  }, [currentTime, follow, start, end, span, total]);

  useEffect(() => {
    if (!width || !waveform.length || span === total) return;
    const controller = new AbortController();
    const timer = window.setTimeout(() => {
      api.waveformRange(projectId, start, end, columns, controller.signal).then(peaks => {
        if (!controller.signal.aborted) setDetail({ key, peaks });
      }).catch(() => undefined); // An older project can still use the overview.
    }, 75);
    return () => { window.clearTimeout(timer); controller.abort(); };
  }, [columns, key, start, end, projectId, total, span, waveform, width]);

  useEffect(() => {
    const el = canvas.current!;
    const ctx = el.getContext('2d');
    if (!ctx || !width) return;
    const ratio = window.devicePixelRatio || 1;
    const height = el.clientHeight;
    el.width = Math.ceil(width * ratio);
    el.height = Math.ceil(height * ratio);
    ctx.scale(ratio, ratio);
    const local = detail?.key === key && span < total;
    const peaks = local ? detail.peaks : waveform;
    const left = local ? 0 : start / total * peaks.length;
    const step = (local ? peaks.length : span / total * peaks.length) / columns;
    const color = getComputedStyle(el);
    ctx.fillStyle = color.getPropertyValue('--wave');
    for (let i = 0; i < columns; i++) {
      const a = Math.floor(left + i * step);
      const b = Math.max(a + 1, Math.floor(left + (i + 1) * step));
      const h = Math.max(2, Math.max(0, ...peaks.slice(a, b)) * (height - 16));
      ctx.fillRect(i * width / columns, (height - h) / 2, width / columns - 1, h);
    }
  }, [columns, detail, key, waveform, span, start, total, width]);

  const ticks = useMemo(() => {
    const step = niceStep(span * 720 / Math.max(240, width));
    const out = [];
    for (let time = Math.ceil(start / step) * step; time < end - span * .06; time += step) out.push(time);
    return out;
  }, [start, end, span, width]);

  const ends = useMemo(() => {
    let end = 0;
    return detections.map(d => end = Math.max(end, d.end));
  }, [detections]);
  const groups = useMemo(() => {
    const out: { first: number; last: number; from: number; to: number }[] = [];
    const spacing = span * 44 / Math.max(1, width);
    let lo = 0, hi = ends.length;
    while (lo < hi) {
      const mid = (lo + hi) >>> 1;
      if (ends[mid] <= start) lo = mid + 1;
      else hi = mid;
    }
    for (let i = lo; i < detections.length; i++) {
      const d = detections[i];
      if (d.start >= end) break;
      if (d.end <= start) continue;
      const prev = out.at(-1);
      if (prev && d.start - Math.max(start, prev.from) < spacing) {
        prev.last = i;
        prev.to = Math.max(prev.to, d.end);
      } else out.push({ first: i, last: i, from: d.start, to: d.end });
    }
    return out;
  }, [detections, ends, start, end, span, width]);

  const sliderTime = scrub ?? Math.max(start, Math.min(end, currentTime));
  const focus = currentTime >= start && currentTime <= end ? currentTime : start + span / 2;
  return (
    <div className="timeline-wrap" data-nsd-interaction="">
      <div className="timeline-ruler" aria-hidden="true">
        {ticks.map(time => <span key={time} style={{ left: percent(time) }}>{span < 8 ? fmtClock(time) : fmtDuration(time)}</span>)}
      </div>
      <div className="timeline-track" ref={track}>
        <canvas aria-hidden="true" ref={canvas} />
        <div className="timeline-progress" style={{ width: percent(scrub ?? currentTime) }} />
        <input type="range" min={start} max={end} step="any" value={sliderTime}
          aria-label={t('timeline.seekAria')} aria-valuetext={fmtClock(sliderTime)}
          onPointerMove={event => {
            const rect = event.currentTarget.getBoundingClientRect();
            setPreview(start + span * clamp((event.clientX - rect.left) / rect.width, 1));
          }}
          onPointerDown={event => {
            event.currentTarget.setPointerCapture(event.pointerId);
            drag.current = event.currentTarget.valueAsNumber;
          }}
          onPointerLeave={() => setPreview(null)}
          onLostPointerCapture={() => { cancelAnimationFrame(frame.current); drag.current = null; setScrub(null); setPreview(null); }}
          onPointerUp={() => {
            if (drag.current !== null) onSeek(drag.current);
            drag.current = null;
            cancelAnimationFrame(frame.current);
            setScrub(null);
            setPreview(null);
          }}
          onChange={event => {
            const value = event.currentTarget.valueAsNumber;
            if (drag.current === null) return onSeek(value);
            drag.current = value;
            cancelAnimationFrame(frame.current);
            frame.current = requestAnimationFrame(() => setScrub(value));
          }}
          onKeyDown={event => {
            if (event.key.startsWith('Arrow')) {
              event.preventDefault();
              onSeek(sliderTime + (event.key === 'ArrowRight' || event.key === 'ArrowUp' ? .25 : -.25));
            }
          }} />
        {groups.map(({ first, last, from, to }) => {
          const count = last - first + 1;
          const label = count > 1 ? t('timeline.cluster', { count, time: fmtClock(from) })
            : t('timeline.marker', { start: from.toFixed(2), end: to.toFixed(2) });
          return <button type="button" className={'slot-marker' + (count > 1 ? ' cluster' : '')}
            key={detections[first].id} title={label} aria-label={label}
            style={{ left: percent(from), width: count > 1 ? undefined :
              (Math.min(end, to) - Math.max(start, from)) / span * 100 + '%' }}
            onClick={() => {
              if (count === 1 || span <= 1) { onSeek(from); return; }
              const next = Math.max(1, Math.min(span / 2, (to - from) * 1.4));
              setView({ start: clamp((from + to - next) / 2, total - next), span: next });
            }}>
            <span style={from > end - span * 40 / Math.max(1, width) ? { right: 0, left: 'auto' } : undefined}>
              {count > 1 ? '×' + count : first + 1}
            </span>
          </button>;
        })}
        {currentTime >= start && currentTime <= end && <div className="playhead" style={{ left: percent(scrub ?? currentTime) }} />}
        {preview !== null && <span className="time-preview mono" style={{ left: `clamp(48px, ${percent(preview)}, 100% - 48px)` }}>{fmtClock(preview)}</span>}
      </div>
      {span < total && <input className="timeline-pan" type="range" min={0} max={total - span} step="any"
        aria-label={t('timeline.pan')} value={start} aria-valuetext={fmtClock(start)}
        onChange={e => { setFollow(false); setView({ start: e.currentTarget.valueAsNumber, span }); }} />}
      <div className="timeline-key">
        <Icon name="flag" size={15} />{t('projects.metaDetections', { count: detections.length })}
        <span className="spacer" />
        <button className="btn small" disabled={span >= total} onClick={() => zoom(2, focus)} aria-label={t('timeline.out')}>−</button>
        <button className="btn small" disabled={span <= 1} onClick={() => zoom(.5, focus)} aria-label={t('timeline.in')}>+</button>
        <button className="btn small" onClick={() => setView({ start: 0, span: Infinity })}>{t('timeline.fit')}</button>
        <button className="btn small" aria-pressed={follow} onClick={() => {
          if (!follow) setView({ start: clamp(currentTime - span / 2, total - span), span });
          setFollow(!follow);
        }}>{t('timeline.follow')}</button>
      </div>
    </div>
  );
}
