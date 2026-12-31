"""Voice catalog, consent-aware voice resolution, TTS providers, content-hash caching and timing fit."""

from __future__ import annotations

import asyncio
import json
import os
import shutil
import subprocess
import tempfile
import threading
import wave
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timezone
from functools import lru_cache
from pathlib import Path

import numpy as np

from . import cache, config, db, ffmpeg
from .models import Consent, FitInfo, FitTake, Project, Slot, Voice
from .textutil import estimate_syllables

MAX_STRETCH = 1.10  # at most +10% pitch-preserving speed-up
TAKE_RATES_FINAL = [16, 32]
TAKE_RATES_DRAFT = [32]


class TTSError(RuntimeError):
    pass


_sapi_lock = threading.Lock()
_sapi_voices: list[str] | None = None
_key_locks_guard = threading.Lock()
_key_locks: dict[str, threading.Lock] = {}


def sapi_installed_voices(refresh: bool = False) -> list[str]:
    global _sapi_voices
    with _sapi_lock:
        if _sapi_voices is not None and not refresh:
            return list(_sapi_voices)
        names: list[str] = []
        script = (
            "Add-Type -AssemblyName System.Speech; "
            "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
            "$s.GetInstalledVoices() | ForEach-Object { $_.VoiceInfo.Name }"
        )
        try:
            proc = subprocess.run(
                [config.POWERSHELL, "-NoProfile", "-NonInteractive", "-Command", script],
                capture_output=True,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                timeout=30,
            )
            if proc.returncode == 0:
                out = proc.stdout.decode("utf-8", errors="replace")
                names = [ln.strip() for ln in out.splitlines() if ln.strip()]
        except Exception:
            names = []
        _sapi_voices = names
        return list(names)


def edge_importable() -> bool:
    try:
        import edge_tts  # noqa: F401

        return True
    except Exception:
        return False


@lru_cache(maxsize=1)
def _builtin_catalog() -> tuple[Voice, ...]:
    payload = json.loads((config.LEXICON_DIR / "voices.json").read_text(encoding="utf-8"))
    return tuple(Voice(**v) for v in payload["voices"])


def voice_engine(voice: Voice) -> tuple[str, str]:
    """Return (engine, engine_voice_name). Custom voices encode '<engine>:<name>' in provider_voice."""
    if voice.provider in ("sapi", "edge", "placeholder"):
        return voice.provider, voice.provider_voice
    raw = voice.provider_voice or ""
    if ":" in raw:
        engine, name = raw.split(":", 1)
        if engine in ("sapi", "edge"):
            return engine, name
    return "sapi", raw


def _voice_available(voice: Voice) -> bool:
    engine, name = voice_engine(voice)
    if engine == "placeholder":
        return True
    if engine == "sapi":
        installed = sapi_installed_voices()
        return any(n.lower() == name.lower() for n in installed)
    if engine == "edge":
        return edge_importable()
    return False


def consent_is_valid(consent: Consent, today: date | None = None) -> bool:
    today = today or datetime.now(timezone.utc).date()
    if not consent.signer.strip() or not consent.subject.strip() or not consent.scope.strip() or not consent.signed_at:
        return False
    try:
        if date.fromisoformat(consent.signed_at[:10]) > today:
            return False
    except ValueError:
        return False
    if consent.expires_at:
        try:
            if date.fromisoformat(consent.expires_at[:10]) < today:
                return False
        except ValueError:
            return False
    return True


def voice_has_valid_consent(voice_id: str, consents: list[Consent] | None = None) -> bool:
    consents = consents if consents is not None else db.list_consents(voice_id)
    return any(c.voice_id == voice_id and consent_is_valid(c) for c in consents)


def list_voices(consents: list[Consent] | None = None) -> list[Voice]:
    all_consents = consents if consents is not None else db.list_consents()
    voices: list[Voice] = []
    for v in [*_builtin_catalog(), *db.list_custom_voices()]:
        v = v.model_copy(deep=True)
        v.available = _voice_available(v)
        if v.requires_consent:
            v.consent_valid = voice_has_valid_consent(v.id, all_consents)
        voices.append(v)
    return voices


