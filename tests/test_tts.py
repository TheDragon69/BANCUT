"""Timing fit, voice catalog, consent validity, TTS caching and parallel synthesis safety."""

from __future__ import annotations

import wave
from concurrent.futures import ThreadPoolExecutor
from datetime import date

import pytest

from app import cache, config, db, ffmpeg, tts
from app.models import Consent, Voice
from helpers import make_project, make_slot


def test_plan_fit_thresholds():
    # Natural: fits with at least 86% fill.
    assert tts.plan_fit(0.9, 1.0) == (1.0, "natural", 0.0, 0.05)
    assert tts.plan_fit(0.86, 1.0) == (1.0, "natural", 0.0, 0.07)
    assert tts.plan_fit(1.0, 1.0) == (1.0, "natural", 0.0, 0.0)

    # Short: fits but leaves a lot of silence -> penalty grows as fill drops.
    assert tts.plan_fit(0.4, 1.0) == (1.0, "short", 0.0, 0.66)
    assert tts.plan_fit(0.859, 1.0)[1] == "short"

    # Fitted: speed-up up to +10%.
    tempo, status, overflow, penalty = tts.plan_fit(1.05, 1.0)
    assert (tempo, status, overflow, penalty) == (1.05, "fitted", 0.0, 0.1)
    tempo, status, overflow, penalty = tts.plan_fit(1.1, 1.0)
    assert (tempo, status, overflow) == (1.1, "fitted", 0.0)
    assert penalty == 0.2

    # Too long: never stretch more than MAX_STRETCH; overflow is reported.
    tempo, status, overflow, penalty = tts.plan_fit(1.5, 1.0)
    assert tempo == tts.MAX_STRETCH == 1.1
    assert status == "too_long"
    assert overflow == 0.4
    assert penalty == 9.0

    # Slot duration is clamped to a 0.05 s floor.
    assert tts.plan_fit(0.04, 0.01) == (1.0, "short", 0.0, 0.26)


def _consent(**overrides) -> Consent:
    data = dict(
        id="c1", voice_id="custom:v", signer="Jane Doe", subject="Jane Doe",
        scope="BANCUT dubbing", signed_at="2026-01-10", expires_at=None, created_at="2026-01-10T00:00:00+00:00",
    )
    data.update(overrides)
    return Consent(**data)


def test_consent_is_valid_rules():
    today = date(2026, 6, 1)
    assert tts.consent_is_valid(_consent(), today) is True
    assert tts.consent_is_valid(_consent(signed_at="2026-06-01"), today) is True
    assert tts.consent_is_valid(_consent(expires_at="2026-06-01"), today) is True

    assert tts.consent_is_valid(_consent(signer="  "), today) is False
    assert tts.consent_is_valid(_consent(subject=""), today) is False
    assert tts.consent_is_valid(_consent(scope="   "), today) is False
    assert tts.consent_is_valid(_consent(signed_at=""), today) is False
    assert tts.consent_is_valid(_consent(signed_at="2026-06-02"), today) is False
    assert tts.consent_is_valid(_consent(expires_at="2026-05-31"), today) is False
    assert tts.consent_is_valid(_consent(signed_at="not-a-date"), today) is False
    assert tts.consent_is_valid(_consent(expires_at="not-a-date"), today) is False


def test_voice_has_valid_consent_matches_voice_and_filters_invalid():
    consents = [
        _consent(id="c1", voice_id="custom:a", expires_at="2020-01-01"),
        _consent(id="c2", voice_id="custom:b", signed_at="2026-01-01"),
    ]
    assert tts.voice_has_valid_consent("custom:a", consents) is False
    assert tts.voice_has_valid_consent("custom:b", consents) is True
    assert tts.voice_has_valid_consent("custom:c", consents) is False


def _voice(provider: str, provider_voice: str = "x") -> Voice:
    return Voice(
        id="v", display_name="V", provider=provider, provider_voice=provider_voice,  # type: ignore[arg-type]
        language="en",
    )


