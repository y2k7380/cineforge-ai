"""Isolated tests for shot reroll, reorder, add/delete, project thumbnails, and workflow reset."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

import pytest

import app.config as cfg
import app.db as db_mod
import app.pipeline.orchestrator as orch_mod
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
    assert proc.returncode == 0, stderr.decode()
    return json.loads(stdout.decode())


@pytest.mark.asyncio
async def test_usability_shot_ops_and_workflow_reset(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    tmp_db = tmp_path / "test_cineforge.db"
    tmp_projects = tmp_path / "projects"
    tmp_projects.mkdir(parents=True, exist_ok=True)

    monkeypatch.setattr(cfg, "DATA_DIR", tmp_path)
    monkeypatch.setattr(cfg, "DB_PATH", tmp_db)
    monkeypatch.setattr(cfg, "PROJECTS_DIR", tmp_projects)
    monkeypatch.setattr(db_mod, "DB_PATH", tmp_db)
    monkeypatch.setattr(db_mod, "PROJECTS_DIR", tmp_projects)
    monkeypatch.setattr(orch_mod, "PROJECTS_DIR", tmp_projects)

    await db_mod.init_db()
    await db_mod.save_settings(
        {
            "execution_mode": "simulator",
            "llm": {"mode": "simulator"},
            "tts": {"mode": "procedural", "timeout_sec": 5.0},
            "bgm": {"mode": "procedural", "volume": 0.2},
        }
    )

    # Workflow save & reset
    custom_wf = {"1": {"class_type": "CustomNode", "inputs": {"prompt": "{{PROMPT}}"}}}
    await db_mod.save_workflow("wan_i2v", custom_wf)
    wf_custom = await db_mod.get_workflow("wan_i2v")
    assert wf_custom["is_custom"] is True
    assert wf_custom["template"]["1"]["class_type"] == "CustomNode"

    wf_reset = await db_mod.reset_workflow("wan_i2v")
    assert wf_reset["is_custom"] is False
    assert "WanImageToVideo" in json.dumps(wf_reset["template"])

    # Build a 1-chapter / 6-shot movie
    pid = db_mod.new_id("mov")
    now = db_mod.utc_now()
    async with db_mod.get_db() as conn:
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
                "테스트 누아르",
                "사용성 기능 검증용 영화",
                "idea",
                "빗속의 서울 을지로, 기억을 거래하는 전당포 이야기.",
                "trailer_1m",
                "animatic",
                "16:9",
                "korean_noir",
                now,
                now,
            ),
        )
        await conn.commit()

    await pipeline_manager._run_full_pipeline(pid)
    proj = await db_mod.fetch_project_detail(pid)
    assert proj is not None and proj["status"] == "completed"
    assert proj["stats"]["shots"] == 6

    # Check summary includes thumbnail & duration
    summaries = await db_mod.fetch_project_summary_list()
    sm = next(s for s in summaries if s["id"] == pid)
    assert sm["thumbnail_path"] is not None
    assert sm["total_duration_sec"] > 15.0

    scene0 = proj["chapters"][0]["scenes"][0]
    shot0, shot1, shot2 = scene0["shots"]
    pdir = tmp_projects / pid

    # 1. Reroll shot #1
    old_seed = shot0["seed"]
    rerolled = await pipeline_manager.reroll_shot(pid, shot0["id"])
    assert rerolled["seed"] != old_seed
    assert rerolled["version"] == 2

    # 2. Reorder shots in scene 0 (reverse order)
    reversed_ids = [shot2["id"], shot1["id"], shot0["id"]]
    reordered = await pipeline_manager.reorder_scene_shots(pid, scene0["id"], reversed_ids)
    assert [s["id"] for s in reordered] == reversed_ids
    assert [s["global_idx"] for s in reordered] == [1, 2, 3]
    srt_text = (pdir / "master.srt").read_text(encoding="utf-8")
    assert srt_text.index(shot2["dialogue_text"][:10]) < srt_text.index(shot0["dialogue_text"][:10])

    # 3. Add a new shot
    added = await pipeline_manager.add_shot(
        pid,
        scene0["id"],
        {
            "prompt_ko": "새로 추가된 골목길 클로즈업",
            "dialogue_text": "방금 추가된 테스트 대사입니다.",
            "speaker_character_id": proj["characters"][0]["id"],
            "shot_type": "close_up",
            "camera_motion": "zoom_out",
            "duration_sec": 4.5,
        },
    )
    after_add = await db_mod.fetch_project_detail(pid)
    assert after_add["stats"]["shots"] == 7
    assert "방금 추가된 테스트 대사입니다." in (pdir / "master.srt").read_text(encoding="utf-8")

    # 4. Delete the added shot
    del_res = await pipeline_manager.delete_shot(pid, added["id"])
    assert del_res["ok"] is True
    after_del = await db_mod.fetch_project_detail(pid)
    assert after_del["stats"]["shots"] == 6
    assert "방금 추가된 테스트 대사입니다." not in (pdir / "master.srt").read_text(encoding="utf-8")

    probe = await _ffprobe_json(pdir / "master.mp4")
    codecs = {s["codec_type"]: s["codec_name"] for s in probe["streams"]}
    assert codecs.get("video") == "h264"
    assert codecs.get("audio") == "aac"
