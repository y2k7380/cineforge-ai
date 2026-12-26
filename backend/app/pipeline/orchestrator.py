"""One-click checkpointed movie production orchestrator, surgical shot regeneration, and tier upgrade manager."""

from __future__ import annotations

import asyncio
import json
import os
import random
from pathlib import Path
from typing import Any

from app.config import (
    DEFAULT_FPS,
    LENGTH_PRESETS,
    PROJECTS_DIR,
    STYLE_PRESETS,
    get_resolution,
)
from app.db import (
    add_log,
    fetch_project_detail,
    get_db,
    get_settings,
    get_workflow,
    new_id,
    project_dir,
    utc_now,
)
from app.pipeline.assembler import (
    assemble_chapter,
    assemble_master_movie,
    extract_last_frame,
    render_animatic_shot_clip,
    render_video_shot_clip,
)
from app.pipeline.events import event_bus
from app.providers.audio import generate_scene_bgm, synthesize_dialogue
from app.providers.comfyui import comfy_pool
from app.providers.llm import (
    generate_chapter_breakdown,
    generate_master_bible,
    translate_or_optimize_prompt,
)
from app.providers.simulator import (
    render_character_sheet,
    render_location_sheet,
    render_shot_keyframe,
)


def _rel_media(project_id: str, abs_path: Path) -> str:
    base = (PROJECTS_DIR / project_id).resolve()
    return abs_path.resolve().relative_to(base).as_posix()


def _abs_media(project_id: str, rel_path: str | None) -> Path | None:
    if not rel_path:
        return None
    return (PROJECTS_DIR / project_id / rel_path).resolve()