def get_voice(voice_id: str) -> Voice | None:
    for v in [*_builtin_catalog(), *db.list_custom_voices()]:
        if v.id == voice_id:
            out = v.model_copy(deep=True)
            out.available = _voice_available(out)
            if out.requires_consent:
                out.consent_valid = voice_has_valid_consent(out.id)
            return out
    return None


def create_custom_voice(
    *,
    display_name: str,
    provider_voice: str,
    language: str,
    gender: str = "neutral",
    style: str = "neutral",
    description: str = "",
    requires_consent: bool = True,
) -> Voice:
    voice_id = "custom:" + cache.content_hash(f"{display_name}|{provider_voice}|{datetime.now(timezone.utc).isoformat()}")[:10]
    voice = Voice(
        id=voice_id,
        display_name=display_name.strip(),
        provider="custom",
        provider_voice=provider_voice.strip(),
        language=language,
        gender=gender,
        style=style,
        description=description,
        requires_consent=requires_consent,
        builtin=False,
        available=False,
        quality="both",
        license="Custom / cloned voice — consent record required",
    )
    return db.save_voice(voice)


def resolve_provider(project: Project) -> str:
    pref = project.tts_provider
    installed = sapi_installed_voices()
    if pref == "sapi":
        if not installed:
            raise TTSError("SAPI provider selected but no Windows speech voices are installed.")
        return "sapi"
    if pref == "edge":
        if not edge_importable():
            raise TTSError("Edge TTS provider selected but the 'edge-tts' package is not installed.")
        return "edge"
    if pref == "placeholder":
        return "placeholder"
    if installed:
        return "sapi"
    if edge_importable():
        return "edge"
    return "placeholder"


def default_voice_for(project: Project, language: str, provider: str | None = None) -> Voice:
    provider = provider or resolve_provider(project)
    candidates = [v for v in _builtin_catalog() if v.language == language and v.provider == provider and _voice_available(v)]
    if candidates:
        return candidates[0]
    if provider == "placeholder":
        base = next(v for v in _builtin_catalog() if v.provider == "placeholder")
        return base.model_copy(update={"language": language})
    # Requested engine has nothing in this language: fall back through available engines.
    for fallback in ("sapi", "edge"):
        for v in _builtin_catalog():
            if v.language == language and v.provider == fallback and _voice_available(v):
                return v
    base = next(v for v in _builtin_catalog() if v.provider == "placeholder")
    return base.model_copy(update={"language": language})


def resolve_voice(project: Project, slot: Slot, provider: str | None = None) -> Voice:
    if slot.voice_id:
        voice = get_voice(slot.voice_id)
        if not voice:
            raise TTSError(f"Voice '{slot.voice_id}' was not found.")
        if not _voice_available(voice):
            raise TTSError(f"Voice '{voice.display_name}' is not available on this machine.")
        return voice
    return default_voice_for(project, slot.language, provider)


# ---------------------------------------------------------------- providers

def _sapi_synthesize(text: str, engine_voice: str, rate_pct: int, out_wav: Path) -> None:
    sapi_rate = max(-10, min(10, int(round(rate_pct / 16.0))))
    with tempfile.TemporaryDirectory(prefix="bancut_sapi_") as tmp:
        text_file = Path(tmp) / "text.txt"
        raw_wav = Path(tmp) / "raw.wav"
        text_file.write_text(text, encoding="utf-8")
        try:
            ffmpeg.run(
                [
                    config.POWERSHELL, "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
                    "-File", str(config.SAPI_SCRIPT),
                    "-TextFile", str(text_file),
                    "-Voice", engine_voice,
                    "-Rate", str(sapi_rate),
                    "-Out", str(raw_wav),
                ],
                timeout=90,
            )
        except ffmpeg.FFmpegError as exc:
            raise TTSError(f"SAPI synthesis failed: {exc}") from exc
        if not raw_wav.exists() or raw_wav.stat().st_size < 45:
            raise TTSError("SAPI synthesis produced no audio.")
        ffmpeg.to_wav48(raw_wav, out_wav)


