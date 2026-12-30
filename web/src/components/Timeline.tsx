import { useI18n } from '../i18n';
import { useMemo, useRef } from 'react';
import type { Detection } from '../types';
import { fmtDuration, niceStep } from '../util';

interface Props {
  duration: number;
  waveform: number[];
  detections: Detection[];
  currentTime: number;
  onSeek: (time: number) => void;
}

export default function Timeline({ duration, waveform, detections, currentTime, onSeek }: Props) {
  const { t } = useI18n();
  const trackRef = useRef<HTMLDivElement>(null);
  const safeDuration = Math.max(0.1, duration);

  const ticks = useMemo(() => {
    const step = niceStep(safeDuration);
    const out: number[] = [];
    for (let t = 0; t <= safeDuration + 0.001; t += step) out.push(Number(t.toFixed(2)));
    return out;
  }, [safeDuration]);

  const handleSeekClick = (event: React.MouseEvent<HTMLDivElement>) => {
    const rect = trackRef.current?.getBoundingClientRect();
    if (!rect || rect.width <= 0) return;
    const fraction = Math.min(1, Math.max(0, (event.clientX - rect.left) / rect.width));
    onSeek(fraction * safeDuration);
  };

  const bars = waveform.length ? waveform : Array.from({ length: 120 }, () => 0);

  return (
    <div className="timeline-wrap">
      <div className="timeline-ruler" aria-hidden="true">
        {ticks.map((t) => (
          <span key={t} className="ruler-tick" style={{ left: `${(t / safeDuration) * 100}%` }}>
            {fmtDuration(t)}
          </span>
        ))}
      </div>
      <div
        className="timeline-track"
        ref={trackRef}
        onClick={handleSeekClick}
        role="slider"
        aria-label={t('timeline.seekAria')}
        aria-valuemin={0}
        aria-valuemax={Math.round(safeDuration * 100) / 100}
        aria-valuenow={Math.round(currentTime * 100) / 100}
        tabIndex={0}
        onKeyDown={(e) => {
          if (e.key === 'ArrowRight') onSeek(Math.min(safeDuration, currentTime + 0.25));
          if (e.key === 'ArrowLeft') onSeek(Math.max(0, currentTime - 0.25));
        }}
      >
        <div className="waveform" aria-hidden="true">
          {bars.map((value, index) => (
            <span
              key={index}
              className="wave-bar"
              style={{ height: `${Math.max(3, Math.min(100, value * 100))}%` }}
            />
          ))}
        </div>
        <div className="slot-layer">
          {detections.map(({ id, start, end }) => {
            const label = t('timeline.marker', { start: start.toFixed(2), end: end.toFixed(2) });
            return (
              <button
                key={id}
                type="button"
                className="slot-marker"
                style={{ left: `${(start / safeDuration) * 100}%`, width: `${((end - start) / safeDuration) * 100}%` }}
                title={label}
                aria-label={label}
                onClick={(event) => {
                  event.stopPropagation();
                  onSeek(start);
                }}
              />
            );
          })}
        </div>
        <div className="playhead" style={{ left: `${Math.min(100, Math.max(0, (currentTime / safeDuration) * 100))}%` }} aria-hidden="true" />
      </div>
    </div>
  );
}
