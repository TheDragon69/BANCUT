"""Request bodies accepted by the HTTP API."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, field_validator

from .models import CleanAction, SlotAction, VideoEncoder


class ProjectPatch(BaseModel):
    title: str | None = None
    description: str | None = None
    tags: list[str] | None = None
    mode: Literal["annotate", "dub", "clean"] | None = None
    language_hint: Literal["auto", "ru", "en"] | None = None
    default_clean_action: CleanAction | None = None
    tts_provider: Literal["auto", "sapi", "edge", "placeholder"] | None = None
    rights_confirmed: bool | None = None
    age_restricted: bool | None = None
    labels: list[str] | None = None
    target_lufs: float | None = Field(default=None, ge=-30.0, le=-5.0)
    max_true_peak: float | None = Field(default=None, ge=-6.0, le=0.0)


class SlotPatch(BaseModel):
    action: SlotAction | None = None
    clean_action: CleanAction | None = None
    clean_text: str | None = None
    dub_text: str | None = None
    voice_id: str | None = None
    approved: bool | None = None
    notes: str | None = None
    start: float | None = None
    end: float | None = None
    text: str | None = None
    context: str | None = None
    severity: int | None = Field(default=None, ge=1, le=4)
    language: Literal["ru", "en"] | None = None


class ManualSlotCreate(BaseModel):
    start: float = Field(ge=0)
    end: float = Field(gt=0)
    text: str = ""
    context: str = ""
    language: Literal["ru", "en"] = "en"
    severity: int = Field(default=2, ge=1, le=4)
    action: SlotAction = "insert"
    clean_action: CleanAction | None = None
    clean_text: str = ""
    dub_text: str = ""
    voice_id: str | None = None
    notes: str = ""
    speaker: str | None = None


class ApproveRequest(BaseModel):
    approved: bool = True
    approved_by: str = "Reviewer"
    note: str = ""


class RenderRequest(BaseModel):
    # The client can request a local dialog, never supply a filesystem path.
    choose_destination: bool = False
    ui_language: Literal["en", "ru"] = "en"
    variant: Literal["edited", "clean", "adult"] = "clean"
    quality: Literal["draft", "final"] = "final"
    container: Literal["auto", "mp4", "mov", "webm"] = "auto"
    video_encoder: VideoEncoder = "copy"


class VoiceCreate(BaseModel):
    display_name: str = Field(min_length=1, max_length=80)
    provider_voice: str = Field(min_length=1, max_length=160)
    language: Literal["ru", "en"]
    gender: Literal["male", "female", "neutral"] = "neutral"
    style: str = "neutral"
    description: str = ""
    requires_consent: bool = True

    @field_validator("display_name", "provider_voice", mode="before")
    @classmethod
    def _strip(cls, value: object) -> object:
        # Strip before length validation so whitespace-only values are rejected.
        return value.strip() if isinstance(value, str) else value


class ConsentCreate(BaseModel):
    signer: str = Field(min_length=1, max_length=120)
    subject: str = Field(min_length=1, max_length=120)
    scope: str = Field(min_length=1, max_length=500)
    evidence: str = ""
    signed_at: str | None = None
    expires_at: str | None = None
    notes: str = ""
