"""FastAPI application for CineForge AI — REST API, SSE progress stream, media range server, and static SPA."""

from __future__ import annotations

import asyncio
import json
import os
import shutil
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles

from app.config import (
    ASPECT_RATIOS,
    CAMERA_MOTIONS,
    DATA_DIR,
    FONT_SANS_KR,
    FONT_SERIF_KR,
    FRONTEND_DIST_DIR,
    KOREAN_VOICES,
    LENGTH_PRESETS,
    PROJECTS_DIR,
    STYLE_PRESETS,
    WORKFLOW_NAMES,
    ensure_directories,
)
from app.db import (
    fetch_project_detail,
    fetch_project_summary_list,
    get_db,
    get_settings,
    get_workflow,
    init_db,
    list_workflows,
    new_id,
    project_dir,
    reset_workflow,
    save_settings,
    save_workflow,
    utc_now,
)
from app.estimator import estimate_production
from app.models import (
    AddShotRequest,
    CharacterUpdateRequest,
    CreateProjectRequest,
    EstimateRequest,
    ReorderShotsRequest,
    ShotUpdateRequest,
    TestUrlRequest,
    UpgradeTierRequest,
    WorkflowUpdateRequest,
)
from app.pipeline.events import event_bus
from app.pipeline.orchestrator import pipeline_manager
from app.providers.audio import test_tts_connection
from app.providers.comfyui import check_node_health
from app.providers.llm import test_llm_connection


@asynccontextmanager
async def lifespan(_app: FastAPI):
    ensure_directories()
    await init_db()
    yield


app = FastAPI(title="CineForge AI Studio API", version="0.1.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/api/health")
async def health() -> dict[str, Any]:
    settings = await get_settings()
    return {
        "ok": True,
        "ffmpeg": shutil.which("ffmpeg") is not None,
        "ffprobe": shutil.which("ffprobe") is not None,
        "font_sans_kr": Path(FONT_SANS_KR).exists(),
        "font_serif_kr": Path(FONT_SERIF_KR).exists(),
        "execution_mode": settings.get("execution_mode", "simulator"),
        "active_jobs": pipeline_manager.active_project_ids(),
    }


@app.get("/api/presets")
async def presets() -> dict[str, Any]:
    return {
        "length_presets": list(LENGTH_PRESETS.values()),
        "style_presets": list(STYLE_PRESETS.values()),
        "aspect_ratios": [
            {"id": k, "label": v["label"], "width": v["width"], "height": v["height"]}
            for k, v in ASPECT_RATIOS.items()
        ],
        "voices": KOREAN_VOICES,
        "camera_motions": CAMERA_MOTIONS,
        "workflows": WORKFLOW_NAMES,
    }


@app.post("/api/estimate")
async def estimate(req: EstimateRequest) -> dict[str, Any]:
    settings = await get_settings()
    mode = req.execution_mode or settings.get("execution_mode", "simulator")
    gpu_count = max(
        req.gpu_count,
        sum(1 for n in settings.get("comfyui_nodes", []) if n.get("enabled", True)),
    )
    est = estimate_production(
        length_preset=req.length_preset,
        quality_tier=req.quality_tier,
        gpu_count=gpu_count,
        execution_mode=mode,
    )
    return est.model_dump()


@app.get("/api/settings")
async def api_get_settings() -> dict[str, Any]:
    return await get_settings()


@app.put("/api/settings")
async def api_update_settings(payload: dict[str, Any]) -> dict[str, Any]:
    return await save_settings(payload)


@app.post("/api/settings/test-llm")
async def api_test_llm(req: TestUrlRequest) -> dict[str, Any]:
    settings = await get_settings()
    llm_cfg = settings.get("llm", {})
    return await test_llm_connection(
        base_url=req.base_url or llm_cfg.get("base_url", "http://localhost:11434/v1"),
        api_key=req.api_key if req.api_key is not None else llm_cfg.get("api_key", ""),
        model=req.model or llm_cfg.get("model", "qwen2.5:14b"),
    )


