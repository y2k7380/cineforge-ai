"""Upfront runtime, VRAM, disk, and GPU time/cost estimation."""

from __future__ import annotations

from app.config import LENGTH_PRESETS
from app.models import EstimateResponse


def estimate_production(
    length_preset: str,
    quality_tier: str,
    gpu_count: int = 1,
    execution_mode: str = "simulator",
) -> EstimateResponse:
    preset = LENGTH_PRESETS.get(length_preset) or LENGTH_PRESETS["trailer_1m"]
    chapters = int(preset["chapters"])
    scenes = chapters * int(preset["scenes_per_chapter"])
    total_shots = scenes * int(preset["shots_per_scene"])
    avg_shot_sec = float(preset["avg_shot_sec"])
    runtime_min = round((total_shots * avg_shot_sec) / 60.0, 1)
    safe_gpus = max(1, gpu_count)

    notes: list[str] = []

    if execution_mode == "simulator":
        per_shot_render_sec = 2.8 if quality_tier == "animatic" else 3.2
        render_min = round((total_shots * per_shot_render_sec) / 60.0, 1)
        vram_gb = 0
        disk_mb = int(total_shots * 3.5 + chapters * 4)
        cloud_usd = 0.0
        notes.append("시뮬레이터 모드: GPU 없이 즉시 MP4·음성·BGM·자막 파이프라인을 검증합니다.")
        if total_shots > 30:
            notes.append("테스트 시에는 '1분 트레일러(6샷)' 프리셋을 권장합니다.")
    elif quality_tier == "animatic":
        # Flux keyframe (~9s) + TTS (~1.5s) + FFmpeg (~2s) per shot
        per_shot_sec = 12.5
        render_min = round((total_shots * per_shot_sec) / 60.0 / safe_gpus, 1)
        vram_gb = 16
        disk_mb = int(total_shots * 5 + chapters * 8)
        cloud_usd = round((render_min / 60.0) * safe_gpus * 0.69, 2)  # RTX 4090 ref $/hr
        notes.append("애니매틱 프리뷰: 키프레임+모션으로 빠르게 전체 서사와 대사·BGM을 완성합니다.")
        notes.append("완성 후 마음에 드는 씬이나 영화 전체를 1클릭으로 풀 AI 비디오로 업그레이드할 수 있습니다.")
    else:
        # Flux keyframe (~9s) + Wan I2V (~65s) + TTS/FFmpeg (~4s) per shot
        per_shot_sec = 78.0
        render_min = round((total_shots * per_shot_sec) / 60.0 / safe_gpus, 1)
        vram_gb = 24
        disk_mb = int(total_shots * 16 + chapters * 25)
        cloud_usd = round((render_min / 60.0) * safe_gpus * 0.69, 2)
        notes.append("풀 AI 비디오(Wan I2V): 캐릭터·장소 레퍼런스 시트 및 직전 프레임 체이닝이 적용됩니다.")
        if total_shots >= 180 and safe_gpus == 1:
            notes.append("장편 제작 시 ComfyUI GPU 노드를 2대 이상 연결하면 병렬 큐로 시간이 단축됩니다.")
        notes.append("특정 샷이 반복 실패하면 자동으로 애니매틱 컷으로 폴백해 장편 전체가 중단 없이 완성됩니다.")

    if chapters >= 6:
        notes.append(f"{chapters}개 챕터별로 LLM 대본을 분할 확장해 장편 컨텍스트 초과를 방지합니다.")

    return EstimateResponse(
        length_preset=preset["id"],
        quality_tier=quality_tier,
        chapters=chapters,
        scenes=scenes,
        total_shots=total_shots,
        estimated_runtime_min=runtime_min,
        estimated_render_minutes=max(0.2, render_min),
        estimated_vram_gb=vram_gb,
        estimated_disk_mb=max(10, disk_mb),
        estimated_cloud_gpu_usd=cloud_usd,
        notes=notes,
    )
