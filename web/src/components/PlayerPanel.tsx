import { useI18n } from '../i18n';
import { useCallback, useEffect, useRef, useState } from 'react';
import { sourceUrl } from '../api';
import type { Slot } from '../types';
import { fmtClock } from '../util';
import Timeline from './Timeline';

export interface SeekRequest {
  time: number;
  nonce: number;
}

interface Props {
  projectId: string;
  duration: number;
  waveform: number[];
  slots: Slot[];
  selectedSlotId: string | null;
  seekRequest: SeekRequest | null;
  onSelectSlot: (slotId: string) => void;
  onTime: (time: number) => void;
}

export default function PlayerPanel({
  projectId,
  duration,
  waveform,
  slots,
  selectedSlotId,
  seekRequest,
  onSelectSlot,
  onTime,
}: Props) {
  const { t } = useI18n();
  const videoRef = useRef<HTMLVideoElement>(null);
  const [time, setTime] = useState(0);
  const [playing, setPlaying] = useState(false);
  const [muted, setMuted] = useState(false);
  const [mediaDuration, setMediaDuration] = useState(duration);

  useEffect(() => {
    if (duration > 0) setMediaDuration((cur) => (cur > 0 ? cur : duration));
  }, [duration]);

  const reportedTime = useRef(0);
  const report = useCallback(
    (t: number) => {
      if (Math.abs(t - reportedTime.current) < 0.001) return;
      reportedTime.current = t;
      onTime(t);
    },
    [onTime],
  );

  const seek = useCallback(
    (target: number) => {
      const max = mediaDuration > 0 ? mediaDuration : Math.max(duration, target);
      const t = Math.max(0, Math.min(target, max));
      const v = videoRef.current;
      if (v) {
        try {
          v.currentTime = t;
        } catch {
          /* metadata not ready yet; the playhead still moves */
        }
      }
      setTime(t);
      report(t);
    },
    [duration, mediaDuration, report],
  );

  useEffect(() => {
    if (!seekRequest) return;
    seek(seekRequest.time);
    // Only react to new seek requests, not to seek identity changes.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [seekRequest?.nonce]);

  const togglePlay = () => {
    const v = videoRef.current;
    if (!v) return;
    if (v.paused) {
      void v.play().catch(() => undefined);
    } else {
      v.pause();
    }
  };

  const toggleMute = () => {
    const v = videoRef.current;
    const next = !muted;
    setMuted(next);
    if (v) v.muted = next;
  };

  const total = mediaDuration > 0 ? mediaDuration : duration;

  return (
    <div className="player-panel">
      <div className="player-stage">
        <video
          ref={videoRef}
          className="player-video"
          src={sourceUrl(projectId)}
          controls
          playsInline
          preload="metadata"
          onLoadedMetadata={(e) => {
            const d = e.currentTarget.duration;
            if (Number.isFinite(d) && d > 0) setMediaDuration(d);
            setTime(e.currentTarget.currentTime);
          }}
          onTimeUpdate={(e) => {
            const t = e.currentTarget.currentTime;
            setTime(t);
            report(t);
          }}
          onSeeked={(e) => {
            const t = e.currentTarget.currentTime;
            setTime(t);
            report(t);
          }}
          onPlay={() => setPlaying(true)}
          onPause={() => setPlaying(false)}
          onEnded={() => setPlaying(false)}
        />
      </div>

      <div className="player-controls">
        <button type="button" className="btn small primary" onClick={togglePlay} aria-label={playing ? t('player.pauseAria') : t('player.playAria')}>
          {playing ? t('player.pause') : t('player.play')}
        </button>
        <button type="button" className="btn small ghost" onClick={toggleMute} aria-pressed={muted}>
          {muted ? t('player.unmute') : t('player.mute')}
        </button>
        <span className="player-clock mono">
          {fmtClock(time)} <span className="muted">/ {fmtClock(total)}</span>
        </span>
        <span className="spacer" />
        <span className="muted small-text">
          {t('player.hint')}
        </span>
      </div>

      <Timeline
        duration={total}
        waveform={waveform}
        slots={slots}
        currentTime={time}
        selectedSlotId={selectedSlotId}
        onSeek={seek}
        onSelectSlot={(slotId) => {
          onSelectSlot(slotId);
          const slot = slots.find((s) => s.id === slotId);
          if (slot) seek(slot.start);
        }}
      />
    </div>
  );
}