@app.post("/api/settings/test-comfyui")
async def api_test_comfyui(req: TestUrlRequest) -> dict[str, Any]:
    if req.url:
        return {"nodes": [await check_node_health(req.url)]}
    settings = await get_settings()
    nodes = settings.get("comfyui_nodes", [])
    results = await asyncio.gather(*(check_node_health(n["url"]) for n in nodes if n.get("url")))
    return {"nodes": list(results)}


@app.post("/api/settings/test-tts")
async def api_test_tts(req: TestUrlRequest) -> dict[str, Any]:
    settings = await get_settings()
    tmp = DATA_DIR / "tts_test.wav"
    return await test_tts_connection(
        text=req.text or "안녕하세요. 씨네포지 오디오 엔진 테스트입니다.",
        voice_id=req.voice_id or KOREAN_VOICES[0]["id"],
        settings=settings,
        tmp_out=tmp,
    )


@app.get("/api/workflows")
async def api_list_workflows() -> dict[str, Any]:
    return {"workflows": await list_workflows()}


@app.put("/api/workflows/{name}")
async def api_save_workflow(name: str, req: WorkflowUpdateRequest) -> dict[str, Any]:
    valid_names = {w["name"] for w in WORKFLOW_NAMES}
    if name not in valid_names:
        raise HTTPException(status_code=404, detail=f"알 수 없는 워크플로우: {name}")
    return await save_workflow(name, req.template, req.node_mappings)


@app.delete("/api/workflows/{name}")
async def api_reset_workflow(name: str) -> dict[str, Any]:
    valid_names = {w["name"] for w in WORKFLOW_NAMES}
    if name not in valid_names:
        raise HTTPException(status_code=404, detail=f"알 수 없는 워크플로우: {name}")
    return await reset_workflow(name)


@app.get("/api/projects")
async def api_list_projects() -> dict[str, Any]:
    return {"projects": await fetch_project_summary_list()}


@app.post("/api/projects")
async def api_create_project(req: CreateProjectRequest) -> dict[str, Any]:
    pid = new_id("mov")
    now = utc_now()
    first_line = req.input_text.strip().splitlines()[0][:32]
    title = (req.title_hint or first_line or "새 영화 프로젝트").strip()
    length_preset = req.length_preset if req.length_preset in LENGTH_PRESETS else "trailer_1m"
    style_preset = req.style_preset if req.style_preset in STYLE_PRESETS else "cinematic_live"

    async with get_db() as conn:
        await conn.execute(
            """
            INSERT INTO projects (
                id, title, logline, input_mode, input_text, length_preset, quality_tier,
                aspect_ratio, style_preset, language, burn_subtitles, status, current_stage,
                progress_pct, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'created', 'idle', 0.0, ?, ?)
            """,
            (
                pid,
                title,
                req.input_text.strip()[:160].replace("\n", " "),
                req.input_mode,
                req.input_text.strip(),
                length_preset,
                req.quality_tier,
                req.aspect_ratio,
                style_preset,
                req.language,
                1 if req.burn_subtitles else 0,
                now,
                now,
            ),
        )
        await conn.commit()

    project_dir(pid)
    if req.auto_start:
        await pipeline_manager.start_project(pid)

    detail = await fetch_project_detail(pid)
    return detail or {"id": pid}


@app.get("/api/projects/{project_id}")
async def api_get_project(project_id: str) -> dict[str, Any]:
    detail = await fetch_project_detail(project_id)
    if not detail:
        raise HTTPException(status_code=404, detail="프로젝트를 찾을 수 없습니다.")
    return detail


@app.delete("/api/projects/{project_id}")
async def api_delete_project(project_id: str) -> dict[str, Any]:
    await pipeline_manager.cancel_project(project_id)
    async with get_db() as conn:
        await conn.execute("DELETE FROM projects WHERE id = ?", (project_id,))
        await conn.commit()
    pdir = PROJECTS_DIR / project_id
    if pdir.exists():
        shutil.rmtree(pdir, ignore_errors=True)
    return {"ok": True}