def _edge_synthesize(text: str, engine_voice: str, rate_pct: int, out_wav: Path) -> None:
    import edge_tts

    async def _run(mp3_path: Path) -> None:
        communicate = edge_tts.Communicate(text, engine_voice, rate=f"{rate_pct:+d}%")
        await asyncio.wait_for(communicate.save(str(mp3_path)), timeout=45)

    with tempfile.TemporaryDirectory(prefix="bancut_edge_") as tmp:
        mp3 = Path(tmp) / "raw.mp3"
        try:
            asyncio.run(_run(mp3))
        except Exception as exc:
            raise TTSError(f"Edge TTS synthesis failed (network required): {exc}") from exc
        if not mp3.exists() or mp3.stat().st_size < 100:
            raise TTSError("Edge TTS returned no audio.")
        ffmpeg.to_wav48(mp3, out_wav)


def _placeholder_synthesize(text: str, language: str, out_wav: Path) -> None:
    syllables = estimate_syllables(text, language)
    duration = max(0.3, syllables / (4.5 if language == "ru" else 4.1))
    rate = ffmpeg.SAMPLE_RATE
    n = int(duration * rate)
    t = np.arange(n, dtype=np.float32) / rate
    carrier = 160.0 + 25.0 * np.sin(2 * np.pi * 1.7 * t)
    phase = 2 * np.pi * np.cumsum(carrier) / rate
    env = 0.55 + 0.45 * np.sin(2 * np.pi * (syllables / duration) * t) ** 2
    signal = (0.16 * np.sin(phase) * env).astype(np.float32)
    signal[: int(0.015 * rate)] *= np.linspace(0, 1, int(0.015 * rate), dtype=np.float32)
    signal[-int(0.02 * rate):] *= np.linspace(1, 0, int(0.02 * rate), dtype=np.float32)
    pcm = np.clip(signal * 32767.0, -32768, 32767).astype("<i2")
    stereo = np.repeat(pcm[:, None], 2, axis=1).reshape(-1)
    out_wav.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(out_wav), "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(stereo.tobytes())


def _key_lock(key: str) -> threading.Lock:
    with _key_locks_guard:
        lock = _key_locks.get(key)
        if lock is None:
            lock = threading.Lock()
            _key_locks[key] = lock
        return lock


def synthesize_take(voice: Voice, text: str, rate_pct: int, *, project_dir: Path | None = None) -> tuple[Path, bool]:
    """Return (path to cached 48 kHz stereo WAV, cache_hit). Keyed by engine+voice+text+rate+style+seed.

    Safe to call from several threads: synthesis for the same key is serialised and the cache file
    is published atomically, so identical spans synthesized in parallel share one take.
    """
    text = text.strip()
    if not text:
        raise TTSError("Cannot synthesize empty text.")
    engine, engine_voice = voice_engine(voice)
    key = cache.tts_key(engine, engine_voice, voice.language, text, rate_pct, pitch=0, style=voice.style, seed=0)
    path = cache.tts_path(key)
    if project_dir is not None:
        cache.track(project_dir, path)
    if path.exists() and path.stat().st_size > 44:
        cache.record_tts(hit=True)
        return path, True
    with _key_lock(key):
        if path.exists() and path.stat().st_size > 44:
            cache.record_tts(hit=True)
            return path, True
        tmp_path = path.with_name(f"{path.stem}.{threading.get_ident()}.tmp.wav")
        try:
            if engine == "sapi":
                installed = sapi_installed_voices()
                if not any(n.lower() == engine_voice.lower() for n in installed):
                    raise TTSError(f"SAPI voice '{engine_voice}' is not installed.")
                _sapi_synthesize(text, engine_voice, rate_pct, tmp_path)
            elif engine == "edge":
                if not edge_importable():
                    raise TTSError("edge-tts is not installed.")
                _edge_synthesize(text, engine_voice, rate_pct, tmp_path)
            elif engine == "placeholder":
                _placeholder_synthesize(text, voice.language, tmp_path)
            else:
                raise TTSError(f"Unsupported TTS engine '{engine}'.")
            os.replace(tmp_path, path)
        finally:
            tmp_path.unlink(missing_ok=True)
        cache.record_tts(hit=False, synthesized=True)
        return path, False