def test_voice_engine_dispatch():
    assert tts.voice_engine(_voice("sapi", "Microsoft Zira Desktop")) == ("sapi", "Microsoft Zira Desktop")
    assert tts.voice_engine(_voice("edge", "en-US-GuyNeural")) == ("edge", "en-US-GuyNeural")
    assert tts.voice_engine(_voice("placeholder", "tone")) == ("placeholder", "tone")
    assert tts.voice_engine(_voice("custom", "sapi:Microsoft Zira Desktop")) == ("sapi", "Microsoft Zira Desktop")
    assert tts.voice_engine(_voice("custom", "edge:en-US-AriaNeural")) == ("edge", "en-US-AriaNeural")
    # Unknown engine prefix or bare name defaults to SAPI.
    assert tts.voice_engine(_voice("custom", "other:foo")) == ("sapi", "other:foo")
    assert tts.voice_engine(_voice("custom", "Microsoft Irina Desktop")) == ("sapi", "Microsoft Irina Desktop")


def test_list_voices_availability_and_consent(monkeypatch):
    monkeypatch.setattr(tts, "sapi_installed_voices", lambda refresh=False: ["Microsoft Zira Desktop"])
    monkeypatch.setattr(tts, "edge_importable", lambda: False)
    voices = {v.id: v for v in tts.list_voices()}
    assert set(voices) >= {"sapi:irina", "sapi:zira", "edge:en-aria", "placeholder:tone"}
    assert voices["sapi:zira"].available is True
    assert voices["sapi:irina"].available is False
    assert voices["edge:en-aria"].available is False
    assert voices["placeholder:tone"].available is True
    assert voices["placeholder:tone"].language == "ru"
    assert voices["sapi:zira"].consent_valid is None  # no consent required
    assert voices["sapi:zira"].requires_consent is False
    assert voices["placeholder:tone"].requires_consent is False


def test_custom_voice_creation_availability_and_consent(monkeypatch):
    monkeypatch.setattr(tts, "sapi_installed_voices", lambda refresh=False: ["Microsoft Zira Desktop"])
    monkeypatch.setattr(tts, "edge_importable", lambda: False)
    created = tts.create_custom_voice(
        display_name="  My Voice  ",
        provider_voice=" sapi:Microsoft Zira Desktop ",
        language="en",
    )
    assert created.id.startswith("custom:") and len(created.id) == len("custom:") + 10
    assert created.builtin is False
    assert created.provider == "custom"
    assert created.requires_consent is True
    assert created.display_name == "My Voice"
    assert created.provider_voice == "sapi:Microsoft Zira Desktop"
    assert "consent" in created.license.lower()

    fetched = tts.get_voice(created.id)
    assert fetched is not None and fetched.available is True and fetched.consent_valid is False

    db.save_consent(_consent(voice_id=created.id))
    fetched = tts.get_voice(created.id)
    assert fetched.consent_valid is True
    listed = {v.id: v for v in tts.list_voices()}
    assert listed[created.id].consent_valid is True

    unavailable = tts.create_custom_voice(
        display_name="Missing", provider_voice="sapi:Microsoft Nobody", language="en"
    )
    assert tts.get_voice(unavailable.id).available is False
    assert tts.get_voice("does-not-exist") is None


def test_resolve_provider_modes(monkeypatch):
    project = make_project(tts_provider="auto")
    monkeypatch.setattr(tts, "sapi_installed_voices", lambda refresh=False: ["Microsoft Zira Desktop"])
    monkeypatch.setattr(tts, "edge_importable", lambda: False)
    assert tts.resolve_provider(project) == "sapi"
    project.tts_provider = "placeholder"
    assert tts.resolve_provider(project) == "placeholder"
    project.tts_provider = "sapi"
    assert tts.resolve_provider(project) == "sapi"
    project.tts_provider = "edge"
    with pytest.raises(tts.TTSError, match="edge-tts"):
        tts.resolve_provider(project)

    monkeypatch.setattr(tts, "sapi_installed_voices", lambda refresh=False: [])
    monkeypatch.setattr(tts, "edge_importable", lambda: False)
    project.tts_provider = "auto"
    assert tts.resolve_provider(project) == "placeholder"
    project.tts_provider = "sapi"
    with pytest.raises(tts.TTSError, match="no Windows speech voices"):
        tts.resolve_provider(project)

    monkeypatch.setattr(tts, "edge_importable", lambda: True)
    project.tts_provider = "edge"
    assert tts.resolve_provider(project) == "edge"
    project.tts_provider = "auto"
    assert tts.resolve_provider(project) == "edge"