@app.post("/api/projects/{project_id}/start")
async def api_start_project(project_id: str) -> dict[str, Any]:
    if not await fetch_project_detail(project_id):
        raise HTTPException(status_code=404, detail="프로젝트를 찾을 수 없습니다.")
    await pipeline_manager.start_project(project_id)
    return {"ok": True, "status": "running"}


@app.post("/api/projects/{project_id}/pause")
async def api_pause_project(project_id: str) -> dict[str, Any]:
    await pipeline_manager.pause_project(project_id)
    return {"ok": True}


@app.post("/api/projects/{project_id}/resume")
async def api_resume_project(project_id: str) -> dict[str, Any]:
    await pipeline_manager.resume_project(project_id)
    return {"ok": True}


@app.post("/api/projects/{project_id}/cancel")
async def api_cancel_project(project_id: str) -> dict[str, Any]:
    await pipeline_manager.cancel_project(project_id)
    return {"ok": True}


@app.post("/api/projects/{project_id}/retry-fallbacks")
async def api_retry_fallbacks(project_id: str) -> dict[str, Any]:
    count = await pipeline_manager.retry_fallback_shots(project_id)
    return {"ok": True, "queued_count": count}


@app.post("/api/projects/{project_id}/upgrade-tier")
async def api_upgrade_tier(project_id: str, req: UpgradeTierRequest) -> dict[str, Any]:
    count = await pipeline_manager.upgrade_to_full_video(
        project_id=project_id,
        chapter_id=req.chapter_id,
        scene_id=req.scene_id,
        shot_ids=req.shot_ids,
    )
    return {"ok": True, "upgraded_count": count}


@app.get("/api/projects/{project_id}/events")
async def api_project_events(project_id: str) -> StreamingResponse:
    q = event_bus.subscribe(project_id)

    async def gen():
        try:
            yield f"data: {json.dumps({'type': 'connected', 'data': {'project_id': project_id}})}\n\n"
            while True:
                try:
                    msg = await asyncio.wait_for(q.get(), timeout=15.0)
                    yield f"data: {json.dumps(msg, ensure_ascii=False)}\n\n"
                except asyncio.TimeoutError:
                    yield ": keepalive\n\n"
        except asyncio.CancelledError:
            pass
        finally:
            event_bus.unsubscribe(project_id, q)

    return StreamingResponse(
        gen(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "Connection": "keep-alive"},
    )


@app.patch("/api/projects/{project_id}/shots/{shot_id}")
async def api_update_shot(project_id: str, shot_id: str, req: ShotUpdateRequest) -> dict[str, Any]:
    updates = req.model_dump(exclude_none=True)
    if not updates:
        raise HTTPException(status_code=400, detail="변경할 항목이 없습니다.")
    updates.pop("auto_translate_prompt", None)
    if "chain_from_prev_frame" in updates:
        updates["chain_from_prev_frame"] = 1 if updates["chain_from_prev_frame"] else 0
    updates["updated_at"] = utc_now()
    cols = ", ".join(f"{k} = ?" for k in updates)
    async with get_db() as conn:
        await conn.execute(
            f"UPDATE shots SET {cols} WHERE id = ? AND project_id = ?",
            [*updates.values(), shot_id, project_id],
        )
        await conn.commit()
    return {"ok": True}


@app.post("/api/projects/{project_id}/shots/{shot_id}/regenerate")
async def api_regenerate_shot(
    project_id: str,
    shot_id: str,
    req: ShotUpdateRequest | None = None,
) -> dict[str, Any]:
    updates = req.model_dump(exclude_none=True) if req else {}
    shot = await pipeline_manager.regenerate_shot(project_id, shot_id, updates=updates)
    return {"ok": True, "shot": shot}


@app.post("/api/projects/{project_id}/shots/{shot_id}/reroll")
async def api_reroll_shot(project_id: str, shot_id: str) -> dict[str, Any]:
    try:
        shot = await pipeline_manager.reroll_shot(project_id, shot_id)
        return {"ok": True, "shot": shot}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/projects/{project_id}/scenes/{scene_id}/shots")
