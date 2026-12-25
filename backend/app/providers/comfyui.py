"""ComfyUI Native API client with multi-GPU node pool, placeholder injection, and custom node mappings."""

from __future__ import annotations

import asyncio
import copy
import os
import re
import time
from pathlib import Path
from typing import Any

import httpx

PLACEHOLDER_EXACT_RE = re.compile(r"^\{\{([A-Z0-9_]+)\}\}$")
PLACEHOLDER_ANY_RE = re.compile(r"\{\{([A-Z0-9_]+)\}\}")


def inject_workflow_template(
    template: dict[str, Any],
    variables: dict[str, Any],
    node_mappings: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Recursively substitute {{TOKEN}} placeholders while preserving numeric types, plus explicit node mappings.

    node_mappings format (optional):
      { "PROMPT": {"node_id": "4", "input": "text"}, "SEED": {"node_id": "7", "input": "seed"} }
    """
    wf = copy.deepcopy(template)
    # Remove CineForge metadata block before sending to ComfyUI /prompt
    wf.pop("_cineforge_meta", None)

    def _replace(obj: Any) -> Any:
        if isinstance(obj, dict):
            return {k: _replace(v) for k, v in obj.items()}
        if isinstance(obj, list):
            return [_replace(v) for v in obj]
        if isinstance(obj, str):
            exact = PLACEHOLDER_EXACT_RE.match(obj.strip())
            if exact:
                key = exact.group(1)
                if key in variables:
                    return variables[key]
                return obj

            def _sub(match: re.Match[str]) -> str:
                key = match.group(1)
                return str(variables[key]) if key in variables else match.group(0)

            return PLACEHOLDER_ANY_RE.sub(_sub, obj)
        return obj

    wf = _replace(wf)

    if node_mappings:
        for var_name, target in node_mappings.items():
            if var_name not in variables or not isinstance(target, dict):
                continue
            node_id = str(target.get("node_id", ""))
            input_key = str(target.get("input", ""))
            if node_id in wf and isinstance(wf[node_id], dict) and input_key:
                wf[node_id].setdefault("inputs", {})[input_key] = variables[var_name]

    return wf


async def check_node_health(url: str) -> dict[str, Any]:
    clean_url = url.rstrip("/")
    t0 = time.monotonic()
    try:
        async with httpx.AsyncClient(timeout=6.0) as client:
            stats_resp = await client.get(f"{clean_url}/system_stats")
            stats_resp.raise_for_status()
            stats = stats_resp.json()
            queue_depth = 0
            try:
                q_resp = await client.get(f"{clean_url}/queue")
                if q_resp.status_code == 200:
                    q_data = q_resp.json()
                    queue_depth = len(q_data.get("queue_running", [])) + len(q_data.get("queue_pending", []))
            except Exception:  # noqa: BLE001
                pass
            devices = stats.get("devices", [])
            gpu_name = devices[0].get("name", "Unknown GPU") if devices else "CPU"
            vram_free_gb = round(devices[0].get("vram_free", 0) / (1024**3), 1) if devices else 0.0
            vram_total_gb = round(devices[0].get("vram_total", 0) / (1024**3), 1) if devices else 0.0
            return {
                "ok": True,
                "url": clean_url,
                "latency_ms": round((time.monotonic() - t0) * 1000, 1),
                "gpu_name": gpu_name,
                "vram_free_gb": vram_free_gb,
                "vram_total_gb": vram_total_gb,
                "queue_depth": queue_depth,
                "message": f"정상 ({gpu_name}, 여유 VRAM {vram_free_gb}/{vram_total_gb} GB)",
            }
    except Exception as exc:  # noqa: BLE001
        return {
            "ok": False,
            "url": clean_url,
            "latency_ms": round((time.monotonic() - t0) * 1000, 1),
            "gpu_name": None,
            "vram_free_gb": 0.0,
            "vram_total_gb": 0.0,
            "queue_depth": 0,
            "message": f"연결 불가: {exc}",
        }


class ComfyUINodePool:
    """Multi-GPU ComfyUI dispatcher using least-busy selection and per-node concurrency semaphores."""

    def __init__(self) -> None:
        self._in_flight: dict[str, int] = {}
        self._lock = asyncio.Lock()

    async def _pick_node(self, nodes: list[dict[str, Any]]) -> dict[str, Any]:
        enabled = [n for n in nodes if n.get("enabled", True) and n.get("url")]
        if not enabled:
            raise RuntimeError("활성화된 ComfyUI GPU 노드가 없습니다. 설정에서 노드 URL을 추가하세요.")
        async with self._lock:
            best = min(enabled, key=lambda n: self._in_flight.get(n["url"].rstrip("/"), 0))
            key = best["url"].rstrip("/")
            self._in_flight[key] = self._in_flight.get(key, 0) + 1
            return best

    async def _release_node(self, url: str) -> None:
        key = url.rstrip("/")
        async with self._lock:
            self._in_flight[key] = max(0, self._in_flight.get(key, 1) - 1)

    async def upload_image(self, client: httpx.AsyncClient, base_url: str, local_path: Path) -> str:
        with open(local_path, "rb") as f:
            files = {"image": (local_path.name, f, "image/png")}
            resp = await client.post(
                f"{base_url}/upload/image",
                files=files,
                data={"overwrite": "true"},
            )
            resp.raise_for_status()
            return resp.json()["name"]

    async def run_workflow(
        self,
        nodes: list[dict[str, Any]],
        template: dict[str, Any],
        variables: dict[str, Any],
        out_path: Path,
        upload_files: dict[str, Path] | None = None,
        node_mappings: dict[str, Any] | None = None,
        expected_media: str = "image",  # "image" | "video" | "audio"
        timeout_sec: float = 240.0,
    ) -> Path:
        node = await self._pick_node(nodes)
        base_url = node["url"].rstrip("/")
        try:
            async with httpx.AsyncClient(timeout=timeout_sec) as client:
                final_vars = dict(variables)
                if upload_files:
                    for token, fpath in upload_files.items():
                        if fpath and fpath.exists():
                            uploaded_name = await self.upload_image(client, base_url, fpath)
                            final_vars[token] = uploaded_name

                prompt_graph = inject_workflow_template(template, final_vars, node_mappings)
                resp = await client.post(f"{base_url}/prompt", json={"prompt": prompt_graph})
                resp.raise_for_status()
                prompt_id = resp.json()["prompt_id"]

                deadline = time.monotonic() + timeout_sec
                outputs: dict[str, Any] | None = None
                while time.monotonic() < deadline:
                    await asyncio.sleep(1.5)
                    h_resp = await client.get(f"{base_url}/history/{prompt_id}")
                    if h_resp.status_code != 200:
                        continue
                    h_data = h_resp.json()
                    if prompt_id in h_data:
                        status_info = h_data[prompt_id].get("status", {})
                        if status_info.get("status_str") == "error":
                            raise RuntimeError(f"ComfyUI 실행 오류: {status_info}")
                        outputs = h_data[prompt_id].get("outputs", {})
                        break

                if not outputs:
                    raise TimeoutError(f"ComfyUI 작업 타임아웃 ({timeout_sec}s): {prompt_id}")

                file_meta = _find_output_file(outputs, expected_media)
                if not file_meta:
                    raise RuntimeError(f"ComfyUI 결과에서 '{expected_media}' 파일을 찾지 못했습니다.")

                params = {
                    "filename": file_meta["filename"],
                    "subfolder": file_meta.get("subfolder", ""),
                    "type": file_meta.get("type", "output"),
                }
                dl = await client.get(f"{base_url}/view", params=params)
                dl.raise_for_status()

                out_path.parent.mkdir(parents=True, exist_ok=True)
                tmp = out_path.with_suffix(f".tmp{out_path.suffix}")
                tmp.write_bytes(dl.content)
                os.replace(tmp, out_path)
                return out_path
        finally:
            await self._release_node(base_url)


def _find_output_file(outputs: dict[str, Any], expected_media: str) -> dict[str, Any] | None:
    key_priority = {
        "video": ("gifs", "videos", "images"),
        "audio": ("audio", "audios"),
        "image": ("images",),
    }.get(expected_media, ("images", "gifs", "videos", "audio"))
    for _node_id, node_out in outputs.items():
        if not isinstance(node_out, dict):
            continue
        for k in key_priority:
            items = node_out.get(k)
            if isinstance(items, list) and items:
                return items[0]
    return None


comfy_pool = ComfyUINodePool()
