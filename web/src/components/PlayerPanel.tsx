import { useI18n } from '../i18n';
import { useCallback, useEffect, useRef, useState } from 'react';
import { sourceUrl } from '../api';
import type { Detection } from '../types';
import { fmtClock } from '../util';
import Icon from './Icon';
import Timeline from './Timeline';

interface Props {
  active: boolean;
  proxy: boolean;
  seekRequest: {time: number} | null;
  projectId: string;
  duration: number;
  waveform: number[];
  detections: Pick<Detection, 'id' | 'start' | 'end'>[];
}

export default function PlayerPanel({ active, projectId, duration, waveform, detections, proxy, seekRequest }: Props) {
  const { t } = useI18n();
  const videoRef = useRef<HTMLVideoElement>(null);
  const [time, setTime] = useState(0);
  const [fullscreen, setFullscreen] = useState(false);
  const [waiting, setWaiting] = useState(true);
  const [failed, setFailed] = useState(false);
  const [volume, setVolume] = useState(1);
  const [playing, setPlaying] = useState(false);
  const [muted, setMuted] = useState(false);
  const [mediaDuration, setMediaDuration] = useState(duration);

  useEffect(() => {
    const updateFullscreen = () => setFullscreen(document.fullscreenElement === videoRef.current);
    document.addEventListener('fullscreenchange', updateFullscreen);
    return () => document.removeEventListener('fullscreenchange', updateFullscreen);
  }, []);

  useEffect(() => {
    if (!active) videoRef.current?.pause();
  }, [active]);

  useEffect(() => {
    if (duration > 0) setMediaDuration((cur) => (cur > 0 ? cur : duration));
  }, [duration]);

  const resumeAt = useRef(0);
  const lastRequest = useRef<Props['seekRequest']>(null);
  const seek = useCallback(
    (target: number) => {
      const max = mediaDuration > 0 ? mediaDuration : Math.max(duration, target);
      const t = Math.max(0, Math.min(target, max));
      resumeAt.current = t;
      const v = videoRef.current;
      if (v) {
        try {
          v.currentTime = t;
        } catch {
          /* metadata not ready yet; the playhead still moves */
        }
      }
      setTime(t);
    },
    [duration, mediaDuration],
  );

  useEffect(() => {
    if (seekRequest && seekRequest !== lastRequest.current) {
      lastRequest.current = seekRequest;
      seek(seekRequest.time);
    }
  }, [seekRequest, seek]);

  useEffect(() => {
    setFailed(false);
  }, [proxy]);

  const togglePlay = () => {
    const v = videoRef.current;
    if (!v) return;
    if (v.paused) {
      void v.play().catch(err => {
        if (err.name !== 'AbortError') setFailed(true);
      });
    } else {
      v.pause();
    }
  };

  const toggleMute = () => {
    const v = videoRef.current;
    const next = !(muted || !volume);
    if (v && !volume) v.volume = 1;
    setMuted(next);
    if (v) v.muted = next;
  };

  const total = mediaDuration > 0 ? mediaDuration : duration;

  function lowerBound(target: number, strict = false) {
    let lo = 0, hi = detections.length;
    while (lo < hi) {
      const mid = (lo + hi) >>> 1;
      const start = detections[mid].start;
      if (start < target || (strict && start === target)) lo = mid + 1;
      else hi = mid;
    }
    return lo;
  }
  const next = lowerBound(time + .01, true);
  const prev = lowerBound(time - .01) - 1;
  const volumeLabel = muted || !volume ? t('player.unmute') : t('player.mute');
  const playLabel = playing ? t('player.pauseAria') : t('player.playAria');

  return (
    <div className="player-panel">
      <div className="player-stage">
        <video
          ref={videoRef}
          className="player-video"
          src={proxy ? '/api/projects/' + projectId + '/preview' : sourceUrl(projectId)}
          onClick={() => {
            if (!document.fullscreenElement) togglePlay();
          }}
          onError={() => setFailed(true)}
          onLoadStart={() => setWaiting(true)}
          onLoadedData={() => setWaiting(false)}
          onWaiting={() => setWaiting(true)}
          onPlaying={() => setWaiting(false)}
          onCanPlay={() => setWaiting(false)}
          onVolumeChange={e => {
            setVolume(e.currentTarget.volume);
            setMuted(e.currentTarget.muted);
          }}
          controls={fullscreen}
          playsInline
          preload="metadata"
          onLoadedMetadata={(e) => {
            if (e.currentTarget.paused) setWaiting(false);
            const d = e.currentTarget.duration;
            if (Number.isFinite(d) && d > 0) setMediaDuration(d);
            if (resumeAt.current) e.currentTarget.currentTime = resumeAt.current;
            setTime(e.currentTarget.currentTime);
          }}
          onTimeUpdate={(e) => {
            if (e.currentTarget.readyState > 0) resumeAt.current = e.currentTarget.currentTime;
            setTime(e.currentTarget.currentTime);
          }}
          onSeeking={() => setWaiting(true)}
          onSeeked={(e) => {
            setWaiting(false);
            setTime(e.currentTarget.currentTime);
          }}
          onPlay={() => setPlaying(true)}
          onPause={() => setPlaying(false)}
          onEnded={() => setPlaying(false)}
        />
        {failed ? (
          <div className="player-error" role="alert">
            {t('player.unsupported')}
            <button type="button" className="btn small" onClick={() => {
              setFailed(false);
              setPlaying(false);
              videoRef.current?.load();
            }}>{t('common.retry')}</button>
          </div>
        ) : waiting && <div className="player-loading" role="status">{t('player.loading')}</div>}
      </div>
      <div className="player-controls">
        <button className="icon-btn" title={t('player.previous')} aria-label={t('player.previous')}
          disabled={prev < 0} onClick={() => seek(detections[prev].start)}><Icon name="previous" /></button>
        <button className="icon-btn" title={playLabel} aria-label={playLabel} disabled={failed} onClick={togglePlay}>
          <Icon name={playing ? 'pause' : 'play'} size={21} />
        </button>
        <button className="icon-btn" title={t('player.next')} aria-label={t('player.next')}
          disabled={next >= detections.length} onClick={() => seek(detections[next].start)}><Icon name="next" /></button>
        <span className="player-clock mono">
          {fmtClock(time)} <span className="muted">/ {fmtClock(total)}</span>
        </span>
        <span className="spacer" />
        <button className="icon-btn" title={volumeLabel} aria-label={volumeLabel} onClick={toggleMute}>
          <Icon name={muted || !volume ? 'muted' : 'speaker'} />
        </button>
        <input className="volume" type="range" min="0" max="1" step="0.05" value={muted ? 0 : volume}
          aria-label={t('player.volume')} onChange={e => {
            if (videoRef.current) {
              videoRef.current.muted = false;
              videoRef.current.volume = e.currentTarget.valueAsNumber;
            }
          }} />
        <select className="speed" aria-label={t('player.speed')} defaultValue="1" onChange={event => {
          if (videoRef.current) videoRef.current.playbackRate = Number(event.target.value);
        }}>
          {[0.5, 0.75, 1, 1.25, 1.5, 2].map(rate => <option value={rate} key={rate}>{rate}×</option>)}
        </select>
        {document.fullscreenEnabled && <button className="icon-btn" title={t('player.fullscreen')}
          aria-label={t('player.fullscreen')} onClick={() => void videoRef.current?.requestFullscreen().catch(() => undefined)}>
          <Icon name="fullscreen" />
        </button>}
      </div>
      <Timeline
        projectId={projectId}
        duration={total}
        waveform={waveform}
        detections={detections}
        currentTime={time}
        onSeek={seek}
      />
    </div>
  );
}
