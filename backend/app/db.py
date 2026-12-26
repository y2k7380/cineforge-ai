"""Async SQLite (WAL mode) persistence layer for CineForge AI."""

from __future__ import annotations

import json
import uuid
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from typing import Any, AsyncIterator

import aiosqlite

from app.config import (
    DB_PATH,
    PROJECTS_DIR,
    WORKFLOW_NAMES,
    default_settings,
    ensure_directories,
    load_default_workflow,
)


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def new_id(prefix: str = "") -> str:
    raw = uuid.uuid4().hex[:12]
    return f"{prefix}_{raw}" if prefix else raw


def project_dir(project_id: str) -> Any:
    d = PROJECTS_DIR / project_id
    d.mkdir(parents=True, exist_ok=True)
    return d


SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS app_settings (
    key TEXT PRIMARY KEY,
    value_json TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS projects (
    id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    logline TEXT NOT NULL DEFAULT '',
    input_mode TEXT NOT NULL,
    input_text TEXT NOT NULL,
    length_preset TEXT NOT NULL,
    quality_tier TEXT NOT NULL,
    aspect_ratio TEXT NOT NULL,
    style_preset TEXT NOT NULL,
    language TEXT NOT NULL DEFAULT 'ko',
    burn_subtitles INTEGER NOT NULL DEFAULT 1,
    status TEXT NOT NULL DEFAULT 'created',
    current_stage TEXT NOT NULL DEFAULT 'idle',
    progress_pct REAL NOT NULL DEFAULT 0.0,
    error_message TEXT,
    master_video_path TEXT,
    master_srt_path TEXT,
    master_vtt_path TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS characters (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL,
    name TEXT NOT NULL,
    role TEXT NOT NULL DEFAULT '',
    bio_ko TEXT NOT NULL DEFAULT '',
    visual_dna_en TEXT NOT NULL DEFAULT '',
    voice_id TEXT NOT NULL DEFAULT 'ko-KR-InJoonNeural',
    seed INTEGER NOT NULL DEFAULT 42,
    ref_image_path TEXT,
    status TEXT NOT NULL DEFAULT 'pending',
    updated_at TEXT NOT NULL,
    FOREIGN KEY (project_id) REFERENCES projects(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS locations (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL,
    name TEXT NOT NULL,
    description_ko TEXT NOT NULL DEFAULT '',
    visual_dna_en TEXT NOT NULL DEFAULT '',
    seed INTEGER NOT NULL DEFAULT 101,
    ref_image_path TEXT,
    status TEXT NOT NULL DEFAULT 'pending',
    updated_at TEXT NOT NULL,
    FOREIGN KEY (project_id) REFERENCES projects(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS chapters (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL,
    idx INTEGER NOT NULL,
    title TEXT NOT NULL,
    summary_ko TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'pending',
    video_path TEXT,
    srt_path TEXT,
    vtt_path TEXT,
    duration_sec REAL NOT NULL DEFAULT 0.0,
    updated_at TEXT NOT NULL,
    FOREIGN KEY (project_id) REFERENCES projects(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS scenes (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL,
    chapter_id TEXT NOT NULL,
    idx INTEGER NOT NULL,
    title TEXT NOT NULL,
    location_id TEXT,
    time_of_day TEXT NOT NULL DEFAULT 'night',
    mood TEXT NOT NULL DEFAULT 'noir',
    bgm_prompt_en TEXT NOT NULL DEFAULT '',
    bgm_audio_path TEXT,
    status TEXT NOT NULL DEFAULT 'pending',
    FOREIGN KEY (project_id) REFERENCES projects(id) ON DELETE CASCADE,
    FOREIGN KEY (chapter_id) REFERENCES chapters(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS shots (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL,
    chapter_id TEXT NOT NULL,
    scene_id TEXT NOT NULL,
    idx INTEGER NOT NULL,
    global_idx INTEGER NOT NULL,
    shot_type TEXT NOT NULL DEFAULT 'medium',
    camera_motion TEXT NOT NULL DEFAULT 'zoom_in',
    prompt_ko TEXT NOT NULL DEFAULT '',
    prompt_en TEXT NOT NULL DEFAULT '',
    negative_prompt_en TEXT NOT NULL DEFAULT '',
    character_ids_json TEXT NOT NULL DEFAULT '[]',
    speaker_character_id TEXT,
    dialogue_text TEXT NOT NULL DEFAULT '',
    duration_sec REAL NOT NULL DEFAULT 5.0,
    seed INTEGER NOT NULL DEFAULT 1,
    render_tier TEXT NOT NULL DEFAULT 'animatic',
    chain_from_prev_frame INTEGER NOT NULL DEFAULT 0,
    keyframe_path TEXT,
    raw_video_path TEXT,
    audio_path TEXT,
    clip_path TEXT,
    status TEXT NOT NULL DEFAULT 'pending',
    attempts INTEGER NOT NULL DEFAULT 0,
    last_error TEXT,
    version INTEGER NOT NULL DEFAULT 1,
    updated_at TEXT NOT NULL,
    FOREIGN KEY (project_id) REFERENCES projects(id) ON DELETE CASCADE,
    FOREIGN KEY (chapter_id) REFERENCES chapters(id) ON DELETE CASCADE,
    FOREIGN KEY (scene_id) REFERENCES scenes(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS pipeline_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id TEXT NOT NULL,
    level TEXT NOT NULL DEFAULT 'info',
    stage TEXT NOT NULL DEFAULT 'system',
    message TEXT NOT NULL,
    created_at TEXT NOT NULL,
    FOREIGN KEY (project_id) REFERENCES projects(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_chars_project ON characters(project_id);
CREATE INDEX IF NOT EXISTS idx_locs_project ON locations(project_id);
CREATE INDEX IF NOT EXISTS idx_chapters_project ON chapters(project_id, idx);
CREATE INDEX IF NOT EXISTS idx_scenes_chapter ON scenes(chapter_id, idx);
CREATE INDEX IF NOT EXISTS idx_shots_project ON shots(project_id, global_idx);
CREATE INDEX IF NOT EXISTS idx_shots_scene ON shots(scene_id, idx);
CREATE INDEX IF NOT EXISTS idx_logs_project ON pipeline_logs(project_id, id);
"""


@asynccontextmanager
async def get_db() -> AsyncIterator[aiosqlite.Connection]:
    ensure_directories()
    conn = await aiosqlite.connect(str(DB_PATH))
    conn.row_factory = aiosqlite.Row
    await conn.execute("PRAGMA journal_mode=WAL;")
    await conn.execute("PRAGMA busy_timeout=5000;")
    await conn.execute("PRAGMA foreign_keys=ON;")
    try:
        yield conn
    finally:
        await conn.close()


async def init_db() -> None:
    ensure_directories()
    async with get_db() as conn:
        await conn.executescript(SCHEMA_SQL)

        # Ensure default global settings exist
        row = await (await conn.execute("SELECT value_json FROM app_settings WHERE key = 'config'")).fetchone()
        if not row:
            await conn.execute(
                "INSERT INTO app_settings (key, value_json, updated_at) VALUES (?, ?, ?)",
                ("config", json.dumps(default_settings(), ensure_ascii=False), utc_now()),
            )

        # Crash-safe recovery: mark any stale running jobs as paused/pending
        now = utc_now()
        await conn.execute(
            "UPDATE projects SET status = 'paused', current_stage = 'paused', updated_at = ? WHERE status = 'running'",
            (now,),
        )
        await conn.execute(
            "UPDATE shots SET status = 'pending', updated_at = ? WHERE status = 'running'",
            (now,),
        )
        await conn.commit()


def _deep_merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    result = dict(base)
    for k, v in override.items():
        if isinstance(v, dict) and isinstance(result.get(k), dict):
            result[k] = _deep_merge(result[k], v)
        else:
            result[k] = v
    return result


async def get_settings() -> dict[str, Any]:
    base = default_settings()
    async with get_db() as conn:
        row = await (await conn.execute("SELECT value_json FROM app_settings WHERE key = 'config'")).fetchone()
        if row:
            stored = json.loads(row["value_json"])
            return _deep_merge(base, stored)
    return base


async def save_settings(updates: dict[str, Any]) -> dict[str, Any]:
    current = await get_settings()
    merged = _deep_merge(current, updates)
    async with get_db() as conn:
        await conn.execute(
            """
            INSERT INTO app_settings (key, value_json, updated_at)
            VALUES ('config', ?, ?)
            ON CONFLICT(key) DO UPDATE SET value_json = excluded.value_json, updated_at = excluded.updated_at
            """,
            (json.dumps(merged, ensure_ascii=False), utc_now()),
        )
        await conn.commit()
    return merged


async def get_workflow(name: str) -> dict[str, Any]:
    default_tpl = load_default_workflow(name)
    async with get_db() as conn:
        row = await (
            await conn.execute("SELECT value_json FROM app_settings WHERE key = ?", (f"workflow:{name}",))
        ).fetchone()
        if row:
            data = json.loads(row["value_json"])
            return {
                "name": name,
                "template": data.get("template", default_tpl),
                "node_mappings": data.get("node_mappings"),
                "is_custom": True,
            }
    return {
        "name": name,
        "template": default_tpl,
        "node_mappings": None,
        "is_custom": False,
    }


async def list_workflows() -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    for meta in WORKFLOW_NAMES:
        wf = await get_workflow(meta["name"])
        items.append({**meta, **wf})
    return items


async def save_workflow(name: str, template: dict[str, Any], node_mappings: dict[str, Any] | None = None) -> dict[str, Any]:
    payload = {"template": template, "node_mappings": node_mappings}
    async with get_db() as conn:
        await conn.execute(
            """
            INSERT INTO app_settings (key, value_json, updated_at)
            VALUES (?, ?, ?)
            ON CONFLICT(key) DO UPDATE SET value_json = excluded.value_json, updated_at = excluded.updated_at
            """,
            (f"workflow:{name}", json.dumps(payload, ensure_ascii=False), utc_now()),
        )
        await conn.commit()
    return await get_workflow(name)


async def reset_workflow(name: str) -> dict[str, Any]:
    async with get_db() as conn:
        await conn.execute("DELETE FROM app_settings WHERE key = ?", (f"workflow:{name}",))
        await conn.commit()
    return await get_workflow(name)


async def add_log(project_id: str, stage: str, message: str, level: str = "info") -> dict[str, Any]:
    ts = utc_now()
    async with get_db() as conn:
        cur = await conn.execute(
            "INSERT INTO pipeline_logs (project_id, level, stage, message, created_at) VALUES (?, ?, ?, ?, ?)",
            (project_id, level, stage, message, ts),
        )
        await conn.commit()
        return {
            "id": cur.lastrowid,
            "project_id": project_id,
            "level": level,
            "stage": stage,
            "message": message,
            "created_at": ts,
        }


async def fetch_project_summary_list() -> list[dict[str, Any]]:
    async with get_db() as conn:
        rows = await (
            await conn.execute(
                """
                SELECT p.*,
                  (SELECT COUNT(*) FROM chapters c WHERE c.project_id = p.id) AS chapter_count,
                  (SELECT COUNT(*) FROM shots s WHERE s.project_id = p.id) AS shot_count,
                  (SELECT COUNT(*) FROM shots s WHERE s.project_id = p.id AND s.status IN ('done', 'fallback')) AS completed_shots,
                  (SELECT COUNT(*) FROM shots s WHERE s.project_id = p.id AND s.status = 'fallback') AS fallback_shots,
                  (SELECT s.keyframe_path FROM shots s WHERE s.project_id = p.id AND s.keyframe_path IS NOT NULL ORDER BY s.global_idx ASC LIMIT 1) AS thumbnail_path,
                  COALESCE((SELECT SUM(c.duration_sec) FROM chapters c WHERE c.project_id = p.id), 0.0) AS total_duration_sec
                FROM projects p
                ORDER BY p.updated_at DESC
                """
            )
        ).fetchall()
        result = []
        for r in rows:
            d = dict(r)
            d["burn_subtitles"] = bool(d["burn_subtitles"])
            result.append(d)
        return result


async def fetch_project_detail(project_id: str) -> dict[str, Any] | None:
    async with get_db() as conn:
        p_row = await (await conn.execute("SELECT * FROM projects WHERE id = ?", (project_id,))).fetchone()
        if not p_row:
            return None
        project = dict(p_row)
        project["burn_subtitles"] = bool(project["burn_subtitles"])

        chars = [
            dict(r)
            for r in await (
                await conn.execute("SELECT * FROM characters WHERE project_id = ? ORDER BY rowid ASC", (project_id,))
            ).fetchall()
        ]
        locs = [
            dict(r)
            for r in await (
                await conn.execute("SELECT * FROM locations WHERE project_id = ? ORDER BY rowid ASC", (project_id,))
            ).fetchall()
        ]
        chapters = [
            dict(r)
            for r in await (
                await conn.execute("SELECT * FROM chapters WHERE project_id = ? ORDER BY idx ASC", (project_id,))
            ).fetchall()
        ]
        scenes = [
            dict(r)
            for r in await (
                await conn.execute("SELECT * FROM scenes WHERE project_id = ? ORDER BY chapter_id, idx ASC", (project_id,))
            ).fetchall()
        ]
        shots_raw = [
            dict(r)
            for r in await (
                await conn.execute("SELECT * FROM shots WHERE project_id = ? ORDER BY global_idx ASC", (project_id,))
            ).fetchall()
        ]
        shots = []
        for s in shots_raw:
            s["character_ids"] = json.loads(s.pop("character_ids_json", "[]"))
            s["chain_from_prev_frame"] = bool(s["chain_from_prev_frame"])
            shots.append(s)

        logs = [
            dict(r)
            for r in await (
                await conn.execute(
                    "SELECT * FROM pipeline_logs WHERE project_id = ? ORDER BY id DESC LIMIT 120",
                    (project_id,),
                )
            ).fetchall()
        ]
        logs.reverse()

        # Nest scenes inside chapters and shots inside scenes
        shots_by_scene: dict[str, list[dict[str, Any]]] = {}
        for s in shots:
            shots_by_scene.setdefault(s["scene_id"], []).append(s)
        scenes_by_chapter: dict[str, list[dict[str, Any]]] = {}
        for sc in scenes:
            sc["shots"] = shots_by_scene.get(sc["id"], [])
            scenes_by_chapter.setdefault(sc["chapter_id"], []).append(sc)
        for ch in chapters:
            ch["scenes"] = scenes_by_chapter.get(ch["id"], [])

        fallback_count = sum(1 for s in shots if s["status"] == "fallback")
        animatic_count = sum(1 for s in shots if s["render_tier"] == "animatic")

        return {
            **project,
            "characters": chars,
            "locations": locs,
            "chapters": chapters,
            "stats": {
                "chapters": len(chapters),
                "scenes": len(scenes),
                "shots": len(shots),
                "completed_shots": sum(1 for s in shots if s["status"] in ("done", "fallback")),
                "fallback_shots": fallback_count,
                "animatic_shots": animatic_count,
            },
            "logs": logs,
        }