# ---------------------------------------------------------------- timing fit

def plan_fit(raw_duration: float, slot_duration: float) -> tuple[float, str, float, float]:
    """Return (tempo, status, overflow_s, penalty). Never stretches by more than MAX_STRETCH."""
    slot_duration = max(0.05, slot_duration)
    if raw_duration <= slot_duration:
        fill = raw_duration / slot_duration
        if fill >= 0.86:
            return 1.0, "natural", 0.0, round((1.0 - fill) * 0.5, 4)
        return 1.0, "short", 0.0, round(0.2 + (0.86 - fill), 4)
    ratio = raw_duration / slot_duration
    if ratio <= MAX_STRETCH:
        return round(ratio, 5), "fitted", 0.0, round((ratio - 1.0) * 2.0, 4)
    overflow = raw_duration - slot_duration * MAX_STRETCH
    return MAX_STRETCH, "too_long", round(overflow, 4), round(5.0 + (ratio - MAX_STRETCH) * 10.0, 4)


def _take(voice: Voice, text: str, rate_pct: int, slot_duration: float, project_dir: Path) -> tuple[FitTake, Path]:
    path, cached = synthesize_take(voice, text, rate_pct, project_dir=project_dir)
    raw_duration = ffmpeg.wav_duration(path)
    tempo, status, _overflow, penalty = plan_fit(raw_duration, slot_duration)
    return FitTake(rate_pct=rate_pct, raw_duration=round(raw_duration, 4), tempo=tempo, status=status, penalty=penalty, cache_hit=cached), path


def fit_slot_audio(
    project: Project,
    slot: Slot,
    voice: Voice,
    text: str,
    quality: str,
    project_dir: Path,
) -> FitInfo:
    """Synthesize (or load from cache) takes, pick the best-fitting one and write a fitted WAV."""
    slot_duration = max(0.05, slot.end - slot.start)
    first, first_path = _take(voice, text, 0, slot_duration, project_dir)
    takes: list[FitTake] = [first]
    paths: dict[int, Path] = {0: first_path}
    if first.status == "too_long":
        extra_rates = TAKE_RATES_FINAL if quality == "final" else TAKE_RATES_DRAFT
        try:
            with ThreadPoolExecutor(max_workers=len(extra_rates)) as pool:
                futures = [pool.submit(_take, voice, text, rate, slot_duration, project_dir) for rate in extra_rates]
                for rate, fut in zip(extra_rates, futures):
                    take, path = fut.result()
                    takes.append(take)
                    paths[rate] = path
        except Exception:
            # If an extra take fails we still have the first take and can report overflow.
            pass
    best = min(takes, key=lambda t: (t.penalty, abs(t.rate_pct)))
    raw_path = paths[best.rate_pct]
    raw_duration = best.raw_duration
    tempo, status, overflow, _penalty = plan_fit(raw_duration, slot_duration)
    engine, engine_voice = voice_engine(voice)
    take_key = cache.tts_key(engine, engine_voice, voice.language, text.strip(), best.rate_pct)
    fitted_dir = project_dir / "takes"
    fitted_dir.mkdir(parents=True, exist_ok=True)
    fitted_name = f"{slot.id}_{take_key[:10]}_r{best.rate_pct}_t{int(round(tempo * 1000))}_d{int(round(slot_duration * 1000))}.wav"
    fitted_path = fitted_dir / fitted_name
    if not fitted_path.exists():
        ffmpeg.fit_tempo(raw_path, fitted_path, tempo, slot_duration)
    first_candidate_fit = first.status != "too_long"
    return FitInfo(
        text=text,
        provider=engine,
        voice_id=voice.id,
        slot_duration=round(slot_duration, 3),
        natural_duration=round(raw_duration, 4),
        tempo=tempo,
        status=status,
        overflow=overflow,
        chosen_rate_pct=best.rate_pct,
        first_candidate_fit=first_candidate_fit,
        cache_hits=sum(1 for t in takes if t.cache_hit),
        takes=takes,
        audio_file=f"takes/{fitted_name}",
    )