async def api_add_shot(project_id: str, scene_id: str, req: AddShotRequest) -> dict[str, Any]:
    try:
        shot = await pipeline_manager.add_shot(project_id, scene_id, req.model_dump())
        return {"ok": True, "shot": shot}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.delete("/api/projects/{project_id}/shots/{shot_id}")
async def api_delete_shot(project_id: str, shot_id: str) -> dict[str, Any]:
    try:
        return await pipeline_manager.delete_shot(project_id, shot_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/projects/{project_id}/scenes/{scene_id}/reorder")
async def api_reorder_scene_shots(
    project_id: str, scene_id: str, req: ReorderShotsRequest
) -> dict[str, Any]:
    try:
        shots = await pipeline_manager.reorder_scene_shots(project_id, scene_id, req.shot_ids)
        return {"ok": True, "shots": shots}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/api/projects/{project_id}/script")
async def api_get_project_script(project_id: str) -> dict[str, Any]:
    project = await fetch_project_detail(project_id)
    if not project:
        raise HTTPException(status_code=404, detail="프로젝트를 찾을 수 없습니다.")
    char_map = {c["id"]: c for c in project["characters"]}
    lines: list[str] = [
        f"제목: {project['title']}",
        f"로그라인: {project['logline']}",
        f"포맷: {project['aspect_ratio']} · {project['style_preset']} · {project['quality_tier']}",
        "",
        "[등장인물]",
    ]
    for c in project["characters"]:
        lines.append(f"- {c['name']} ({c['role']}): {c['bio_ko']}")
    lines.append("")

    scenes_out: list[dict[str, Any]] = []
    for ch in project["chapters"]:
        lines.append("=" * 56)
        lines.append(f"{ch['title']}")
        if ch.get("summary_ko"):
            lines.append(f"  {ch['summary_ko']}")
        lines.append("=" * 56)
        lines.append("")
        for sc in ch["scenes"]:
            lines.append(f"S#{sc['idx']:02d}. {sc['title']} ({sc['time_of_day']} / {sc['mood']})")
            lines.append("-" * 40)
            shot_entries = []
            for sh in sc["shots"]:
                speaker = char_map.get(sh.get("speaker_character_id") or "")
                sp_name = speaker["name"] if speaker else "해설"
                code = f"S{sc['idx']:02d}-SH{sh['idx']:02d}"
                lines.append(f"[{code} · #{sh['global_idx']:02d} · {sh['shot_type']} / {sh['camera_motion']} · {sh['duration_sec']:.1f}s]")
                lines.append(f"  (지문) {sh['prompt_ko']}")
                if sh.get("dialogue_text"):
                    lines.append(f"  {sp_name}: {sh['dialogue_text']}")
                lines.append("")
                shot_entries.append(
                    {
                        "id": sh["id"],
                        "code": code,
                        "global_idx": sh["global_idx"],
                        "shot_type": sh["shot_type"],
                        "camera_motion": sh["camera_motion"],
                        "duration_sec": sh["duration_sec"],
                        "prompt_ko": sh["prompt_ko"],
                        "speaker_name": sp_name,
                        "dialogue_text": sh["dialogue_text"],
                        "version": sh["version"],
                    }
                )
            scenes_out.append(
                {
                    "chapter_idx": ch["idx"],
                    "chapter_title": ch["title"],
                    "scene_id": sc["id"],
                    "scene_idx": sc["idx"],
                    "title": sc["title"],
                    "time_of_day": sc["time_of_day"],
                    "mood": sc["mood"],
                    "shots": shot_entries,
                }
            )
    return {
        "project_id": project["id"],
        "title": project["title"],
        "logline": project["logline"],
        "characters": project["characters"],
        "scenes": scenes_out,
        "plain_text": "\n".join(lines).strip() + "\n",
    }


@app.patch("/api/projects/{project_id}/characters/{char_id}")
async def api_update_character(project_id: str, char_id: str, req: CharacterUpdateRequest) -> dict[str, Any]:
    updates = req.model_dump(exclude_none=True)
    if not updates:
        raise HTTPException(status_code=400, detail="변경할 항목이 없습니다.")
    updates["updated_at"] = utc_now()
    cols = ", ".join(f"{k} = ?" for k in updates)
    async with get_db() as conn:
        await conn.execute(
            f"UPDATE characters SET {cols} WHERE id = ? AND project_id = ?",
            [*updates.values(), char_id, project_id],
        )
        await conn.commit()
    return {"ok": True}


@app.post("/api/projects/{project_id}/characters/{char_id}/regenerate")
async def api_regenerate_character(project_id: str, char_id: str) -> dict[str, Any]:
    data = await pipeline_manager.regenerate_character(project_id, char_id)
    return {"ok": True, "character": data}


@app.post("/api/projects/{project_id}/characters/{char_id}/upload-ref")
async def api_upload_character_ref(
    project_id: str,
    char_id: str,
    file: UploadFile = File(...),
) -> dict[str, Any]:
    content = await file.read()
    if len(content) > 15 * 1024 * 1024:
        raise HTTPException(status_code=400, detail="파일 크기는 15MB 이하만 업로드 가능합니다.")
    out_png = project_dir(project_id) / "bible" / f"{char_id}.png"
    out_png.parent.mkdir(parents=True, exist_ok=True)
    tmp = out_png.with_suffix(".tmp.png")
    tmp.write_bytes(content)
    os.replace(tmp, out_png)
    rel = f"bible/{char_id}.png"
    async with get_db() as conn:
        await conn.execute(
            "UPDATE characters SET ref_image_path = ?, status = 'done', updated_at = ? WHERE id = ? AND project_id = ?",
            (rel, utc_now(), char_id, project_id),
        )
        await conn.commit()
    await event_bus.publish(project_id, "refresh", {"stage": "bible_assets"})
    return {"ok": True, "ref_image_path": rel}


@app.post("/api/projects/{project_id}/locations/{loc_id}/regenerate")
async def api_regenerate_location(project_id: str, loc_id: str) -> dict[str, Any]:
    data = await pipeline_manager.regenerate_location(project_id, loc_id)
    return {"ok": True, "location": data}


@app.get("/api/media/{project_id}/{rel_path:path}")
async def api_get_media(project_id: str, rel_path: str) -> FileResponse:
    base = (PROJECTS_DIR / project_id).resolve()
    target = (base / rel_path).resolve()
    if not str(target).startswith(str(base)) or not target.exists() or not target.is_file():
        raise HTTPException(status_code=404, detail="미디어 파일을 찾을 수 없습니다.")
    suffix = target.suffix.lower()
    media_type = {
        ".mp4": "video/mp4",
        ".png": "image/png",
        ".jpg": "image/jpeg",
        ".jpeg": "image/jpeg",
        ".wav": "audio/wav",
        ".mp3": "audio/mpeg",
        ".vtt": "text/vtt; charset=utf-8",
        ".srt": "application/x-subrip; charset=utf-8",
    }.get(suffix)
    return FileResponse(str(target), media_type=media_type, headers={"Cache-Control": "no-store"})


# Serve built React SPA when present
if FRONTEND_DIST_DIR.exists():
    assets_dir = FRONTEND_DIST_DIR / "assets"
    if assets_dir.exists():
        app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")

    @app.get("/{full_path:path}")
    async def serve_spa(full_path: str) -> FileResponse:
        if full_path.startswith("api/"):
            raise HTTPException(status_code=404, detail="Not found")
        candidate = (FRONTEND_DIST_DIR / full_path).resolve()
        if str(candidate).startswith(str(FRONTEND_DIST_DIR.resolve())) and candidate.exists() and candidate.is_file():
            return FileResponse(str(candidate))
        return FileResponse(str(FRONTEND_DIST_DIR / "index.html"))
