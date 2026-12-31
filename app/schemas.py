"""Request bodies accepted by the HTTP API."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from .models import CleanAction, SlotAction, VideoEncoder


class ProjectPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str | None = None
    description: str | None = None
    tags: list[str] | None = None
    mode: Literal["annotate", "clean"] | None = None
    language_hint: Literal["auto", "ru", "en"] | None = None
    default_clean_action: CleanAction | None = None
    rights_confirmed: bool | None = None
    age_restricted: bool | None = None
    labels: list[str] | None = None
    target_lufs: float | None = Field(default=None, ge=-30.0, le=-5.0)
    max_true_peak: float | None = Field(default=None, ge=-6.0, le=0.0)


class SlotPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: SlotAction | None = None
    clean_action: CleanAction | None = None
    approved: bool | None = None
    notes: str | None = None
    start: float | None = None
    end: float | None = None
    text: str | None = None
    context: str | None = None
    severity: int | None = Field(default=None, ge=1, le=4)
    language: Literal["ru", "en"] | None = None


class ManualSlotCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    start: float = Field(ge=0)
    end: float = Field(gt=0)
    text: str = ""
    context: str = ""
    language: Literal["ru", "en"] = "en"
    severity: int = Field(default=2, ge=1, le=4)
    action: SlotAction = "mute"
    clean_action: CleanAction | None = None
    notes: str = ""
    speaker: str | None = None


class ApproveRequest(BaseModel):
    approved: bool = True
    approved_by: str = "Reviewer"
    note: str = ""


class RenderRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    # The client can request a local dialog, never supply a filesystem path.
    choose_destination: bool = False
    keep_stems: bool = True
    ui_language: Literal["en", "ru"] = "en"
    variant: Literal["edited", "clean", "adult"] = "clean"
    quality: Literal["draft", "final"] = "final"
    container: Literal["auto", "mp4", "mov", "webm"] = "auto"
    video_encoder: VideoEncoder = "copy"
