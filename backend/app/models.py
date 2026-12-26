"""Pydantic request/response schemas for CineForge AI API."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

InputMode = Literal["idea", "synopsis", "script"]
QualityTier = Literal["animatic", "full_video"]
AspectRatio = Literal["16:9", "2.39:1", "9:16"]
CameraMotion = Literal["zoom_in", "zoom_out", "pan_left", "pan_right", "static"]


class EstimateRequest(BaseModel):
    length_preset: str = "trailer_1m"
    quality_tier: QualityTier = "animatic"
    gpu_count: int = Field(default=1, ge=1, le=32)
    execution_mode: str = "simulator"


class EstimateResponse(BaseModel):
    length_preset: str
    quality_tier: str
    chapters: int
    scenes: int
    total_shots: int
    estimated_runtime_min: float
    estimated_render_minutes: float
    estimated_vram_gb: int
    estimated_disk_mb: int
    estimated_cloud_gpu_usd: float
    notes: list[str]


class CreateProjectRequest(BaseModel):
    input_mode: InputMode = "idea"
    input_text: str = Field(..., min_length=2, max_length=60000)
    title_hint: str | None = None
    length_preset: str = "trailer_1m"
    quality_tier: QualityTier = "animatic"
    aspect_ratio: AspectRatio = "16:9"
    style_preset: str = "korean_noir"
    language: str = "ko"
    burn_subtitles: bool = True
    auto_start: bool = True


class ShotUpdateRequest(BaseModel):
    prompt_ko: str | None = None
    prompt_en: str | None = None
    negative_prompt_en: str | None = None
    dialogue_text: str | None = None
    speaker_character_id: str | None = None
    camera_motion: CameraMotion | None = None
    seed: int | None = None
    duration_sec: float | None = Field(default=None, ge=2.0, le=20.0)
    render_tier: QualityTier | None = None
    chain_from_prev_frame: bool | None = None
    auto_translate_prompt: bool = True


class AddShotRequest(BaseModel):
    prompt_ko: str = Field(..., min_length=2, max_length=2000)
    dialogue_text: str = ""
    speaker_character_id: str | None = None
    shot_type: str = "medium"
    camera_motion: CameraMotion = "zoom_in"
    duration_sec: float = Field(default=5.5, ge=2.0, le=20.0)
    render_tier: QualityTier | None = None
    insert_after_shot_id: str | None = None


class ReorderShotsRequest(BaseModel):
    shot_ids: list[str] = Field(..., min_length=1)


class CharacterUpdateRequest(BaseModel):
    name: str | None = None
    role: str | None = None
    bio_ko: str | None = None
    visual_dna_en: str | None = None
    voice_id: str | None = None
    seed: int | None = None


class UpgradeTierRequest(BaseModel):
    chapter_id: str | None = None
    scene_id: str | None = None
    shot_ids: list[str] | None = None


class ComfyNodeConfig(BaseModel):
    id: str
    name: str
    url: str
    enabled: bool = True
    max_concurrency: int = Field(default=1, ge=1, le=8)


class WorkflowUpdateRequest(BaseModel):
    template: dict[str, Any]
    node_mappings: dict[str, Any] | None = None


class TestUrlRequest(BaseModel):
    url: str | None = None
    base_url: str | None = None
    api_key: str | None = None
    model: str | None = None
    text: str | None = None
    voice_id: str | None = None
