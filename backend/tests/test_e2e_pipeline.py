"""End-to-end pipeline test: full film generation, ffprobe validation, surgical regen, tier upgrade, and fallback."""

from __future__ import annotations

import asyncio
import json
import os
import tempfile
from pathlib import Path

import pytest

# Isolate test DB & media directory before importing app modules
_TMP_DIR = Path(tempfile.mkdtemp(prefix="cineforge_test_"))
os.environ["CINEFORGE_DATA_DIR"] = str(_TMP_DIR)

from app.config import PROJECTS_DIR
from app.db import fetch_project_detail, get_db, init_db, new_id, save_settings, utc_now
from app.pipeline.orchestrator import pipeline_manager


async def _ffprobe_json(path: Path) -> dict:
    proc = await asyncio.create_subprocess_exec(
        "ffprobe",
        "-v",
        "error",
        "-show_format",
        "-show_streams",
        "-of",
        "json",
        str(path),
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    stdout, stderr = await proc.communicate()
    assert proc.returncode == 0, f"ffprobe failed: {stderr.decode()}"
    return json.loads(stdout.decode())


@pytest.mark.asyncio
async def test_full_e2e_movie_pipeline_and_surgical_edit() -> None:
    await init_db()
    # Use procedural TTS during automated test for fast deterministic offline verification
    await save_settings(
        {
            "execution_mode": "simulator",
            "llm": {"mode": "simulator"},
            "tts": {"mode": "procedural", "timeout_sec": 5.0},
            "bgm": {"mode": "procedural", "volume": 0.22},
        }
    )

    pid = new_id("mov")
    now = utc_now()
    async with get_db() as conn:
        await conn.execute(
            """
            INSERT INTO projects (
                id, title, logline, input_mode, input_text, length_preset, quality_tier,
                aspect_ratio, style_preset, language, burn_subtitles, status, current_stage,
                progress_pct, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'ko', 1, 'created', 'idle', 0.0, ?, ?)
            """,
            (
                pid,
                "빗속의 전당포",
                "기억을 파는 전당포의 마지막 손님",
                "idea",
                "빗속의 서울 을지로, 기억을 파는 전당포에 잃어버린 어젯밤을 찾으러 온 의뢰인이 나타난다.",
                "trailer_1m",
                "animatic",
                "16:9",
                "korean_noir",
                now,
                now,
            ),
        )
        await conn.commit()

    # 1. Run full one-click pipeline
    await pipeline_manager._run_full_pipeline(pid)
    project = await fetch_project_detail(pid)
    assert project is not None
    assert project["status"] == "completed", f"Unexpected status: {project['status']} ({project.get('error_message')})"
    assert len(project["characters"]) >= 3
    assert len(project["locations"]) >= 3
    assert len(project["chapters"]) == 1
    assert project["stats"]["shots"] == 6

    pdir = PROJECTS_DIR / pid
    ch_mp4 = pdir / project["chapters"][0]["video_path"]
    master_mp4 = pdir / project["master_video_path"]
    master_srt = pdir / project["master_srt_path"]
    master_vtt = pdir / project["master_vtt_path"]

    assert ch_mp4.exists() and ch_mp4.stat().st_size > 10_000
    assert master_mp4.exists() and master_mp4.stat().st_size > 10_000
    assert master_srt.exists() and len(master_srt.read_text(encoding="utf-8").strip()) > 30
    assert master_vtt.exists() and "WEBVTT" in master_vtt.read_text(encoding="utf-8")

    probe = await _ffprobe_json(master_mp4)
    codecs = {s["codec_type"]: s["codec_name"] for s in probe["streams"]}
    assert codecs.get("video") == "h264"
    assert codecs.get("audio") == "aac"
    duration = float(probe["format"]["duration"])
    assert duration > 15.0, f"Expected movie duration > 15s, got {duration}"

    # 2. Surgical single-shot regeneration (other shots untouched!)
    all_shots = [sh for ch in project["chapters"] for sc in ch["scenes"] for sh in sc["shots"]]
    shot_0 = all_shots[0]
    shot_1 = all_shots[1]
    assert shot_0["version"] == 1
    old_master_mtime = master_mp4.stat().st_mtime_ns

    updated = await pipeline_manager.regenerate_shot(
        pid,
        shot_0["id"],
        updates={
            "prompt_ko": "붉은 네온이 번지는 전당포 창가, 비를 맞는 주인공 클로즈업",
            "dialogue_text": "다시 돌아왔군요. 이번에는 진짜 기억을 돌려드릴게요.",
            "seed": 7777,
        },
    )
    assert updated["version"] == 2
    assert updated["seed"] == 7777
    assert "진짜 기억" in master_srt.read_text(encoding="utf-8")
    assert master_mp4.stat().st_mtime_ns >= old_master_mtime

    after_project = await fetch_project_detail(pid)
    after_shots = [sh for ch in after_project["chapters"] for sc in ch["scenes"] for sh in sc["shots"]]
    shot_1_after = next(s for s in after_shots if s["id"] == shot_1["id"])
    assert shot_1_after["version"] == 1, "Unrelated shot must remain untouched!"

    # 3. Graceful fallback simulation on a single shot promoted to full_video
    await pipeline_manager.regenerate_shot(
        pid,
        shot_1["id"],
        updates={"render_tier": "full_video"},
        simulate_video_error=True,
    )
    fb_project = await fetch_project_detail(pid)
    assert fb_project["stats"]["fallback_shots"] == 1

    # 4. Retry fallback shots recovers cleanly
    requeued = await pipeline_manager.retry_fallback_shots(pid)
    assert requeued == 1
    # Wait for background task launched by retry_fallback_shots
    if pid in pipeline_manager._tasks:
        await pipeline_manager._tasks[pid]
    recovered = await fetch_project_detail(pid)
    assert recovered["status"] == "completed"
    assert recovered["stats"]["fallback_shots"] == 0

    # 5. Scene-level Animatic → Full AI Video upgrade
    first_scene_id = recovered["chapters"][0]["scenes"][0]["id"]
    upgraded_cnt = await pipeline_manager.upgrade_to_full_video(pid, scene_id=first_scene_id)
    assert upgraded_cnt == 3
    if pid in pipeline_manager._tasks:
        await pipeline_manager._tasks[pid]
    final_proj = await fetch_project_detail(pid)
    sc0_shots = final_proj["chapters"][0]["scenes"][0]["shots"]
    assert all(s["render_tier"] == "full_video" and s["status"] == "done" for s in sc0_shots)
