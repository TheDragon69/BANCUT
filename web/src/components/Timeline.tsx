import { useEffect, useMemo, useRef, useState } from 'react';
import { useI18n } from '../i18n';
import type { Detection } from '../types';
import { fmtClock, fmtDuration, niceStep } from '../util';
import Icon from './Icon';

interface Props {
  duration: number;
  waveform: number[];
  detections: Detection[];
  currentTime: number;
  onSeek: (time: number) => void;
}

export default function Timeline({ duration, waveform, detections, currentTime, onSeek }: Props) {
  const { t } = useI18n();
  const [preview, setPreview] = useState<number | null>(null);
  const track = useRef<HTMLDivElement>(null);
  const [width, setWidth] = useState(0);
  useEffect(() => {
    const observer = new ResizeObserver(([entry]) => setWidth(entry.contentRect.width));
    observer.observe(track.current!);
    return () => observer.disconnect();
  }, []);
  const total = Math.max(0.1, duration);
  const percent = (time: number) => Math.min(100, Math.max(0, time / total * 100)) + '%';
  const ticks = useMemo(() => {
    const step = niceStep(total);
    const out = [];
    for (let t = 0; t < total * 0.94; t += step) out.push(t);
    return out;
  }, [total]);

  // Preserve the loudest sample in each visible column, even on narrow screens.
  const wave = useMemo(() => {
    const columns = Math.min(waveform.length, Math.floor(width / 3));
    return Array.from({ length: columns }, (_, i) => {
      const start = Math.floor(i * waveform.length / columns);
      const end = Math.floor((i + 1) * waveform.length / columns);
      const peak = Math.max(...waveform.slice(start, end));
      return <span key={i} style={{ height: Math.max(3, Math.min(100, peak * 100)) + '%' }} />;
    });
  }, [waveform, width]);

  const markers = useMemo(() => detections.map(({ id, start, end }, i) => {
    const label = t('timeline.marker', { start: start.toFixed(2), end: end.toFixed(2) });
    return <button type="button" className="slot-marker" key={id}
      style={{ left: start / total * 100 + '%', width: (end - start) / total * 100 + '%' }}
      aria-label={label} title={label} onClick={() => onSeek(start)}>
      <span>{i + 1}</span>
    </button>;
  }), [detections, onSeek, t, total]);

  return (
    <div className="timeline-wrap" data-nsd-interaction="">
      <div className="timeline-ruler" aria-hidden="true">
        {ticks.map(time => <span key={time} style={{ left: percent(time) }}>{fmtDuration(time)}</span>)}
      </div>
      <div className="timeline-track" ref={track}>
        <div className="waveform" aria-hidden="true">{wave}</div>
        <div className="waveform played" style={{ clipPath: `inset(0 calc(100% - ${percent(currentTime)}) 0 0)` }} aria-hidden="true">{wave}</div>
        <input type="range" min={0} max={total} step="any" value={currentTime}
          aria-label={t('timeline.seekAria')} aria-valuetext={fmtClock(currentTime)}
          onPointerMove={event => {
            const rect = event.currentTarget.getBoundingClientRect();
            setPreview(total * Math.max(0, Math.min(1, (event.clientX - rect.left) / rect.width)));
          }}
          onPointerLeave={() => setPreview(null)} onPointerCancel={() => setPreview(null)}
          onPointerUp={() => setPreview(null)}
          onChange={event => onSeek(event.currentTarget.valueAsNumber)}
          onKeyDown={event => {
            if (event.key.startsWith('Arrow')) {
              event.preventDefault();
              onSeek(currentTime + (event.key === 'ArrowRight' || event.key === 'ArrowUp' ? 0.25 : -0.25));
            }
          }} />
        {markers}
        <div className="playhead" style={{ left: percent(currentTime) }} />
        {preview !== null && <span className="time-preview mono" style={{ left: `clamp(36px, ${percent(preview)}, 100% - 36px)` }}>{fmtClock(preview)}</span>}
      </div>
      <div className="timeline-key">
        <Icon name="flag" size={15} />{t('projects.metaDetections', { count: detections.length })}
        <span className="spacer" /><span className="hint">{t('player.hint')}</span>
      </div>
    </div>
  );
}