def test_default_voice_for_and_resolve_voice(monkeypatch):
    project = make_project(tts_provider="auto")
    monkeypatch.setattr(tts, "sapi_installed_voices", lambda refresh=False: ["Microsoft Irina Desktop", "Microsoft Zira Desktop"])
    monkeypatch.setattr(tts, "edge_importable", lambda: False)
    assert tts.default_voice_for(project, "en").id == "sapi:zira"
    assert tts.default_voice_for(project, "ru").id == "sapi:irina"

    placeholder_voice = tts.default_voice_for(project, "en", provider="placeholder")
    assert placeholder_voice.id == "placeholder:tone"
    assert placeholder_voice.language == "en"
    ru_placeholder = tts.default_voice_for(project, "ru", provider="placeholder")
    assert ru_placeholder.id == "placeholder:tone" and ru_placeholder.language == "ru"

    # No SAPI voices: default falls back to Edge when importable, else placeholder.
    monkeypatch.setattr(tts, "sapi_installed_voices", lambda refresh=False: [])
    monkeypatch.setattr(tts, "edge_importable", lambda: True)
    assert tts.default_voice_for(project, "en", provider="sapi").id.startswith("edge:en-")
    monkeypatch.setattr(tts, "edge_importable", lambda: False)
    fallback = tts.default_voice_for(project, "en")
    assert fallback.id == "placeholder:tone" and fallback.language == "en"

    slot = make_slot("s1", 0.0, 1.0, text="fuck", action="dub", clean_action="bleep", dub_text="hello")
    assert tts.resolve_voice(project, slot).provider == "placeholder"

    slot.voice_id = "custom:nope"
    with pytest.raises(tts.TTSError, match="was not found"):
        tts.resolve_voice(project, slot)

    slot.voice_id = "sapi:zira"  # not installed under the current monkeypatch
    with pytest.raises(tts.TTSError, match="not available"):
        tts.resolve_voice(project, slot)


def test_placeholder_synthesis_cache_and_concurrency():
    # English copy of the placeholder tone (default_voice_for returns this for EN spans).
    voice = tts.get_voice("placeholder:tone").model_copy(update={"language": "en"})
    path1, cached1 = tts.synthesize_take(voice, "Hello there, world!", 0)
    assert cached1 is False
    assert path1.exists() and path1.parent == config.TTS_CACHE_DIR
    with wave.open(str(path1), "rb") as w:
        assert w.getnchannels() == 2
        assert w.getframerate() == 48000
        assert w.getsampwidth() == 2
    # 4 syllables at 4.1 syll/s = 0.9756 s placeholder tone.
    assert ffmpeg.wav_duration(path1) == pytest.approx(4 / 4.1, abs=0.01)

    path2, cached2 = tts.synthesize_take(voice, "Hello there, world!", 0)
    assert cached2 is True and path2 == path1

    path3, cached3 = tts.synthesize_take(voice, "Hello there, world!", 16)
    assert cached3 is False and path3 != path1

    stats = cache.stats()
    assert stats["tts_entries"] == 2
    assert stats["tts_synthesized"] == 2
    assert stats["tts_hits"] == 1
    assert stats["tts_misses"] == 2

    with pytest.raises(tts.TTSError, match="empty text"):
        tts.synthesize_take(voice, "   ", 0)

    before = cache.stats()
    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(lambda _i: tts.synthesize_take(voice, "Parallel take test", 0), range(8)))
    paths = {p for p, _ in results}
    assert len(paths) == 1
    flags = [hit for _, hit in results]
    assert flags.count(False) == 1
    assert flags.count(True) == 7
    after = cache.stats()
    assert after["tts_synthesized"] == before["tts_synthesized"] + 1
    assert after["tts_hits"] == before["tts_hits"] + 7
    assert list(config.TTS_CACHE_DIR.glob("*.tmp.wav")) == []