class PipelineManager:
    def __init__(self) -> None:
        self._tasks: dict[str, asyncio.Task[None]] = {}
        self._pause_flags: dict[str, bool] = {}
        self._cancel_flags: dict[str, bool] = {}

    def is_running(self, project_id: str) -> bool:
        task = self._tasks.get(project_id)
        return bool(task and not task.done())

    def active_project_ids(self) -> list[str]:
        return [pid for pid, t in self._tasks.items() if not t.done()]

    async def _log(self, project_id: str, stage: str, message: str, level: str = "info") -> None:
        entry = await add_log(project_id, stage, message, level=level)
        await event_bus.publish(project_id, "log", entry)

    async def _update_project(self, project_id: str, **fields: Any) -> None:
        if not fields:
            return
        fields["updated_at"] = utc_now()
        cols = ", ".join(f"{k} = ?" for k in fields)
        vals = list(fields.values()) + [project_id]
        async with get_db() as conn:
            await conn.execute(f"UPDATE projects SET {cols} WHERE id = ?", vals)
            await conn.commit()
        await event_bus.publish(project_id, "status", {"project_id": project_id, **fields})

    async def _check_interrupt(self, project_id: str) -> str | None:
        if self._cancel_flags.get(project_id):
            return "cancelled"
        if self._pause_flags.get(project_id):
            return "paused"
        return None

    async def start_project(self, project_id: str) -> None:
        if self.is_running(project_id):
            return
        self._pause_flags[project_id] = False
        self._cancel_flags[project_id] = False
        task = asyncio.create_task(self._run_full_pipeline(project_id))
        self._tasks[project_id] = task

    async def pause_project(self, project_id: str) -> None:
        self._pause_flags[project_id] = True
        await self._log(project_id, "control", "일시정지 요청됨 — 현재 작업 완료 후 안전하게 중단합니다.")
        if not self.is_running(project_id):
            await self._update_project(project_id, status="paused", current_stage="paused")

    async def resume_project(self, project_id: str) -> None:
        await self._log(project_id, "control", "체크포인트에서 제작을 재개합니다.")
        await self.start_project(project_id)

    async def cancel_project(self, project_id: str) -> None:
        self._cancel_flags[project_id] = True
        await self._log(project_id, "control", "작업 취소 요청됨.", level="warning")
        if not self.is_running(project_id):
            await self._update_project(project_id, status="cancelled", current_stage="cancelled")

    async def _run_full_pipeline(self, project_id: str) -> None:
        try:
            settings = await get_settings()
            project = await fetch_project_detail(project_id)
            if not project:
                return

            pdir = project_dir(project_id)
            width, height = get_resolution(project["aspect_ratio"])
            style_preset = project["style_preset"]
            style_info = STYLE_PRESETS.get(style_preset, STYLE_PRESETS["cinematic_live"])
            preset = LENGTH_PRESETS.get(project["length_preset"], LENGTH_PRESETS["trailer_1m"])
            is_sim = settings.get("execution_mode", "simulator") != "live_gpu"

            await self._update_project(
                project_id,
                status="running",
                current_stage="planning",
                error_message=None,
                progress_pct=max(float(project.get("progress_pct") or 0.0), 3.0),
            )
            await self._log(
                project_id,
                "planning",
                f"원클릭 제작 시작 ({'시뮬레이터 모드' if is_sim else '자체 GPU Live 모드'} · {preset['label']} · {project['quality_tier']})",
            )

            # ---- STAGE 1: Master Bible & Chapter Outlines ----
            project = await fetch_project_detail(project_id)
            if not project["characters"] or not project["chapters"]:
                await self._log(project_id, "planning", "LLM이 작품 바이블(캐릭터·장소·챕터 구성)을 작성 중...")
                bible = await generate_master_bible(
                    input_mode=project["input_mode"],
                    input_text=project["input_text"],
                    length_preset=project["length_preset"],
                    style_preset=style_preset,
                    settings=settings,
                    title_hint=project["title"] if project["title"] and not project["title"].startswith("새 영화") else None,
                )
                now = utc_now()
                async with get_db() as conn:
                    await conn.execute(
                        "UPDATE projects SET title = ?, logline = ?, updated_at = ? WHERE id = ?",
                        (bible["title"], bible.get("logline", ""), now, project_id),
                    )
                    if not project["characters"]:
                        for idx, c in enumerate(bible.get("characters", [])):
                            await conn.execute(
                                """
                                INSERT INTO characters (id, project_id, name, role, bio_ko, visual_dna_en, voice_id, seed, status, updated_at)
                                VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'pending', ?)
                                """,
                                (
                                    new_id("chr"),
                                    project_id,
                                    c["name"],
                                    c.get("role", ""),
                                    c.get("bio_ko", ""),
                                    c.get("visual_dna_en", ""),
                                    c.get("voice_id", "ko-KR-InJoonNeural"),
                                    1000 + idx * 137,
                                    now,
                                ),
                            )
                    if not project["locations"]:
                        for idx, l in enumerate(bible.get("locations", [])):
                            await conn.execute(
                                """
                                INSERT INTO locations (id, project_id, name, description_ko, visual_dna_en, seed, status, updated_at)
                                VALUES (?, ?, ?, ?, ?, ?, 'pending', ?)
                                """,
                                (
                                    new_id("loc"),
                                    project_id,
                                    l["name"],
                                    l.get("description_ko", ""),
                                    l.get("visual_dna_en", ""),
                                    2000 + idx * 211,
                                    now,
                                ),
                            )
                    if not project["chapters"]:
                        for ch in bible.get("chapters", []):
                            await conn.execute(
                                """
                                INSERT INTO chapters (id, project_id, idx, title, summary_ko, status, updated_at)
                                VALUES (?, ?, ?, ?, ?, 'pending', ?)
                                """,
                                (
                                    new_id("ch"),
                                    project_id,
                                    int(ch["idx"]),
                                    ch["title"],
                                    ch.get("summary_ko", ""),
                                    now,
                                ),
                            )
                    await conn.commit()
                await event_bus.publish(project_id, "refresh", {"stage": "planning"})
                await self._log(
                    project_id,
                    "planning",
                    f"기획 완료: '{bible['title']}' (캐릭터 {len(bible.get('characters', []))}명 · 장소 {len(bible.get('locations', []))}곳 · {len(bible.get('chapters', []))}챕터)",
                )

            if (intr := await self._check_interrupt(project_id)):
                await self._update_project(project_id, status=intr, current_stage=intr)
                return

            # ---- STAGE 2: Character & Location Reference Sheets ----
            await self._update_project(project_id, current_stage="bible_assets", progress_pct=12.0)
            project = await fetch_project_detail(project_id)
            char_wf = await get_workflow("flux_character_sheet")

            for ch_row in project["characters"]:
                if (intr := await self._check_interrupt(project_id)):
                    await self._update_project(project_id, status=intr, current_stage=intr)
                    return
                existing = _abs_media(project_id, ch_row.get("ref_image_path"))
                if ch_row["status"] == "done" and existing and existing.exists():
                    continue
                out_png = pdir / "bible" / f"{ch_row['id']}.png"
                await self._generate_character_asset(ch_row, style_preset, style_info, out_png, settings, char_wf, is_sim)
                rel = _rel_media(project_id, out_png)
                async with get_db() as conn:
                    await conn.execute(
                        "UPDATE characters SET ref_image_path = ?, status = 'done', updated_at = ? WHERE id = ?",
                        (rel, utc_now(), ch_row["id"]),
                    )
                    await conn.commit()
                await self._log(project_id, "bible_assets", f"캐릭터 레퍼런스 시트 완성: {ch_row['name']}")
                await event_bus.publish(project_id, "refresh", {"stage": "bible_assets"})

            for loc_row in project["locations"]:
                if (intr := await self._check_interrupt(project_id)):
                    await self._update_project(project_id, status=intr, current_stage=intr)
                    return
                existing = _abs_media(project_id, loc_row.get("ref_image_path"))
                if loc_row["status"] == "done" and existing and existing.exists():
                    continue
                out_png = pdir / "bible" / f"{loc_row['id']}.png"
                await self._generate_location_asset(loc_row, style_preset, style_info, out_png, settings, char_wf, is_sim)
                rel = _rel_media(project_id, out_png)
                async with get_db() as conn:
                    await conn.execute(
                        "UPDATE locations SET ref_image_path = ?, status = 'done', updated_at = ? WHERE id = ?",
                        (rel, utc_now(), loc_row["id"]),
                    )
                    await conn.commit()
                await self._log(project_id, "bible_assets", f"장소 컨셉 플레이트 완성: {loc_row['name']}")
                await event_bus.publish(project_id, "refresh", {"stage": "bible_assets"})

            # ---- STAGE 3: Chunked Chapter-by-Chapter Screenplay & Shot Breakdown ----
            await self._update_project(project_id, current_stage="scripting", progress_pct=24.0)
            project = await fetch_project_detail(project_id)
            char_by_name = {c["name"]: c for c in project["characters"]}
            loc_by_name = {l["name"]: l for l in project["locations"]}
            bible_ctx = {
                "title": project["title"],
                "logline": project["logline"],
                "characters": project["characters"],
                "locations": project["locations"],
            }
            global_shot_counter = sum(len(sc["shots"]) for ch in project["chapters"] for sc in ch["scenes"])
            prev_summary = ""
            total_ch = max(1, len(project["chapters"]))

            for ch_i, ch_row in enumerate(project["chapters"]):
                if (intr := await self._check_interrupt(project_id)):
                    await self._update_project(project_id, status=intr, current_stage=intr)
                    return
                if ch_row["scenes"]:
                    prev_summary = ch_row["summary_ko"]
                    continue
                await self._log(project_id, "scripting", f"제 {ch_row['idx']}장 대본 및 샷 리스트 분할 생성 중...")
                breakdown = await generate_chapter_breakdown(
                    bible=bible_ctx,
                    chapter_outline=ch_row,
                    prev_chapter_summary=prev_summary,
                    scenes_per_chapter=int(preset["scenes_per_chapter"]),
                    shots_per_scene=int(preset["shots_per_scene"]),
                    style_preset=style_preset,
                    settings=settings,
                )
                now = utc_now()
                async with get_db() as conn:
                    for sc_data in breakdown.get("scenes", []):
                        sc_id = new_id("sc")
                        loc_obj = loc_by_name.get(sc_data.get("location_name", "")) or (
                            project["locations"][0] if project["locations"] else None
                        )
                        await conn.execute(
                            """
                            INSERT INTO scenes (id, project_id, chapter_id, idx, title, location_id, time_of_day, mood, bgm_prompt_en, status)
                            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending')
                            """,
                            (
                                sc_id,
                                project_id,
                                ch_row["id"],
                                int(sc_data.get("idx", 1)),
                                sc_data.get("title", "장면"),
                                loc_obj["id"] if loc_obj else None,
                                sc_data.get("time_of_day", "night"),
                                sc_data.get("mood", "noir"),
                                sc_data.get("bgm_prompt_en", "cinematic atmospheric film score"),
                            ),
                        )
                        for sh_data in sc_data.get("shots", []):
                            global_shot_counter += 1
                            cast_ids = [
                                char_by_name[n]["id"]
                                for n in sh_data.get("character_names", [])
                                if n in char_by_name
                            ]
                            sp_name = sh_data.get("speaker_name", "")
                            sp_id = char_by_name[sp_name]["id"] if sp_name in char_by_name else (cast_ids[0] if cast_ids else None)
                            if sp_id and sp_id not in cast_ids:
                                cast_ids.insert(0, sp_id)
                            await conn.execute(
                                """
                                INSERT INTO shots (
                                    id, project_id, chapter_id, scene_id, idx, global_idx,
                                    shot_type, camera_motion, prompt_ko, prompt_en, negative_prompt_en,
                                    character_ids_json, speaker_character_id, dialogue_text,
                                    duration_sec, seed, render_tier, chain_from_prev_frame, status, updated_at
                                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending', ?)
                                """,
                                (
                                    new_id("sh"),
                                    project_id,
                                    ch_row["id"],
                                    sc_id,
                                    int(sh_data.get("idx", 1)),
                                    global_shot_counter,
                                    sh_data.get("shot_type", "medium"),
                                    sh_data.get("camera_motion", "zoom_in"),
                                    sh_data.get("prompt_ko", ""),
                                    sh_data.get("prompt_en", ""),
                                    style_info["negative_prompt_en"],
                                    json.dumps(cast_ids),
                                    sp_id,
                                    sh_data.get("dialogue_text", ""),
                                    float(sh_data.get("duration_sec", 5.5)),
                                    3000 + global_shot_counter * 97,
                                    project["quality_tier"],
                                    1 if sh_data.get("chain_from_prev_frame") else 0,
                                    now,
                                ),
                            )
                    await conn.commit()
                prev_summary = ch_row["summary_ko"]
                await self._update_project(project_id, progress_pct=24.0 + 12.0 * ((ch_i + 1) / total_ch))
                await event_bus.publish(project_id, "refresh", {"stage": "scripting"})

            # ---- STAGE 4: Chapter-by-Chapter Production & Live Chapter Preview Assembly ----
            await self._update_project(project_id, current_stage="production", progress_pct=36.0)
            project = await fetch_project_detail(project_id)
            total_shots = max(1, project["stats"]["shots"])
            done_shots_counter = 0

            char_by_id = {c["id"]: c for c in project["characters"]}
            loc_by_id = {l["id"]: l for l in project["locations"]}
            kf_wf = await get_workflow("flux_shot_keyframe_ref")
            i2v_wf = await get_workflow("wan_i2v")
            bgm_wf = await get_workflow("comfy_bgm_acestep")
            bgm_vol = float(settings.get("bgm", {}).get("volume", 0.22))
            max_retries = int(settings.get("defaults", {}).get("max_retries", 2))

            completed_chapters_meta: list[dict[str, Any]] = []

            for ch_row in project["chapters"]:
                if (intr := await self._check_interrupt(project_id)):
                    await self._update_project(project_id, status=intr, current_stage=intr)
                    return

                ch_dir = pdir / "chapters" / f"ch_{ch_row['idx']:02d}"
                prev_clip_path: Path | None = None
                ch_dirty = False

                for sc_row in ch_row["scenes"]:
                    # Ensure scene BGM exists
                    bgm_path = _abs_media(project_id, sc_row.get("bgm_audio_path"))
                    est_sc_dur = sum(max(3.0, float(s["duration_sec"])) for s in sc_row["shots"]) + 6.0
                    if not (bgm_path and bgm_path.exists()):
                        bgm_out = ch_dir / "bgm" / f"{sc_row['id']}.wav"
                        engine = await generate_scene_bgm(
                            mood=sc_row["mood"],
                            bgm_prompt_en=sc_row["bgm_prompt_en"],
                            duration_sec=est_sc_dur,
                            settings=settings,
                            out_wav=bgm_out,
                            workflow_info=bgm_wf,
                            seed=5000 + int(sc_row["idx"]) * 31,
                        )
                        rel_bgm = _rel_media(project_id, bgm_out)
                        async with get_db() as conn:
                            await conn.execute(
                                "UPDATE scenes SET bgm_audio_path = ?, status = 'done' WHERE id = ?",
                                (rel_bgm, sc_row["id"]),
                            )
                            await conn.commit()
                        sc_row["bgm_audio_path"] = rel_bgm
                        ch_dirty = True
                        await self._log(project_id, "production", f"씬 BGM 생성 완료 ({engine}): {sc_row['title']}")

                    for sh_row in sc_row["shots"]:
                        if (intr := await self._check_interrupt(project_id)):
                            await self._update_project(project_id, status=intr, current_stage=intr)
                            return

                        clip_abs = _abs_media(project_id, sh_row.get("clip_path"))
                        if sh_row["status"] in ("done", "fallback") and clip_abs and clip_abs.exists():
                            prev_clip_path = clip_abs
                            done_shots_counter += 1
                            continue

                        ch_dirty = True
                        await self._render_single_shot(
                            project_id=project_id,
                            project=project,
                            ch_dir=ch_dir,
                            sc_row=sc_row,
                            sh_row=sh_row,
                            char_by_id=char_by_id,
                            loc_by_id=loc_by_id,
                            prev_clip_path=prev_clip_path,
                            width=width,
                            height=height,
                            settings=settings,
                            kf_wf=kf_wf,
                            i2v_wf=i2v_wf,
                            is_sim=is_sim,
                            max_retries=max_retries,
                        )
                        refreshed = await self._fetch_shot(sh_row["id"])
                        if refreshed and refreshed.get("clip_path"):
                            prev_clip_path = _abs_media(project_id, refreshed["clip_path"])
                        done_shots_counter += 1
                        pct = 36.0 + 56.0 * (done_shots_counter / total_shots)
                        await self._update_project(project_id, progress_pct=round(pct, 1))
                        await event_bus.publish(project_id, "refresh", {"stage": "production", "shot_id": sh_row["id"]})

                # Assemble chapter MP4 immediately for live chapter preview!
                ch_mp4 = ch_dir / f"chapter_{ch_row['idx']:02d}.mp4"
                ch_srt = ch_dir / f"chapter_{ch_row['idx']:02d}.srt"
                ch_vtt = ch_dir / f"chapter_{ch_row['idx']:02d}.vtt"
                if ch_dirty or not ch_mp4.exists():
                    ch_dur = await self._assemble_chapter_by_id(
                        project_id, ch_row["id"], bool(project["burn_subtitles"]), bgm_vol, ch_mp4, ch_srt, ch_vtt
                    )
                    rel_v = _rel_media(project_id, ch_mp4)
                    rel_s = _rel_media(project_id, ch_srt)
                    rel_t = _rel_media(project_id, ch_vtt)
                    async with get_db() as conn:
                        await conn.execute(
                            """
                            UPDATE chapters
                            SET status = 'done', video_path = ?, srt_path = ?, vtt_path = ?, duration_sec = ?, updated_at = ?
                            WHERE id = ?
                            """,
                            (rel_v, rel_s, rel_t, ch_dur, utc_now(), ch_row["id"]),
                        )
                        await conn.commit()
                    await self._log(
                        project_id,
                        "production",
                        f"챕터 {ch_row['idx']} 미리보기 MP4 조립 완료 ({ch_dur:.1f}초) — 지금 바로 재생 가능합니다!",
                    )
                    await event_bus.publish(
                        project_id,
                        "chapter_ready",
                        {"chapter_id": ch_row["id"], "idx": ch_row["idx"], "video_path": rel_v},
                    )
                    # Also refresh incremental master preview
                    completed_chapters_meta.append({"video_path": ch_mp4, "srt_path": ch_srt})
                    await self._assemble_master(project_id, completed_chapters_meta)
                else:
                    completed_chapters_meta.append({"video_path": ch_mp4, "srt_path": ch_srt})

            # ---- STAGE 5: Finalize Master Movie ----
            await self._update_project(project_id, current_stage="finalizing", progress_pct=96.0)
            await self._assemble_master_from_db(project_id)
            await self._update_project(
                project_id,
                status="completed",
                current_stage="completed",
                progress_pct=100.0,
            )
            await self._log(project_id, "finalizing", "전체 영화 마스터 MP4 및 자막(SRT/VTT) 생성이 완료되었습니다!")
            await event_bus.publish(project_id, "project_completed", {"project_id": project_id})

        except Exception as exc:  # noqa: BLE001
            await self._log(project_id, "error", f"파이프라인 오류: {exc}", level="error")
            await self._update_project(
                project_id,
                status="failed",
                current_stage="error",
                error_message=str(exc),
            )
        finally:
            self._pause_flags.pop(project_id, None)
            self._cancel_flags.pop(project_id, None)

    async def _fetch_shot(self, shot_id: str) -> dict[str, Any] | None:
        async with get_db() as conn:
            row = await (await conn.execute("SELECT * FROM shots WHERE id = ?", (shot_id,))).fetchone()
            if not row:
                return None
            d = dict(row)
            d["character_ids"] = json.loads(d.pop("character_ids_json", "[]"))
            d["chain_from_prev_frame"] = bool(d["chain_from_prev_frame"])
            return d

    async def _generate_character_asset(
        self,
        char_row: dict[str, Any],
        style_preset: str,
        style_info: dict[str, Any],
        out_png: Path,
        settings: dict[str, Any],
        wf_info: dict[str, Any],
        is_sim: bool,
    ) -> None:
        if not is_sim and settings.get("comfyui_nodes"):
            try:
                await comfy_pool.run_workflow(
                    nodes=settings["comfyui_nodes"],
                    template=wf_info["template"],
                    variables={
                        "PROMPT": f"{char_row['visual_dna_en']}, {style_info['prompt_suffix_en']}",
                        "NEGATIVE_PROMPT": style_info["negative_prompt_en"],
                        "SEED": int(char_row["seed"]),
                        "WIDTH": 1024,
                        "HEIGHT": 576,
                    },
                    out_path=out_png,
                    node_mappings=wf_info.get("node_mappings"),
                    expected_media="image",
                    timeout_sec=180.0,
                )
                return
            except Exception as exc:  # noqa: BLE001
                await self._log(char_row["project_id"], "bible_assets", f"ComfyUI 캐릭터 시트 실패 → 시뮬레이터 폴백: {exc}", level="warning")
        await render_character_sheet(char_row, style_preset, out_png)

    async def _generate_location_asset(
        self,
        loc_row: dict[str, Any],
        style_preset: str,
        style_info: dict[str, Any],
        out_png: Path,
        settings: dict[str, Any],
        wf_info: dict[str, Any],
        is_sim: bool,
    ) -> None:
        if not is_sim and settings.get("comfyui_nodes"):
            try:
                await comfy_pool.run_workflow(
                    nodes=settings["comfyui_nodes"],
                    template=wf_info["template"],
                    variables={
                        "PROMPT": f"wide cinematic establishing plate, no characters, {loc_row['visual_dna_en']}, {style_info['prompt_suffix_en']}",
                        "NEGATIVE_PROMPT": style_info["negative_prompt_en"],
                        "SEED": int(loc_row["seed"]),
                        "WIDTH": 1280,
                        "HEIGHT": 720,
                    },
                    out_path=out_png,
                    node_mappings=wf_info.get("node_mappings"),
                    expected_media="image",
                    timeout_sec=180.0,
                )
                return
            except Exception as exc:  # noqa: BLE001
                await self._log(loc_row["project_id"], "bible_assets", f"ComfyUI 장소 플레이트 실패 → 시뮬레이터 폴백: {exc}", level="warning")
        await render_location_sheet(loc_row, style_preset, out_png)

    async def _render_single_shot(
        self,
        project_id: str,
        project: dict[str, Any],
        ch_dir: Path,
        sc_row: dict[str, Any],
        sh_row: dict[str, Any],
        char_by_id: dict[str, dict[str, Any]],
        loc_by_id: dict[str, dict[str, Any]],
        prev_clip_path: Path | None,
        width: int,
        height: int,
        settings: dict[str, Any],
        kf_wf: dict[str, Any],
        i2v_wf: dict[str, Any],
        is_sim: bool,
        max_retries: int = 2,
        force_rebuild_media: bool = False,
        simulate_video_error: bool = False,
    ) -> str:
        shot_id = sh_row["id"]
        async with get_db() as conn:
            await conn.execute(
                "UPDATE shots SET status = 'running', attempts = attempts + 1, updated_at = ? WHERE id = ?",
                (utc_now(), shot_id),
            )
            await conn.commit()

        shot_dir = ch_dir / "shots"
        kf_png = shot_dir / f"{shot_id}_kf.png"
        audio_wav = shot_dir / f"{shot_id}_tts.wav"
        raw_video = shot_dir / f"{shot_id}_raw.mp4"
        clip_mp4 = shot_dir / f"{shot_id}_clip.mp4"

        cast_chars = [char_by_id[cid] for cid in sh_row.get("character_ids", []) if cid in char_by_id]
        speaker = char_by_id.get(sh_row.get("speaker_character_id") or "")
        location = loc_by_id.get(sc_row.get("location_id") or "")

        # 1. Keyframe generation (or reuse if upgrading animatic → full_video!)
        if force_rebuild_media or not kf_png.exists():
            if not is_sim and settings.get("comfyui_nodes"):
                upload_files: dict[str, Path] = {}
                if cast_chars and cast_chars[0].get("ref_image_path"):
                    ref1 = _abs_media(project_id, cast_chars[0]["ref_image_path"])
                    if ref1 and ref1.exists():
                        upload_files["REF_IMAGE_1"] = ref1
                if location and location.get("ref_image_path"):
                    ref2 = _abs_media(project_id, location["ref_image_path"])
                    if ref2 and ref2.exists():
                        upload_files["REF_IMAGE_2"] = ref2
                try:
                    await comfy_pool.run_workflow(
                        nodes=settings["comfyui_nodes"],
                        template=kf_wf["template"],
                        variables={
                            "PROMPT": sh_row["prompt_en"],
                            "NEGATIVE_PROMPT": sh_row["negative_prompt_en"],
                            "SEED": int(sh_row["seed"]),
                            "WIDTH": width,
                            "HEIGHT": height,
                        },
                        out_path=kf_png,
                        upload_files=upload_files,
                        node_mappings=kf_wf.get("node_mappings"),
                        expected_media="image",
                        timeout_sec=180.0,
                    )
                except Exception as exc:  # noqa: BLE001
                    await self._log(project_id, "production", f"샷 #{sh_row['global_idx']} ComfyUI 키프레임 실패 → 시뮬레이터 폴백: {exc}", level="warning")
                    await render_shot_keyframe(sh_row, sc_row, cast_chars, location, project["style_preset"], width, height, kf_png)
            else:
                await render_shot_keyframe(sh_row, sc_row, cast_chars, location, project["style_preset"], width, height, kf_png)

        # 2. Dialogue TTS (dynamically grow duration so speech is never clipped)
        dialogue = (sh_row.get("dialogue_text") or "").strip()
        voice_id = (speaker or {}).get("voice_id", "ko-KR-InJoonNeural")
        actual_tts_dur = 0.0
        tts_engine = "none"
        if dialogue:
            if force_rebuild_media or not audio_wav.exists():
                actual_tts_dur, tts_engine = await synthesize_dialogue(dialogue, voice_id, settings, audio_wav)
            else:
                from app.providers.audio import probe_audio_duration

                actual_tts_dur = await probe_audio_duration(audio_wav)
                tts_engine = "cached"
        target_dur = max(float(sh_row["duration_sec"]), actual_tts_dur + 0.8 if actual_tts_dur > 0 else 4.5)

        # 3. Video / Animatic clip rendering (with graceful fallback for full_video failures)
        status = "done"
        last_error: str | None = None
        rel_raw_video: str | None = sh_row.get("raw_video_path")

        if sh_row["render_tier"] == "full_video":
            start_frame = kf_png
            if sh_row.get("chain_from_prev_frame") and prev_clip_path and prev_clip_path.exists():
                chained_png = shot_dir / f"{shot_id}_chain_start.png"
                try:
                    await extract_last_frame(prev_clip_path, chained_png)
                    start_frame = chained_png
                except Exception:  # noqa: BLE001
                    start_frame = kf_png

            if simulate_video_error:
                # Test hook for graceful fallback verification
                last_error = "시뮬레이션된 GPU I2V 오류 (폴백 검증)"
                status = "fallback"
                await render_animatic_shot_clip(
                    kf_png, audio_wav if dialogue else None, target_dur, sh_row["camera_motion"], width, height, clip_mp4
                )
            elif is_sim:
                # In simulator mode, render smooth cinematic clip representing Full AI Video tier
                await render_animatic_shot_clip(
                    start_frame, audio_wav if dialogue else None, target_dur, sh_row["camera_motion"], width, height, clip_mp4
                )
                rel_raw_video = _rel_media(project_id, clip_mp4)
            else:
                success = False
                for attempt in range(max_retries):
                    try:
                        n_frames = max(17, min(129, int(round(target_dur * DEFAULT_FPS))))
                        await comfy_pool.run_workflow(
                            nodes=settings["comfyui_nodes"],
                            template=i2v_wf["template"],
                            variables={
                                "PROMPT": sh_row["prompt_en"],
                                "NEGATIVE_PROMPT": sh_row["negative_prompt_en"],
                                "SEED": int(sh_row["seed"]) + attempt,
                                "WIDTH": width,
                                "HEIGHT": height,
                                "DURATION_FRAMES": n_frames,
                                "FPS": DEFAULT_FPS,
                            },
                            out_path=raw_video,
                            upload_files={"START_FRAME": start_frame},
                            node_mappings=i2v_wf.get("node_mappings"),
                            expected_media="video",
                            timeout_sec=360.0,
                        )
                        await render_video_shot_clip(
                            raw_video, audio_wav if dialogue else None, target_dur, width, height, clip_mp4
                        )
                        rel_raw_video = _rel_media(project_id, raw_video)
                        success = True
                        break
                    except Exception as exc:  # noqa: BLE001
                        last_error = str(exc)
                        await self._log(
                            project_id,
                            "production",
                            f"샷 #{sh_row['global_idx']} I2V 시도 {attempt + 1}/{max_retries} 실패: {exc}",
                            level="warning",
                        )
                        await asyncio.sleep(0.5)
                if not success:
                    # Graceful fallback keeps the entire feature-length movie completing uninterrupted!
                    status = "fallback"
                    await self._log(
                        project_id,
                        "production",
                        f"샷 #{sh_row['global_idx']} 반복 실패 → 애니매틱 컷으로 자동 폴백 (사후 재시도 가능)",
                        level="warning",
                    )
                    await render_animatic_shot_clip(
                        kf_png, audio_wav if dialogue else None, target_dur, sh_row["camera_motion"], width, height, clip_mp4
                    )
        else:
            await render_animatic_shot_clip(
                kf_png, audio_wav if dialogue else None, target_dur, sh_row["camera_motion"], width, height, clip_mp4
            )

        rel_kf = _rel_media(project_id, kf_png)
        rel_audio = _rel_media(project_id, audio_wav) if dialogue else None
        rel_clip = _rel_media(project_id, clip_mp4)
        async with get_db() as conn:
            await conn.execute(
                """
                UPDATE shots
                SET duration_sec = ?, keyframe_path = ?, raw_video_path = ?, audio_path = ?, clip_path = ?,
                    status = ?, last_error = ?, updated_at = ?
                WHERE id = ?
                """,
                (round(target_dur, 2), rel_kf, rel_raw_video, rel_audio, rel_clip, status, last_error, utc_now(), shot_id),
            )
            await conn.commit()

        await self._log(
            project_id,
            "production",
            f"샷 #{sh_row['global_idx']} 완성 ({sh_row['render_tier']} · {target_dur:.1f}초 · 음성:{tts_engine} · 상태:{status})",
        )
        return status

    async def _assemble_chapter_by_id(
        self,
        project_id: str,
        chapter_id: str,
        burn_subtitles: bool,
        bgm_volume: float,
        out_mp4: Path,
        out_srt: Path,
        out_vtt: Path,
    ) -> float:
        project = await fetch_project_detail(project_id)
        if not project:
            return 0.0
        char_by_id = {c["id"]: c for c in project["characters"]}
        ch_row = next((c for c in project["chapters"] if c["id"] == chapter_id), None)
        if not ch_row:
            return 0.0

        shots_payload: list[dict[str, Any]] = []
        bgm_segments: list[dict[str, Any]] = []
        cursor = 0.0
        for sc_row in ch_row["scenes"]:
            sc_start = cursor
            sc_dur = 0.0
            for sh_row in sc_row["shots"]:
                clip_abs = _abs_media(project_id, sh_row.get("clip_path"))
                if not clip_abs or not clip_abs.exists():
                    continue
                speaker = char_by_id.get(sh_row.get("speaker_character_id") or "")
                shots_payload.append(
                    {
                        "clip_path": clip_abs,
                        "duration_sec": sh_row["duration_sec"],
                        "dialogue_text": sh_row["dialogue_text"],
                        "speaker_name": speaker["name"] if speaker else "",
                    }
                )
                d = float(sh_row["duration_sec"])
                sc_dur += d
                cursor += d
            if sc_row.get("bgm_audio_path") and sc_dur > 0:
                bgm_abs = _abs_media(project_id, sc_row["bgm_audio_path"])
                if bgm_abs and bgm_abs.exists():
                    bgm_segments.append({"bgm_path": bgm_abs, "start_sec": sc_start, "duration_sec": sc_dur})

        return await assemble_chapter(shots_payload, bgm_segments, burn_subtitles, bgm_volume, out_mp4, out_srt, out_vtt)

    async def _assemble_master(self, project_id: str, chapter_items: list[dict[str, Any]]) -> float:
        pdir = project_dir(project_id)
        master_mp4 = pdir / "master.mp4"
        master_srt = pdir / "master.srt"
        master_vtt = pdir / "master.vtt"
        dur = await assemble_master_movie(chapter_items, master_mp4, master_srt, master_vtt)
        if dur > 0:
            await self._update_project(
                project_id,
                master_video_path=_rel_media(project_id, master_mp4),
                master_srt_path=_rel_media(project_id, master_srt),
                master_vtt_path=_rel_media(project_id, master_vtt),
            )
        return dur

    async def _assemble_master_from_db(self, project_id: str) -> float:
        project = await fetch_project_detail(project_id)
        if not project:
            return 0.0
        items = []
        for ch in project["chapters"]:
            vp = _abs_media(project_id, ch.get("video_path"))
            sp = _abs_media(project_id, ch.get("srt_path"))
            if vp and vp.exists():
                items.append({"video_path": vp, "srt_path": sp})
        return await self._assemble_master(project_id, items)

    async def regenerate_shot(
        self,
        project_id: str,
        shot_id: str,
        updates: dict[str, Any] | None = None,
        simulate_video_error: bool = False,
    ) -> dict[str, Any]:
        """Surgical single-shot regeneration + incremental chapter & instant master MP4 re-stitching."""
        settings = await get_settings()
        project = await fetch_project_detail(project_id)
        if not project:
            raise ValueError("프로젝트를 찾을 수 없습니다.")
        target_shot = None
        target_scene = None
        target_chapter = None
        prev_shot = None
        for ch in project["chapters"]:
            for sc in ch["scenes"]:
                for idx, sh in enumerate(sc["shots"]):
                    if sh["id"] == shot_id:
                        target_chapter = ch
                        target_scene = sc
                        target_shot = sh
                        if idx > 0:
                            prev_shot = sc["shots"][idx - 1]
                        break
        if not target_shot or not target_scene or not target_chapter:
            raise ValueError("샷을 찾을 수 없습니다.")

        char_by_id = {c["id"]: c for c in project["characters"]}
        loc_by_id = {l["id"]: l for l in project["locations"]}

        if updates:
            fields: dict[str, Any] = {}
            for k in (
                "prompt_ko",
                "prompt_en",
                "negative_prompt_en",
                "dialogue_text",
                "speaker_character_id",
                "camera_motion",
                "seed",
                "duration_sec",
                "render_tier",
            ):
                if k in updates and updates[k] is not None:
                    fields[k] = updates[k]
            if "chain_from_prev_frame" in updates and updates["chain_from_prev_frame"] is not None:
                fields["chain_from_prev_frame"] = 1 if updates["chain_from_prev_frame"] else 0

            # Auto-optimize English visual prompt if Korean prompt changed and prompt_en wasn't manually provided
            if updates.get("prompt_ko") and not updates.get("prompt_en") and updates.get("auto_translate_prompt", True):
                cast_dnas = [char_by_id[cid]["visual_dna_en"] for cid in target_shot.get("character_ids", []) if cid in char_by_id]
                loc_dna = loc_by_id.get(target_scene.get("location_id") or "", {}).get("visual_dna_en", "")
                fields["prompt_en"] = await translate_or_optimize_prompt(
                    updates["prompt_ko"], project["style_preset"], cast_dnas, loc_dna, settings
                )
            fields["version"] = int(target_shot.get("version", 1)) + 1
            fields["updated_at"] = utc_now()
            cols = ", ".join(f"{k} = ?" for k in fields)
            async with get_db() as conn:
                await conn.execute(f"UPDATE shots SET {cols} WHERE id = ?", [*fields.values(), shot_id])
                await conn.commit()

        # Reload updated shot
        refreshed_shot = await self._fetch_shot(shot_id)
        assert refreshed_shot is not None
        pdir = project_dir(project_id)
        ch_dir = pdir / "chapters" / f"ch_{target_chapter['idx']:02d}"
        width, height = get_resolution(project["aspect_ratio"])
        is_sim = settings.get("execution_mode", "simulator") != "live_gpu"
        kf_wf = await get_workflow("flux_shot_keyframe_ref")
        i2v_wf = await get_workflow("wan_i2v")
        prev_clip_abs = _abs_media(project_id, prev_shot.get("clip_path")) if prev_shot else None

        await self._log(project_id, "edit", f"샷 #{refreshed_shot['global_idx']} (v{refreshed_shot['version']}) 외과적 재생성 시작...")
        status = await self._render_single_shot(
            project_id=project_id,
            project=project,
            ch_dir=ch_dir,
            sc_row=target_scene,
            sh_row=refreshed_shot,
            char_by_id=char_by_id,
            loc_by_id=loc_by_id,
            prev_clip_path=prev_clip_abs,
            width=width,
            height=height,
            settings=settings,
            kf_wf=kf_wf,
            i2v_wf=i2v_wf,
            is_sim=is_sim,
            max_retries=int(settings.get("defaults", {}).get("max_retries", 2)),
            force_rebuild_media=True,
            simulate_video_error=simulate_video_error,
        )

        # Re-assemble ONLY the affected chapter + instant master concat
        ch_mp4 = ch_dir / f"chapter_{target_chapter['idx']:02d}.mp4"
        ch_srt = ch_dir / f"chapter_{target_chapter['idx']:02d}.srt"
        ch_vtt = ch_dir / f"chapter_{target_chapter['idx']:02d}.vtt"
        bgm_vol = float(settings.get("bgm", {}).get("volume", 0.22))
        ch_dur = await self._assemble_chapter_by_id(
            project_id, target_chapter["id"], bool(project["burn_subtitles"]), bgm_vol, ch_mp4, ch_srt, ch_vtt
        )
        async with get_db() as conn:
            await conn.execute(
                "UPDATE chapters SET duration_sec = ?, updated_at = ? WHERE id = ?",
                (ch_dur, utc_now(), target_chapter["id"]),
            )
            await conn.commit()
        await self._assemble_master_from_db(project_id)
        await self._log(project_id, "edit", f"샷 #{refreshed_shot['global_idx']} 교체 및 마스터 MP4 증분 재합성 완료 (상태: {status}).")
        await event_bus.publish(project_id, "refresh", {"stage": "edit", "shot_id": shot_id})
        return await self._fetch_shot(shot_id) or refreshed_shot

    async def regenerate_character(self, project_id: str, char_id: str) -> dict[str, Any]:
        settings = await get_settings()
        project = await fetch_project_detail(project_id)
        if not project:
            raise ValueError("프로젝트 없음")
        char_row = next((c for c in project["characters"] if c["id"] == char_id), None)
        if not char_row:
            raise ValueError("캐릭터 없음")
        style_info = STYLE_PRESETS.get(project["style_preset"], STYLE_PRESETS["cinematic_live"])
        out_png = project_dir(project_id) / "bible" / f"{char_id}.png"
        wf = await get_workflow("flux_character_sheet")
        is_sim = settings.get("execution_mode", "simulator") != "live_gpu"
        await self._generate_character_asset(char_row, project["style_preset"], style_info, out_png, settings, wf, is_sim)
        rel = _rel_media(project_id, out_png)
        async with get_db() as conn:
            await conn.execute(
                "UPDATE characters SET ref_image_path = ?, status = 'done', updated_at = ? WHERE id = ?",
                (rel, utc_now(), char_id),
            )
            await conn.commit()
        await self._log(project_id, "bible_assets", f"캐릭터 시트 재생성 완료: {char_row['name']}")
        await event_bus.publish(project_id, "refresh", {"stage": "bible_assets"})
        return {**char_row, "ref_image_path": rel, "status": "done"}

    async def regenerate_location(self, project_id: str, loc_id: str) -> dict[str, Any]:
        settings = await get_settings()
        project = await fetch_project_detail(project_id)
        if not project:
            raise ValueError("프로젝트 없음")
        loc_row = next((l for l in project["locations"] if l["id"] == loc_id), None)
        if not loc_row:
            raise ValueError("장소 없음")
        style_info = STYLE_PRESETS.get(project["style_preset"], STYLE_PRESETS["cinematic_live"])
        out_png = project_dir(project_id) / "bible" / f"{loc_id}.png"
        wf = await get_workflow("flux_character_sheet")
        is_sim = settings.get("execution_mode", "simulator") != "live_gpu"
        await self._generate_location_asset(loc_row, project["style_preset"], style_info, out_png, settings, wf, is_sim)
        rel = _rel_media(project_id, out_png)
        async with get_db() as conn:
            await conn.execute(
                "UPDATE locations SET ref_image_path = ?, status = 'done', updated_at = ? WHERE id = ?",
                (rel, utc_now(), loc_id),
            )
            await conn.commit()
        await self._log(project_id, "bible_assets", f"장소 플레이트 재생성 완료: {loc_row['name']}")
        await event_bus.publish(project_id, "refresh", {"stage": "bible_assets"})
        return {**loc_row, "ref_image_path": rel, "status": "done"}

    async def upgrade_to_full_video(
        self,
        project_id: str,
        chapter_id: str | None = None,
        scene_id: str | None = None,
        shot_ids: list[str] | None = None,
    ) -> int:
        """Promote animatic shots (whole project, chapter, scene, or subset) to Full AI Video reusing script/keyframes/TTS/BGM."""
        clauses = ["project_id = ?"]
        params: list[Any] = [project_id]
        if chapter_id:
            clauses.append("chapter_id = ?")
            params.append(chapter_id)
        if scene_id:
            clauses.append("scene_id = ?")
            params.append(scene_id)
        if shot_ids:
            placeholders = ",".join("?" for _ in shot_ids)
            clauses.append(f"id IN ({placeholders})")
            params.extend(shot_ids)

        where_sql = " AND ".join(clauses)
        async with get_db() as conn:
            cur = await conn.execute(
                f"UPDATE shots SET render_tier = 'full_video', status = 'pending', updated_at = ? WHERE {where_sql}",
                [utc_now(), *params],
            )
            count = cur.rowcount
            if not chapter_id and not scene_id and not shot_ids:
                await conn.execute(
                    "UPDATE projects SET quality_tier = 'full_video', updated_at = ? WHERE id = ?",
                    (utc_now(), project_id),
                )
            await conn.commit()

        await self._log(project_id, "upgrade", f"{count}개 샷을 풀 AI 비디오(I2V) 티어로 승격했습니다. 기존 키프레임·TTS·BGM을 재사용합니다.")
        await self.start_project(project_id)
        return count

    async def retry_fallback_shots(self, project_id: str) -> int:
        async with get_db() as conn:
            cur = await conn.execute(
                "UPDATE shots SET status = 'pending', last_error = NULL, updated_at = ? WHERE project_id = ? AND status = 'fallback'",
                (utc_now(), project_id),
            )
            count = cur.rowcount
            await conn.commit()
        if count > 0:
            await self._log(project_id, "retry", f"폴백 샷 {count}개를 재시도 큐에 등록했습니다.")
            await self.start_project(project_id)
        return count


    async def _renumber_project_shots(self, project_id: str) -> None:
        async with get_db() as conn:
            chapters = await (
                await conn.execute("SELECT id FROM chapters WHERE project_id = ? ORDER BY idx ASC", (project_id,))
            ).fetchall()
            global_idx = 0
            for ch in chapters:
                scenes = await (
                    await conn.execute(
                        "SELECT id FROM scenes WHERE chapter_id = ? ORDER BY idx ASC", (ch["id"],)
                    )
                ).fetchall()
                for sc in scenes:
                    shots = await (
                        await conn.execute(
                            "SELECT id FROM shots WHERE scene_id = ? ORDER BY idx ASC, rowid ASC", (sc["id"],)
                        )
                    ).fetchall()
                    for local_idx, sh in enumerate(shots, start=1):
                        global_idx += 1
                        await conn.execute(
                            "UPDATE shots SET idx = ?, global_idx = ? WHERE id = ?",
                            (local_idx, global_idx, sh["id"]),
                        )
            await conn.commit()

    async def reroll_shot(self, project_id: str, shot_id: str) -> dict[str, Any]:
        """Fast 1-click re-take with a guaranteed fresh random seed."""
        existing = await self._fetch_shot(shot_id)
        if not existing or existing["project_id"] != project_id:
            raise ValueError("샷을 찾을 수 없습니다.")
        cur_seed = int(existing.get("seed", 1))
        new_seed = random.randint(1000, 999999)
        while new_seed == cur_seed:
            new_seed = random.randint(1000, 999999)
        return await self.regenerate_shot(
            project_id,
            shot_id,
            updates={"seed": new_seed, "auto_translate_prompt": False},
        )

    async def add_shot(self, project_id: str, scene_id: str, req_data: dict[str, Any]) -> dict[str, Any]:
        """Insert a new shot into a scene, render ONLY that shot clip, and incrementally re-stitch chapter + master MP4."""
        settings = await get_settings()
        project = await fetch_project_detail(project_id)
        if not project:
            raise ValueError("프로젝트를 찾을 수 없습니다.")

        target_chapter = None
        target_scene = None
        for ch in project["chapters"]:
            for sc in ch["scenes"]:
                if sc["id"] == scene_id:
                    target_chapter = ch
                    target_scene = sc
                    break
        if not target_chapter or not target_scene:
            raise ValueError("씬을 찾을 수 없습니다.")

        char_by_id = {c["id"]: c for c in project["characters"]}
        loc_by_id = {l["id"]: l for l in project["locations"]}
        style_info = STYLE_PRESETS.get(project["style_preset"], STYLE_PRESETS["cinematic_live"])

        speaker_id = req_data.get("speaker_character_id") or None
        if speaker_id and speaker_id not in char_by_id:
            speaker_id = None
        cast_ids = [speaker_id] if speaker_id else ([project["characters"][0]["id"]] if project["characters"] else [])
        cast_dnas = [char_by_id[cid]["visual_dna_en"] for cid in cast_ids if cid in char_by_id]
        loc_dna = loc_by_id.get(target_scene.get("location_id") or "", {}).get("visual_dna_en", "")

        prompt_ko = str(req_data["prompt_ko"]).strip()
        prompt_en = await translate_or_optimize_prompt(prompt_ko, project["style_preset"], cast_dnas, loc_dna, settings)

        existing_shots = target_scene["shots"]
        insert_after = req_data.get("insert_after_shot_id")
        insert_pos = len(existing_shots)
        if insert_after:
            for i, sh in enumerate(existing_shots):
                if sh["id"] == insert_after:
                    insert_pos = i + 1
                    break

        shot_id = new_id("sh")
        now = utc_now()
        render_tier = req_data.get("render_tier") or project["quality_tier"]
        seed = random.randint(1000, 999999)

        # Shift subsequent shots in the scene to preserve insertion position cleanly
        async with get_db() as conn:
            await conn.execute(
                "UPDATE shots SET idx = idx + 1 WHERE scene_id = ? AND idx >= ?",
                (scene_id, insert_pos + 1),
            )
            await conn.execute(
                """
                INSERT INTO shots (
                    id, project_id, chapter_id, scene_id, idx, global_idx,
                    shot_type, camera_motion, prompt_ko, prompt_en, negative_prompt_en,
                    character_ids_json, speaker_character_id, dialogue_text,
                    duration_sec, seed, render_tier, chain_from_prev_frame, status, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, 'pending', ?)
                """,
                (
                    shot_id,
                    project_id,
                    target_chapter["id"],
                    scene_id,
                    insert_pos + 1,
                    project["stats"]["shots"] + 1,
                    req_data.get("shot_type") or "medium",
                    req_data.get("camera_motion") or "zoom_in",
                    prompt_ko,
                    prompt_en,
                    style_info["negative_prompt_en"],
                    json.dumps(cast_ids),
                    speaker_id,
                    (req_data.get("dialogue_text") or "").strip(),
                    float(req_data.get("duration_sec") or 5.5),
                    seed,
                    render_tier,
                    now,
                ),
            )
            await conn.commit()

        await self._renumber_project_shots(project_id)
        created_shot = await self._fetch_shot(shot_id)
        assert created_shot is not None

        pdir = project_dir(project_id)
        ch_dir = pdir / "chapters" / f"ch_{target_chapter['idx']:02d}"
        width, height = get_resolution(project["aspect_ratio"])
        is_sim = settings.get("execution_mode", "simulator") != "live_gpu"
        kf_wf = await get_workflow("flux_shot_keyframe_ref")
        i2v_wf = await get_workflow("wan_i2v")
        prev_clip_abs = (
            _abs_media(project_id, existing_shots[insert_pos - 1].get("clip_path"))
            if insert_pos > 0 and existing_shots
            else None
        )

        await self._log(project_id, "edit", f"새 샷 #{created_shot['global_idx']} 추가 및 렌더링 시작...")
        await self._render_single_shot(
            project_id=project_id,
            project=project,
            ch_dir=ch_dir,
            sc_row=target_scene,
            sh_row=created_shot,
            char_by_id=char_by_id,
            loc_by_id=loc_by_id,
            prev_clip_path=prev_clip_abs,
            width=width,
            height=height,
            settings=settings,
            kf_wf=kf_wf,
            i2v_wf=i2v_wf,
            is_sim=is_sim,
            max_retries=int(settings.get("defaults", {}).get("max_retries", 2)),
            force_rebuild_media=True,
        )

        ch_mp4 = ch_dir / f"chapter_{target_chapter['idx']:02d}.mp4"
        ch_srt = ch_dir / f"chapter_{target_chapter['idx']:02d}.srt"
        ch_vtt = ch_dir / f"chapter_{target_chapter['idx']:02d}.vtt"
        bgm_vol = float(settings.get("bgm", {}).get("volume", 0.22))
        ch_dur = await self._assemble_chapter_by_id(
            project_id, target_chapter["id"], bool(project["burn_subtitles"]), bgm_vol, ch_mp4, ch_srt, ch_vtt
        )
        async with get_db() as conn:
            await conn.execute(
                "UPDATE chapters SET duration_sec = ?, updated_at = ? WHERE id = ?",
                (ch_dur, utc_now(), target_chapter["id"]),
            )
            await conn.commit()
        await self._assemble_master_from_db(project_id)
        await self._log(project_id, "edit", f"새 샷 #{created_shot['global_idx']} 추가 및 마스터 MP4 재합성 완료.")
        await event_bus.publish(project_id, "refresh", {"stage": "edit", "shot_id": shot_id})
        return await self._fetch_shot(shot_id) or created_shot

    async def delete_shot(self, project_id: str, shot_id: str) -> dict[str, Any]:
        """Delete a shot, clean up its media files, renumber, and re-stitch chapter + master MP4 without re-rendering."""
        settings = await get_settings()
        project = await fetch_project_detail(project_id)
        if not project:
            raise ValueError("프로젝트를 찾을 수 없습니다.")

        target_chapter = None
        target_shot = None
        for ch in project["chapters"]:
            for sc in ch["scenes"]:
                for sh in sc["shots"]:
                    if sh["id"] == shot_id:
                        target_chapter = ch
                        target_shot = sh
                        break
        if not target_chapter or not target_shot:
            raise ValueError("샷을 찾을 수 없습니다.")

        ch_shot_count = sum(len(sc["shots"]) for sc in target_chapter["scenes"])
        if ch_shot_count <= 1:
            raise ValueError("챕터에는 최소 1개의 샷이 남아 있어야 합니다.")

        # Delete shot files
        for rel_key in ("keyframe_path", "audio_path", "raw_video_path", "clip_path"):
            p = _abs_media(project_id, target_shot.get(rel_key))
            if p and p.exists():
                p.unlink(missing_ok=True)

        async with get_db() as conn:
            await conn.execute("DELETE FROM shots WHERE id = ? AND project_id = ?", (shot_id, project_id))
            await conn.commit()

        await self._renumber_project_shots(project_id)

        pdir = project_dir(project_id)
        ch_dir = pdir / "chapters" / f"ch_{target_chapter['idx']:02d}"
        ch_mp4 = ch_dir / f"chapter_{target_chapter['idx']:02d}.mp4"
        ch_srt = ch_dir / f"chapter_{target_chapter['idx']:02d}.srt"
        ch_vtt = ch_dir / f"chapter_{target_chapter['idx']:02d}.vtt"
        bgm_vol = float(settings.get("bgm", {}).get("volume", 0.22))
        ch_dur = await self._assemble_chapter_by_id(
            project_id, target_chapter["id"], bool(project["burn_subtitles"]), bgm_vol, ch_mp4, ch_srt, ch_vtt
        )
        async with get_db() as conn:
            await conn.execute(
                "UPDATE chapters SET duration_sec = ?, updated_at = ? WHERE id = ?",
                (ch_dur, utc_now(), target_chapter["id"]),
            )
            await conn.commit()
        await self._assemble_master_from_db(project_id)
        await self._log(project_id, "edit", f"샷 #{target_shot['global_idx']} 삭제 및 마스터 MP4 재합성 완료.")
        await event_bus.publish(project_id, "refresh", {"stage": "edit"})
        return {"ok": True, "deleted_shot_id": shot_id}

    async def reorder_scene_shots(
        self, project_id: str, scene_id: str, ordered_shot_ids: list[str]
    ) -> list[dict[str, Any]]:
        """Reorder shots within a scene and instantly re-stitch chapter + master MP4 with zero re-rendering."""
        settings = await get_settings()
        project = await fetch_project_detail(project_id)
        if not project:
            raise ValueError("프로젝트를 찾을 수 없습니다.")

        target_chapter = None
        target_scene = None
        for ch in project["chapters"]:
            for sc in ch["scenes"]:
                if sc["id"] == scene_id:
                    target_chapter = ch
                    target_scene = sc
                    break
        if not target_chapter or not target_scene:
            raise ValueError("씬을 찾을 수 없습니다.")

        existing_ids = [s["id"] for s in target_scene["shots"]]
        if len(ordered_shot_ids) != len(existing_ids) or set(ordered_shot_ids) != set(existing_ids):
            raise ValueError("재정렬할 샷 ID 목록이 현재 씬 구성과 일치하지 않습니다.")

        now = utc_now()
        async with get_db() as conn:
            for new_idx, sid in enumerate(ordered_shot_ids, start=1):
                await conn.execute(
                    "UPDATE shots SET idx = ?, updated_at = ? WHERE id = ? AND scene_id = ?",
                    (new_idx, now, sid, scene_id),
                )
            await conn.commit()

        await self._renumber_project_shots(project_id)

        pdir = project_dir(project_id)
        ch_dir = pdir / "chapters" / f"ch_{target_chapter['idx']:02d}"
        ch_mp4 = ch_dir / f"chapter_{target_chapter['idx']:02d}.mp4"
        ch_srt = ch_dir / f"chapter_{target_chapter['idx']:02d}.srt"
        ch_vtt = ch_dir / f"chapter_{target_chapter['idx']:02d}.vtt"
        bgm_vol = float(settings.get("bgm", {}).get("volume", 0.22))
        ch_dur = await self._assemble_chapter_by_id(
            project_id, target_chapter["id"], bool(project["burn_subtitles"]), bgm_vol, ch_mp4, ch_srt, ch_vtt
        )
        async with get_db() as conn:
            await conn.execute(
                "UPDATE chapters SET duration_sec = ?, updated_at = ? WHERE id = ?",
                (ch_dur, utc_now(), target_chapter["id"]),
            )
            await conn.commit()
        await self._assemble_master_from_db(project_id)
        await self._log(project_id, "edit", f"씬 '{target_scene['title']}' 샷 순서 변경 및 마스터 MP4 재합성 완료.")
        await event_bus.publish(project_id, "refresh", {"stage": "edit"})

        refreshed = await fetch_project_detail(project_id)
        for ch in (refreshed or {}).get("chapters", []):
            for sc in ch["scenes"]:
                if sc["id"] == scene_id:
                    return sc["shots"]
        return []


pipeline_manager = PipelineManager()
