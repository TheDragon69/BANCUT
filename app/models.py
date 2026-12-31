"""Pydantic schemas shared by the API, the pipeline and the review UI."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

Language = Literal["ru", "en"]
SlotAction = Literal["keep", "mute", "bleep", "substitute", "dub", "insert"]
CleanAction = Literal["keep", "mute", "bleep", "substitute"]
Variant = Literal["edited", "clean", "adult"]
Quality = Literal["draft", "final"]
Container = Literal["mp4", "mov", "webm"]
VideoEncoder = Literal["copy", "h264_nvenc"]


class MediaInfo(BaseModel):
    duration: float = 0.0
    width: int | None = None
    height: int | None = None
    fps: float | None = None
    video_codec: str | None = None
    audio_codec: str | None = None
    sample_rate: int | None = None
    channels: int | None = None
    container: str = "unknown"
    size_bytes: int = 0
    has_video: bool = False
    has_audio: bool = False


class Word(BaseModel):
    word: str
    start: float
    end: float
    cue_id: int | None = None
    speaker: str | None = None


class Cue(BaseModel):
    id: int
    start: float
    end: float
    text: str
    speaker: str | None = None


class Detection(BaseModel):
    id: str
    start: float
    end: float
    text: str
    lemma: str
    language: Language
    severity: int = Field(ge=1, le=4)
    confidence: float = Field(ge=0, le=1)
    category: str = "profanity"
    source: str = "transcript"
    cue_id: int | None = None
    speaker: str | None = None
    reason: str = ""
    suggested_clean: str = ""
    needs_review: bool = False


class PhraseCandidate(BaseModel):
    model_config = ConfigDict(populate_by_name=True, serialize_by_alias=True)

    text: str
    syllables: int
    intensity: int = Field(ge=1, le=4)
    register_: str = Field(default="neutral", alias="register")
    est_duration: float
    fit_score: float = Field(ge=0, le=1)
    tags: list[str] = Field(default_factory=list)
    source: str = "phrase_bank"


class FitTake(BaseModel):
    rate_pct: int
    raw_duration: float
    tempo: float
    status: Literal["natural", "fitted", "short", "too_long"]
    penalty: float
    cache_hit: bool = False


class FitInfo(BaseModel):
    text: str
    provider: str
    voice_id: str
    slot_duration: float
    natural_duration: float
    tempo: float
    status: Literal["natural", "fitted", "short", "too_long"]
    overflow: float = 0.0
    chosen_rate_pct: int = 0
    first_candidate_fit: bool = False
    cache_hits: int = 0
    takes: list[FitTake] = Field(default_factory=list)
    audio_file: str = ""


class Slot(BaseModel):
    id: str
    start: float
    end: float
    text: str
    context: str = ""
    language: Language
    severity: int = Field(default=2, ge=1, le=4)
    confidence: float = Field(default=1.0, ge=0, le=1)
    speaker: str | None = None
    detection_ids: list[str] = Field(default_factory=list)
    source: str = "transcript"
    action: SlotAction = "keep"
    clean_action: CleanAction = "bleep"
    clean_text: str = ""
    dub_text: str = ""
    voice_id: str | None = None
    approved: bool = False
    notes: str = ""
    manual: bool = False
    candidates: list[PhraseCandidate] = Field(default_factory=list)
    fit: FitInfo | None = None

    @property
    def duration(self) -> float:
        return max(0.0, self.end - self.start)


class Job(BaseModel):
    id: str
    project_id: str | None = None
    type: str
    status: Literal["queued", "running", "done", "failed"] = "queued"
    progress: float = 0.0
    message: str = ""
    result: dict | None = None
    error: str | None = None
    created_at: str
    updated_at: str


class QCCheck(BaseModel):
    id: str
    label: str
    status: Literal["pass", "warn", "fail", "skipped"]
    detail: str
    value: float | str | None = None


class QCReport(BaseModel):
    overall: Literal["pass", "warn", "fail"]
    variant: Variant
    quality: Quality
    generated_at: str
    metrics: dict = Field(default_factory=dict)
    checks: list[QCCheck] = Field(default_factory=list)
    spans: list[dict] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


class RenderOutputs(BaseModel):
    video: str | None = None
    srt: str | None = None
    vtt: str | None = None
    stem_original: str | None = None
    stem_inserts: str | None = None
    mix: str | None = None
    qc_json: str | None = None
    qc_md: str | None = None


class RenderRecord(BaseModel):
    id: str
    variant: Variant
    quality: Quality
    container: Container
    video_encoder: VideoEncoder = "copy"
    status: Literal["queued", "running", "done", "failed"] = "queued"
    progress: float = 0.0
    message: str = ""
    error: str | None = None
    provider: str | None = None
    plan_hash: str | None = None
    export_filename: str | None = None
    outputs: RenderOutputs = Field(default_factory=RenderOutputs)
    qc: QCReport | None = None
    created_at: str
    finished_at: str | None = None
    duration_ms: int | None = None


class Project(BaseModel):
    id: str
    title: str
    description: str = ""
    tags: list[str] = Field(default_factory=list)
    mode: Literal["annotate", "dub", "clean"] = "annotate"
    language_hint: Literal["auto", "ru", "en"] = "auto"
    source_filename: str
    source_path: str
    media: MediaInfo | None = None
    status: Literal["uploaded", "analyzing", "review", "rendering", "rendered", "failed"] = "uploaded"
    detections: list[Detection] = Field(default_factory=list)
    slots: list[Slot] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    analysis: dict | None = None
    transcript_filename: str | None = None
    default_clean_action: CleanAction = "bleep"
    tts_provider: Literal["auto", "sapi", "edge", "placeholder"] = "auto"
    approved: bool = False
    approved_by: str | None = None
    approved_at: str | None = None
    approval_hash: str | None = None
    rights_confirmed: bool = False
    age_restricted: bool = False
    labels: list[str] = Field(default_factory=list)
    target_lufs: float = -15.0
    max_true_peak: float = -1.0
    renders: list[RenderRecord] = Field(default_factory=list)
    created_at: str
    updated_at: str


class ProjectSummary(BaseModel):
    id: str
    title: str
    status: str
    mode: str
    duration: float
    detections: int
    slots: int
    approved: bool
    approval_valid: bool
    renders: int
    has_video: bool
    created_at: str
    updated_at: str


class Voice(BaseModel):
    id: str
    display_name: str
    provider: Literal["sapi", "edge", "placeholder", "custom"]
    provider_voice: str
    language: Language
    gender: Literal["male", "female", "neutral"] = "female"
    style: str = "neutral"
    description: str = ""
    requires_consent: bool = False
    builtin: bool = True
    available: bool = True
    quality: Literal["draft", "final", "both"] = "both"
    license: str = ""
    consent_valid: bool | None = None


class Consent(BaseModel):
    id: str
    voice_id: str
    signer: str
    subject: str
    scope: str
    evidence: str = ""
    signed_at: str
    expires_at: str | None = None
    notes: str = ""
    created_at: str


class PreflightItem(BaseModel):
    id: str
    label: str
    status: Literal["pass", "warn", "fail"]
    detail: str
    variants: list[Variant] = Field(default_factory=list)


class PreflightReport(BaseModel):
    generated_at: str
    items: list[PreflightItem] = Field(default_factory=list)
    variants: dict[str, dict] = Field(default_factory=dict)