def test_fit_slot_audio_natural_short_fitted_and_too_long():
    project = make_project(tts_provider="placeholder")
    voice = tts.default_voice_for(project, "en", provider="placeholder")
    assert voice.id == "placeholder:tone" and voice.language == "en"
    pdir = config.PROJECTS_DIR / "p_fit"
    pdir.mkdir(parents=True, exist_ok=True)
    text = "Hello there world"  # 4 syllables -> 0.9756 s in the placeholder voice

    natural = tts.fit_slot_audio(project, make_slot("n1", 0.0, 1.0, text=text), voice, text, "final", pdir)
    assert natural.status == "natural"
    assert natural.tempo == 1.0
    assert natural.chosen_rate_pct == 0
    assert natural.provider == "placeholder"
    assert natural.voice_id == "placeholder:tone"
    assert natural.slot_duration == 1.0
    assert natural.overflow == 0.0
    assert natural.first_candidate_fit is True
    assert len(natural.takes) == 1 and natural.takes[0].rate_pct == 0
    assert natural.takes[0].cache_hit is False
    assert natural.cache_hits == 0
    assert natural.audio_file.startswith("takes/") and natural.audio_file.endswith(".wav")
    fitted_path = pdir / natural.audio_file
    assert fitted_path.exists()
    assert ffmpeg.wav_duration(fitted_path) == pytest.approx(natural.natural_duration, abs=0.01)

    # Identical text in a differently named slot reuses the cached take.
    again = tts.fit_slot_audio(project, make_slot("n2", 0.0, 1.0, text=text), voice, text, "final", pdir)
    assert again.takes[0].cache_hit is True
    assert again.cache_hits == 1
    assert again.audio_file != natural.audio_file
    assert (pdir / again.audio_file).exists()

    short = tts.fit_slot_audio(project, make_slot("sh", 0.0, 3.0, text=text), voice, text, "final", pdir)
    assert short.status == "short"
    assert short.tempo == 1.0
    assert short.first_candidate_fit is True
    assert short.takes[0].penalty == pytest.approx(0.7348, abs=0.001)

    fitted = tts.fit_slot_audio(project, make_slot("ft", 0.0, 0.93, text=text), voice, text, "final", pdir)
    assert fitted.status == "fitted"
    assert 1.0 < fitted.tempo <= tts.MAX_STRETCH
    assert fitted.overflow == 0.0
    assert fitted.first_candidate_fit is True
    fitted_dur = ffmpeg.wav_duration(pdir / fitted.audio_file)
    assert fitted_dur <= 0.95  # trimmed inside the slot
    assert fitted_dur >= 0.85

    draft = tts.fit_slot_audio(project, make_slot("tl1", 0.0, 0.4, text=text), voice, text, "draft", pdir)
    assert draft.status == "too_long"
    assert draft.tempo == tts.MAX_STRETCH
    assert draft.overflow == pytest.approx(0.5356, abs=0.002)
    assert draft.first_candidate_fit is False
    assert [t.rate_pct for t in draft.takes] == [0, 32]
    assert all(t.status == "too_long" for t in draft.takes)
    assert draft.chosen_rate_pct == 0  # placeholder ignores rate, so the base take ties and wins
    assert draft.cache_hits == sum(1 for t in draft.takes if t.cache_hit)
    trimmed_dur = ffmpeg.wav_duration(pdir / draft.audio_file)
    assert 0.35 <= trimmed_dur <= 0.45

    final = tts.fit_slot_audio(project, make_slot("tl2", 0.0, 0.35, text=text), voice, text, "final", pdir)
    assert final.status == "too_long"
    assert [t.rate_pct for t in final.takes] == [0, 16, 32]
    assert final.overflow == pytest.approx(0.5906, abs=0.002)
    assert final.first_candidate_fit is False
    assert final.cache_hits == sum(1 for t in final.takes if t.cache_hit)
