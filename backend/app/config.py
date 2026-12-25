"""Application paths, presets, fonts, and default settings for CineForge AI."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

BACKEND_ROOT = Path(__file__).resolve().parent.parent
PROJECT_ROOT = BACKEND_ROOT.parent
DATA_DIR = Path(os.environ.get("CINEFORGE_DATA_DIR", str(PROJECT_ROOT / "data")))
DB_PATH = DATA_DIR / "cineforge.db"
PROJECTS_DIR = DATA_DIR / "projects"
WORKFLOWS_DIR = Path(__file__).resolve().parent / "workflows"
FRONTEND_DIST_DIR = PROJECT_ROOT / "frontend" / "dist"

FONT_SANS_KR = "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"
FONT_SERIF_KR = "/usr/share/fonts/opentype/noto/NotoSerifCJK-Bold.ttc"

DEFAULT_FPS = 24
DEFAULT_AUDIO_SAMPLE_RATE = 48000
DEFAULT_AUDIO_CHANNELS = 2

ASPECT_RATIOS: dict[str, dict[str, Any]] = {
    "16:9": {
        "label": "16:9 와이드스크린 (1280×720)",
        "width": 1280,
        "height": 720,
    },
    "2.39:1": {
        "label": "2.39:1 시네마스코프 (1280×536)",
        "width": 1280,
        "height": 536,
    },
    "9:16": {
        "label": "9:16 세로 숏폼 (720×1280)",
        "width": 720,
        "height": 1280,
    },
}

LENGTH_PRESETS: dict[str, dict[str, Any]] = {
    "trailer_1m": {
        "id": "trailer_1m",
        "label": "1분 트레일러 (테스트 추천)",
        "short_label": "1분",
        "target_minutes": 1,
        "chapters": 1,
        "scenes_per_chapter": 2,
        "shots_per_scene": 3,
        "avg_shot_sec": 6.0,
        "description": "빠른 파이프라인 검증 및 컨셉 확인용 (1챕터 · 2씬 · 6샷)",
    },
    "short_5m": {
        "id": "short_5m",
        "label": "5분 단편영화",
        "short_label": "5분",
        "target_minutes": 5,
        "chapters": 2,
        "scenes_per_chapter": 3,
        "shots_per_scene": 5,
        "avg_shot_sec": 10.0,
        "description": "기승전결이 살아있는 짧은 극영화 (2챕터 · 6씬 · 30샷)",
    },
    "mid_15m": {
        "id": "mid_15m",
        "label": "15분 중편영화",
        "short_label": "15분",
        "target_minutes": 15,
        "chapters": 3,
        "scenes_per_chapter": 4,
        "shots_per_scene": 6,
        "avg_shot_sec": 12.5,
        "description": "단편영화제 출품 규모의 서사 (3챕터 · 12씬 · 72샷)",
    },
    "feature_60m": {
        "id": "feature_60m",
        "label": "60분 장편영화",
        "short_label": "60분",
        "target_minutes": 60,
        "chapters": 6,
        "scenes_per_chapter": 6,
        "shots_per_scene": 10,
        "avg_shot_sec": 10.0,
        "description": "챕터 단위 LLM 분할 생성 장편 (6챕터 · 36씬 · 360샷)",
    },
    "feature_90m": {
        "id": "feature_90m",
        "label": "90분 극장판 장편",
        "short_label": "90분",
        "target_minutes": 90,
        "chapters": 9,
        "scenes_per_chapter": 6,
        "shots_per_scene": 10,
        "avg_shot_sec": 10.0,
        "description": "표준 극장 상영 러닝타임 (9챕터 · 54씬 · 540샷)",
    },
    "epic_120m": {
        "id": "epic_120m",
        "label": "120분 대작 장편",
        "short_label": "120분",
        "target_minutes": 120,
        "chapters": 12,
        "scenes_per_chapter": 6,
        "shots_per_scene": 10,
        "avg_shot_sec": 10.0,
        "description": "멀티 GPU 노드 병렬 권장 대작 (12챕터 · 72씬 · 720샷)",
    },
}

STYLE_PRESETS: dict[str, dict[str, Any]] = {
    "cinematic_live": {
        "id": "cinematic_live",
        "label": "시네마틱 실사",
        "description": "35mm 필름 그레인, 자연스러운 조명과 얕은 피사계 심도",
        "prompt_suffix_en": (
            "photorealistic cinema still, shot on ARRI Alexa 35, 35mm anamorphic lens, "
            "natural dramatic lighting, subtle film grain, shallow depth of field, movie color grading"
        ),
        "negative_prompt_en": (
            "cartoon, anime, blurry, deformed face, extra limbs, watermark, text overlay, low resolution, oversaturated"
        ),
        "palette": {
            "sky_top": "#16202e",
            "sky_bottom": "#42332a",
            "accent": "#e09a43",
            "shadow": "#0c0d10",
            "highlight": "#f2e2c4",
            "fog": "#354050",
        },
    },
    "korean_noir": {
        "id": "korean_noir",
        "label": "한국 누아르",
        "description": "빗방울, 젖은 아스팔트, 네온 반사와 짙은 콘트라스트",
        "prompt_suffix_en": (
            "Korean neo-noir thriller film still, rain-slicked Seoul alley, tungsten sodium streetlamps, "
            "deep moody shadows, high contrast chiaroscuro, wet reflections, 50mm lens, cinematic fog"
        ),
        "negative_prompt_en": (
            "bright cheerful daylight, cartoon, flat lighting, blurry, distorted anatomy, watermark, subtitles"
        ),
        "palette": {
            "sky_top": "#0b1118",
            "sky_bottom": "#232a36",
            "accent": "#d97b38",
            "shadow": "#06080b",
            "highlight": "#9ec0d8",
            "fog": "#1d2633",
        },
    },
    "anime_film": {
        "id": "anime_film",
        "label": "극장판 애니메이션",
        "description": "섬세한 배경 작화, 감성적인 노을빛과 풍부한 대기감",
        "prompt_suffix_en": (
            "high-budget theatrical Japanese-Korean anime film frame, lush hand-painted background art, "
            "golden hour volumetric clouds, expressive cel shading, crisp lineart, atmospheric light shafts"
        ),
        "negative_prompt_en": (
            "photorealistic skin, 3d render, messy sketch, blurry, low quality, extra fingers, watermark, text"
        ),
        "palette": {
            "sky_top": "#1f3557",
            "sky_bottom": "#c97a5b",
            "accent": "#f4b961",
            "shadow": "#151a28",
            "highlight": "#fff1d6",
            "fog": "#5d6884",
        },
    },
    "scifi_cyberpunk": {
        "id": "scifi_cyberpunk",
        "label": "SF 사이버펑크",
        "description": "미래 도시 메가스트럭처, 청록빛 홀로그램과 금속 질감",
        "prompt_suffix_en": (
            "hard sci-fi cyberpunk cinema frame, monumental brutalist architecture, volumetric teal and amber light beams, "
            "sleek metallic textures, atmospheric haze, ultra-detailed futuristic set design, IMAX composition"
        ),
        "negative_prompt_en": (
            "medieval, fantasy, cartoon, blurry, bad perspective, watermark, text, noisy artifacts"
        ),
        "palette": {
            "sky_top": "#08141c",
            "sky_bottom": "#193843",
            "accent": "#43b5a0",
            "shadow": "#05090d",
            "highlight": "#e6a856",
            "fog": "#142f3a",
        },
    },
    "webtoon_drama": {
        "id": "webtoon_drama",
        "label": "웹툰 일러스트",
        "description": "선명한 인물 표현, 부드러운 색채 대비의 감성 드라마",
        "prompt_suffix_en": (
            "premium Korean webtoon drama illustration, clean expressive linework, soft painterly shading, "
            "warm cinematic backlight, romantic urban mood, high resolution digital painting"
        ),
        "negative_prompt_en": (
            "photo, harsh noise, distorted face, extra hands, speech bubble, watermark, lowres, messy lines"
        ),
        "palette": {
            "sky_top": "#2b2833",
            "sky_bottom": "#8c6154",
            "accent": "#ebad5c",
            "shadow": "#18151d",
            "highlight": "#f9ebd4",
            "fog": "#594847",
        },
    },
}

KOREAN_VOICES: list[dict[str, str]] = [
    {"id": "ko-KR-InJoonNeural", "label": "인준 (남성 · 차분한 주연/해설)", "gender": "male"},
    {"id": "ko-KR-SunHiNeural", "label": "선희 (여성 · 선명한 주연)", "gender": "female"},
    {"id": "ko-KR-HyunsuMultilingualNeural", "label": "현수 (남성 · 깊은 중저음)", "gender": "male"},
    {"id": "ko-KR-BongJinNeural", "label": "봉진 (남성 · 묵직한 조연/형사)", "gender": "male"},
    {"id": "ko-KR-GookMinNeural", "label": "국민 (남성 · 젊은 활기)", "gender": "male"},
    {"id": "ko-KR-JiMinNeural", "label": "지민 (여성 · 감성적인 톤)", "gender": "female"},
    {"id": "ko-KR-SeoHyeonNeural", "label": "서현 (여성 · 부드러운 톤)", "gender": "female"},
    {"id": "ko-KR-YuJinNeural", "label": "유진 (여성 · 긴장감 있는 또렷함)", "gender": "female"},
]

CAMERA_MOTIONS: list[dict[str, str]] = [
    {"id": "zoom_in", "label": "서서히 줌인 (Push In)"},
    {"id": "zoom_out", "label": "서서히 줌아웃 (Pull Back)"},
    {"id": "pan_right", "label": "오른쪽 패닝 (Pan Right)"},
    {"id": "pan_left", "label": "왼쪽 패닝 (Pan Left)"},
    {"id": "static", "label": "고정 샷 (Static Tripod)"},
]

WORKFLOW_NAMES: list[dict[str, str]] = [
    {
        "name": "flux_character_sheet",
        "label": "캐릭터 레퍼런스 시트 (Flux)",
        "description": "인물의 외형·의상 일관성을 고정하는 기준 시트를 생성합니다.",
        "task_type": "image",
    },
    {
        "name": "flux_shot_keyframe_ref",
        "label": "샷 키프레임 (Flux + 레퍼런스)",
        "description": "캐릭터·장소 레퍼런스를 반영해 샷의 시작 키프레임을 생성합니다.",
        "task_type": "image",
    },
    {
        "name": "wan_i2v",
        "label": "Image-to-Video (Wan I2V)",
        "description": "키프레임 또는 직전 샷 마지막 프레임을 AI 동영상으로 변환합니다.",
        "task_type": "video",
    },
    {
        "name": "comfy_bgm_acestep",
        "label": "씬 배경음악 (ACE-Step 오디오)",
        "description": "씬 분위기 프롬프트에 맞는 스테레오 BGM 트랙을 생성합니다.",
        "task_type": "audio",
    },
    {
        "name": "lipsync_optional",
        "label": "립싱크 확장 슬롯 (선택)",
        "description": "클립과 대사 음성을 입력받아 립싱크를 적용할 때 사용합니다.",
        "task_type": "video",
    },
]


def ensure_directories() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    PROJECTS_DIR.mkdir(parents=True, exist_ok=True)
    WORKFLOWS_DIR.mkdir(parents=True, exist_ok=True)


def load_default_workflow(name: str) -> dict[str, Any]:
    path = WORKFLOWS_DIR / f"{name}.json"
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def default_settings() -> dict[str, Any]:
    return {
        "execution_mode": "simulator",  # "simulator" | "live_gpu"
        "llm": {
            "mode": "simulator",  # "simulator" | "openai_compat"
            "base_url": "http://localhost:11434/v1",
            "api_key": "",
            "model": "qwen2.5:14b",
            "temperature": 0.7,
        },
        "comfyui_nodes": [
            {
                "id": "node-local-1",
                "name": "로컬 GPU #1 (기본)",
                "url": "http://127.0.0.1:8188",
                "enabled": True,
                "max_concurrency": 1,
            }
        ],
        "tts": {
            "mode": "edge_tts",  # "edge_tts" | "openai_compat" | "procedural"
            "base_url": "http://localhost:8880/v1",
            "api_key": "",
            "model": "kokoro",
            "timeout_sec": 10.0,
        },
        "bgm": {
            "mode": "procedural",  # "procedural" | "comfyui" | "http"
            "http_url": "http://localhost:8090/generate-music",
            "api_key": "",
            "volume": 0.22,
        },
        "defaults": {
            "burn_subtitles": True,
            "max_retries": 2,
            "concurrency": 2,
            "enable_lipsync": False,
        },
    }


def get_resolution(aspect_ratio: str) -> tuple[int, int]:
    info = ASPECT_RATIOS.get(aspect_ratio) or ASPECT_RATIOS["16:9"]
    return int(info["width"]), int(info["height"])
