"""Audio providers: multi-speaker Korean TTS (OpenAI-compat / Edge-TTS / offline fallback) & stereo scene BGM."""

from __future__ import annotations

import asyncio
import math
import os
import struct
import wave
from pathlib import Path
from typing import Any

import httpx

from app.config import DEFAULT_AUDIO_CHANNELS, DEFAULT_AUDIO_SAMPLE_RATE


async def _convert_to_standard_wav(src_path: Path, out_wav: Path) -> None:
    out_wav.parent.mkdir(parents=True, exist_ok=True)
    tmp = out_wav.with_suffix(".tmp.wav")
    proc = await asyncio.create_subprocess_exec(
        "ffmpeg",
        "-y",
        "-i",
        str(src_path),
        "-ar",
        str(DEFAULT_AUDIO_SAMPLE_RATE),
        "-ac",
        str(DEFAULT_AUDIO_CHANNELS),
        "-c:a",
        "pcm_s16le",
        str(tmp),
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    _, stderr = await proc.communicate()
    if proc.returncode != 0:
        raise RuntimeError(f"FFmpeg 오디오 변환 실패: {stderr.decode(errors='ignore')[-300:]}")
    os.replace(tmp, out_wav)


def _write_procedural_dialogue_sync(text: str, voice_id: str, out_wav: Path) -> float:
    """Offline fallback cadence tone when remote TTS is unavailable."""
    out_wav.parent.mkdir(parents=True, exist_ok=True)
    sr = DEFAULT_AUDIO_SAMPLE_RATE
    clean_len = max(6, len(text.strip()))
    duration = max(2.2, min(9.5, clean_len * 0.145))
    n_samples = int(sr * duration)

    # Voice pitch fingerprint based on voice_id
    male_hint = any(n in voice_id for n in ("InJoon", "Hyunsu", "BongJin", "GookMin"))
    base_freq = 152.0 if male_hint else 238.0
    tmp = out_wav.with_suffix(".tmp.wav")

    frames = bytearray()
    syllables = max(4, clean_len // 2)
    syl_dur = duration / syllables

    for i in range(n_samples):
        t = i / sr
        syl_idx = int(t / syl_dur)
        local_t = (t % syl_dur) / syl_dur
        # Natural speaking envelope per syllable with subtle pitch contour
        env = math.sin(math.pi * min(1.0, local_t)) ** 1.6
        if syl_idx % 7 == 6:
            env *= 0.18  # brief breathing pause
        freq = base_freq * (1.0 + 0.08 * math.sin(syl_idx * 1.9 + 0.4) - 0.04 * (t / duration))
        val = (
            0.55 * math.sin(2 * math.pi * freq * t)
            + 0.28 * math.sin(2 * math.pi * (freq * 2.0) * t)
            + 0.12 * math.sin(2 * math.pi * (freq * 3.0) * t)
        )
        # Gentle low-volume speaking cue so it sounds clean under BGM
        sample = int(max(-1.0, min(1.0, val * env * 0.22)) * 32767)
        packed = struct.pack("<hh", sample, sample)
        frames.extend(packed)

    with wave.open(str(tmp), "wb") as wf:
        wf.setnchannels(DEFAULT_AUDIO_CHANNELS)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(bytes(frames))
    os.replace(tmp, out_wav)
    return round(duration, 2)


async def probe_audio_duration(path: Path) -> float:
    proc = await asyncio.create_subprocess_exec(
        "ffprobe",
        "-v",
        "error",
        "-show_entries",
        "format=duration",
        "-of",
        "default=noprint_wrappers=1:nokey=1",
        str(path),
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    stdout, _ = await proc.communicate()
    try:
        return round(float(stdout.decode().strip()), 2)
    except ValueError:
        return 3.0


async def synthesize_dialogue(
    text: str,
    voice_id: str,
    settings: dict[str, Any],
    out_wav: Path,
) -> tuple[float, str]:
    """Generate dialogue WAV and return (duration_sec, engine_used)."""
    clean_text = (text or "").strip()
    if not clean_text:
        return 0.0, "none"

    tts_cfg = settings.get("tts", {})
    mode = tts_cfg.get("mode", "edge_tts")
    timeout_sec = float(tts_cfg.get("timeout_sec", 10.0))

    # 1. OpenAI-compatible local TTS server (Kokoro / CosyVoice / Fish-Speech / XTTS)
    if mode == "openai_compat":
        base_url = (tts_cfg.get("base_url") or "http://localhost:8880/v1").rstrip("/")
        api_key = tts_cfg.get("api_key") or "local"
        model = tts_cfg.get("model") or "kokoro"
        tmp_mp3 = out_wav.with_suffix(".tts_raw.mp3")
        try:
            async with httpx.AsyncClient(timeout=max(10.0, timeout_sec)) as client:
                resp = await client.post(
                    f"{base_url}/audio/speech",
                    headers={"Authorization": f"Bearer {api_key}"},
                    json={
                        "model": model,
                        "voice": voice_id,
                        "input": clean_text,
                        "response_format": "mp3",
                    },
                )
                resp.raise_for_status()
                tmp_mp3.write_bytes(resp.content)
            await _convert_to_standard_wav(tmp_mp3, out_wav)
            tmp_mp3.unlink(missing_ok=True)
            dur = await probe_audio_duration(out_wav)
            return dur, "openai_compat"
        except Exception:  # noqa: BLE001
            tmp_mp3.unlink(missing_ok=True)
            # Fall through to Edge-TTS / procedural

    # 2. Edge-TTS Korean Neural Voices (strict timeout to avoid sandbox stalls)
    if mode in ("edge_tts", "openai_compat"):
        tmp_mp3 = out_wav.with_suffix(".edge.mp3")
        try:
            import edge_tts

            comm = edge_tts.Communicate(clean_text, voice=voice_id or "ko-KR-InJoonNeural")
            await asyncio.wait_for(comm.save(str(tmp_mp3)), timeout=min(10.0, timeout_sec))
            if tmp_mp3.exists() and tmp_mp3.stat().st_size > 200:
                await _convert_to_standard_wav(tmp_mp3, out_wav)
                tmp_mp3.unlink(missing_ok=True)
                dur = await probe_audio_duration(out_wav)
                return dur, "edge_tts"
        except Exception:  # noqa: BLE001
            pass
        finally:
            tmp_mp3.unlink(missing_ok=True)

    # 3. Resilient offline procedural fallback
    dur = await asyncio.to_thread(_write_procedural_dialogue_sync, clean_text, voice_id, out_wav)
    return dur, "procedural_fallback"


def _write_procedural_bgm_sync(mood: str, duration_sec: float, out_wav: Path) -> None:
    """Synthesize a warm, cinematic stereo ambient pad soundtrack matched to the scene mood."""
    out_wav.parent.mkdir(parents=True, exist_ok=True)
    sr = DEFAULT_AUDIO_SAMPLE_RATE
    dur = max(4.0, float(duration_sec))
    n_samples = int(sr * dur)

    chords_by_mood: dict[str, list[tuple[float, float, float]]] = {
        "noir": [
            (110.00, 130.81, 164.81),  # Am
            (87.31, 130.81, 164.81),   # Fmaj7
            (98.00, 116.54, 146.83),   # Gm
            (82.41, 123.47, 155.56),   # E
        ],
        "thriller": [
            (92.50, 110.00, 138.59),
            (82.41, 98.00, 123.47),
            (92.50, 116.54, 138.59),
            (73.42, 110.00, 138.59),
        ],
        "tense": [
            (103.83, 123.47, 155.56),
            (98.00, 123.47, 146.83),
            (92.50, 110.00, 146.83),
            (82.41, 110.00, 123.47),
        ],
        "scifi": [
            (110.00, 164.81, 220.00),
            (98.00, 146.83, 196.00),
            (87.31, 130.81, 196.00),
            (110.00, 130.81, 196.00),
        ],
        "hopeful": [
            (130.81, 164.81, 196.00),  # C
            (110.00, 130.81, 196.00),  # Am7
            (87.31, 130.81, 164.81),   # Fmaj7
            (98.00, 146.83, 196.00),   # G
        ],
        "warm": [
            (146.83, 185.00, 220.00),  # D
            (123.47, 146.83, 185.00),  # Bm
            (98.00, 146.83, 185.00),   # Gmaj7
            (110.00, 164.81, 220.00),  # A
        ],
    }
    chords = chords_by_mood.get(mood, chords_by_mood["noir"])
    chord_len = max(4.0, dur / len(chords))
    tmp = out_wav.with_suffix(".tmp.wav")

    # Pre-generate in chunks for speed
    chunk_size = 4096
    with wave.open(str(tmp), "wb") as wf:
        wf.setnchannels(DEFAULT_AUDIO_CHANNELS)
        wf.setsampwidth(2)
        wf.setframerate(sr)

        idx = 0
        while idx < n_samples:
            end = min(n_samples, idx + chunk_size)
            buf = bytearray()
            for i in range(idx, end):
                t = i / sr
                # Master fade in/out (1.2s)
                master = min(1.0, t / 1.2) * min(1.0, (dur - t) / 1.4)
                c_pos = t / chord_len
                c_i = min(len(chords) - 1, int(c_pos))
                c_frac = c_pos - int(c_pos)
                swell = 0.55 + 0.45 * math.sin(math.pi * c_frac)
                f1, f2, f3 = chords[c_i]

                lfo_l = 0.92 + 0.08 * math.sin(2 * math.pi * 0.17 * t)
                lfo_r = 0.92 + 0.08 * math.sin(2 * math.pi * 0.19 * t + 1.1)

                left = (
                    0.40 * math.sin(2 * math.pi * f1 * t)
                    + 0.28 * math.sin(2 * math.pi * (f2 * 1.002) * t)
                    + 0.20 * math.sin(2 * math.pi * f3 * t)
                    + 0.12 * math.sin(2 * math.pi * (f1 * 0.5) * t)
                ) * swell * lfo_l * master * 0.34
                right = (
                    0.40 * math.sin(2 * math.pi * (f1 * 0.998) * t)
                    + 0.28 * math.sin(2 * math.pi * f2 * t)
                    + 0.20 * math.sin(2 * math.pi * (f3 * 1.003) * t)
                    + 0.12 * math.sin(2 * math.pi * (f1 * 0.5) * t)
                ) * swell * lfo_r * master * 0.34

                sl = int(max(-1.0, min(1.0, left)) * 32767)
                sr_v = int(max(-1.0, min(1.0, right)) * 32767)
                buf.extend(struct.pack("<hh", sl, sr_v))
            wf.writeframes(bytes(buf))
            idx = end
    os.replace(tmp, out_wav)


async def generate_scene_bgm(
    mood: str,
    bgm_prompt_en: str,
    duration_sec: float,
    settings: dict[str, Any],
    out_wav: Path,
    workflow_info: dict[str, Any] | None = None,
    seed: int = 777,
) -> str:
    bgm_cfg = settings.get("bgm", {})
    mode = bgm_cfg.get("mode", "procedural")

    if mode == "comfyui" and workflow_info and workflow_info.get("template"):
        try:
            from app.providers.comfyui import comfy_pool

            raw_audio = out_wav.with_suffix(".comfy_raw.wav")
            await comfy_pool.run_workflow(
                nodes=settings.get("comfyui_nodes", []),
                template=workflow_info["template"],
                variables={
                    "BGM_PROMPT": bgm_prompt_en,
                    "DURATION_SEC": round(max(10.0, duration_sec), 1),
                    "SEED": seed,
                },
                out_path=raw_audio,
                node_mappings=workflow_info.get("node_mappings"),
                expected_media="audio",
                timeout_sec=180.0,
            )
            await _convert_to_standard_wav(raw_audio, out_wav)
            raw_audio.unlink(missing_ok=True)
            return "comfyui"
        except Exception:  # noqa: BLE001
            pass

    if mode == "http" and bgm_cfg.get("http_url"):
        raw_audio = out_wav.with_suffix(".http_raw.mp3")
        try:
            headers = {}
            if bgm_cfg.get("api_key"):
                headers["Authorization"] = f"Bearer {bgm_cfg['api_key']}"
            async with httpx.AsyncClient(timeout=120.0) as client:
                resp = await client.post(
                    bgm_cfg["http_url"],
                    headers=headers,
                    json={"prompt": bgm_prompt_en, "duration_sec": duration_sec},
                )
                resp.raise_for_status()
                raw_audio.write_bytes(resp.content)
            await _convert_to_standard_wav(raw_audio, out_wav)
            raw_audio.unlink(missing_ok=True)
            return "http"
        except Exception:  # noqa: BLE001
            raw_audio.unlink(missing_ok=True)

    await asyncio.to_thread(_write_procedural_bgm_sync, mood, duration_sec, out_wav)
    return "procedural"


async def test_tts_connection(text: str, voice_id: str, settings: dict[str, Any], tmp_out: Path) -> dict[str, Any]:
    try:
        dur, engine = await synthesize_dialogue(text or "안녕하세요. 씨네포지 오디오 테스트입니다.", voice_id, settings, tmp_out)
        tmp_out.unlink(missing_ok=True)
        return {"ok": True, "engine": engine, "duration_sec": dur, "message": f"음성 합성 완료 ({engine}, {dur}초)"}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "engine": "error", "duration_sec": 0.0, "message": f"테스트 실패: {exc}"}
