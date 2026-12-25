"""Async FFmpeg shot rendering, chapter multitrack assembly, subtitle generation, and instant master concat."""

from __future__ import annotations

import asyncio
import os
import re
from pathlib import Path
from typing import Any

from app.config import DEFAULT_AUDIO_CHANNELS, DEFAULT_AUDIO_SAMPLE_RATE, DEFAULT_FPS


async def _run_cmd(cmd: list[str], cwd: Path | None = None) -> tuple[str, str]:
    proc = await asyncio.create_subprocess_exec(
        *cmd,
        cwd=str(cwd) if cwd else None,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    stdout, stderr = await proc.communicate()
    out_s = stdout.decode(errors="ignore")
    err_s = stderr.decode(errors="ignore")
    if proc.returncode != 0:
        raise RuntimeError(f"FFmpeg 실행 실패 ({' '.join(cmd[:6])}...): {err_s[-600:]}")
    return out_s, err_s


async def probe_duration(path: Path) -> float:
    if not path.exists():
        return 0.0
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
        val = float(stdout.decode().strip())
        return round(max(0.0, val), 3)
    except ValueError:
        return 0.0


async def extract_last_frame(video_path: Path, out_png: Path) -> Path:
    out_png.parent.mkdir(parents=True, exist_ok=True)
    tmp = out_png.with_suffix(".tmp.png")
    await _run_cmd(
        [
            "ffmpeg",
            "-y",
            "-sseof",
            "-0.15",
            "-i",
            str(video_path),
            "-frames:v",
            "1",
            "-q:v",
            "2",
            str(tmp),
        ]
    )
    os.replace(tmp, out_png)
    return out_png


def _zoompan_expr(motion: str, n_frames: int) -> tuple[str, str, str]:
    denom = max(1, n_frames)
    if motion == "zoom_out":
        z = f"1.12-0.11*on/{denom}"
        x = "iw/2-(iw/zoom/2)"
        y = "ih/2-(ih/zoom/2)"
    elif motion == "pan_right":
        z = "1.10"
        x = f"(iw-iw/zoom)*on/{denom}"
        y = "ih/2-(ih/zoom/2)"
    elif motion == "pan_left":
        z = "1.10"
        x = f"(iw-iw/zoom)*(1-on/{denom})"
        y = "ih/2-(ih/zoom/2)"
    elif motion == "static":
        z = "1.02"
        x = "iw/2-(iw/zoom/2)"
        y = "ih/2-(ih/zoom/2)"
    else:  # zoom_in
        z = f"1.0+0.12*on/{denom}"
        x = "iw/2-(iw/zoom/2)"
        y = "ih/2-(ih/zoom/2)"
    return z, x, y


async def render_animatic_shot_clip(
    keyframe_png: Path,
    audio_wav: Path | None,
    duration_sec: float,
    camera_motion: str,
    width: int,
    height: int,
    out_mp4: Path,
) -> Path:
    """Render a standardized H.264/AAC clip from a keyframe PNG with smooth Ken Burns camera motion."""
    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    tmp = out_mp4.with_suffix(".tmp.mp4")
    dur = max(2.0, float(duration_sec))
    n_frames = max(DEFAULT_FPS * 2, int(round(dur * DEFAULT_FPS)))
    z_expr, x_expr, y_expr = _zoompan_expr(camera_motion, n_frames)

    up_w = width * 2
    up_h = height * 2
    vf = (
        f"scale={up_w}:{up_h}:force_original_aspect_ratio=increase,"
        f"crop={up_w}:{up_h},"
        f"zoompan=z='{z_expr}':x='{x_expr}':y='{y_expr}':d={n_frames}:s={width}x{height}:fps={DEFAULT_FPS},"
        f"format=yuv420p"
    )

    cmd = ["ffmpeg", "-y", "-loop", "1", "-i", str(keyframe_png)]
    if audio_wav and audio_wav.exists():
        cmd += ["-i", str(audio_wav)]
        af = (
            f"adelay=250|250,apad=whole_dur={dur:.3f},"
            f"atrim=0:{dur:.3f},aformat=sample_rates={DEFAULT_AUDIO_SAMPLE_RATE}:channel_layouts=stereo"
        )
        map_audio = ["-map", "0:v:0", "-map", "1:a:0", "-af", af]
    else:
        cmd += [
            "-f",
            "lavfi",
            "-i",
            f"anullsrc=r={DEFAULT_AUDIO_SAMPLE_RATE}:cl=stereo",
        ]
        map_audio = ["-map", "0:v:0", "-map", "1:a:0"]

    cmd += [
        "-vf",
        vf,
        *map_audio,
        "-t",
        f"{dur:.3f}",
        "-r",
        str(DEFAULT_FPS),
        "-c:v",
        "libx264",
        "-preset",
        "fast",
        "-crf",
        "20",
        "-pix_fmt",
        "yuv420p",
        "-c:a",
        "aac",
        "-b:a",
        "192k",
        "-ar",
        str(DEFAULT_AUDIO_SAMPLE_RATE),
        "-ac",
        str(DEFAULT_AUDIO_CHANNELS),
        "-movflags",
        "+faststart",
        str(tmp),
    ]
    await _run_cmd(cmd)
    os.replace(tmp, out_mp4)
    return out_mp4


async def render_video_shot_clip(
    raw_video_path: Path,
    audio_wav: Path | None,
    duration_sec: float,
    width: int,
    height: int,
    out_mp4: Path,
) -> Path:
    """Normalize an AI-generated raw video clip to CineForge's strict concat-safe MP4 format."""
    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    tmp = out_mp4.with_suffix(".tmp.mp4")
    dur = max(2.0, float(duration_sec))
    vf = (
        f"scale={width}:{height}:force_original_aspect_ratio=increase,"
        f"crop={width}:{height},fps={DEFAULT_FPS},format=yuv420p"
    )
    cmd = ["ffmpeg", "-y", "-stream_loop", "-1", "-i", str(raw_video_path)]
    if audio_wav and audio_wav.exists():
        cmd += ["-i", str(audio_wav)]
        af = (
            f"adelay=200|200,apad=whole_dur={dur:.3f},"
            f"atrim=0:{dur:.3f},aformat=sample_rates={DEFAULT_AUDIO_SAMPLE_RATE}:channel_layouts=stereo"
        )
        map_audio = ["-map", "0:v:0", "-map", "1:a:0", "-af", af]
    else:
        cmd += ["-f", "lavfi", "-i", f"anullsrc=r={DEFAULT_AUDIO_SAMPLE_RATE}:cl=stereo"]
        map_audio = ["-map", "0:v:0", "-map", "1:a:0"]

    cmd += [
        "-vf",
        vf,
        *map_audio,
        "-t",
        f"{dur:.3f}",
        "-r",
        str(DEFAULT_FPS),
        "-c:v",
        "libx264",
        "-preset",
        "fast",
        "-crf",
        "20",
        "-pix_fmt",
        "yuv420p",
        "-c:a",
        "aac",
        "-b:a",
        "192k",
        "-ar",
        str(DEFAULT_AUDIO_SAMPLE_RATE),
        "-ac",
        str(DEFAULT_AUDIO_CHANNELS),
        "-movflags",
        "+faststart",
        str(tmp),
    ]
    await _run_cmd(cmd)
    os.replace(tmp, out_mp4)
    return out_mp4


def _fmt_srt_ts(seconds: float) -> str:
    ms_total = max(0, int(round(seconds * 1000)))
    h = ms_total // 3_600_000
    m = (ms_total % 3_600_000) // 60_000
    s = (ms_total % 60_000) // 1000
    ms = ms_total % 1000
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def _fmt_vtt_ts(seconds: float) -> str:
    return _fmt_srt_ts(seconds).replace(",", ".")


def _write_subtitles(cues: list[tuple[float, float, str]], out_srt: Path, out_vtt: Path) -> None:
    out_srt.parent.mkdir(parents=True, exist_ok=True)
    srt_lines: list[str] = []
    vtt_lines: list[str] = ["WEBVTT", ""]
    for idx, (start, end, text) in enumerate(cues, start=1):
        clean_text = text.strip()
        if not clean_text:
            continue
        srt_lines.append(f"{idx}")
        srt_lines.append(f"{_fmt_srt_ts(start)} --> {_fmt_srt_ts(end)}")
        srt_lines.append(clean_text)
        srt_lines.append("")

        vtt_lines.append(f"{idx}")
        vtt_lines.append(f"{_fmt_vtt_ts(start)} --> {_fmt_vtt_ts(end)}")
        vtt_lines.append(clean_text)
        vtt_lines.append("")

    tmp_srt = out_srt.with_suffix(".tmp.srt")
    tmp_vtt = out_vtt.with_suffix(".tmp.vtt")
    tmp_srt.write_text("\n".join(srt_lines), encoding="utf-8")
    tmp_vtt.write_text("\n".join(vtt_lines), encoding="utf-8")
    os.replace(tmp_srt, out_srt)
    os.replace(tmp_vtt, out_vtt)


def _escape_concat_path(path: Path) -> str:
    return str(path.resolve()).replace("'", "'\\''")


async def assemble_chapter(
    shots_with_paths: list[dict[str, Any]],
    scene_bgm_segments: list[dict[str, Any]],
    burn_subtitles: bool,
    bgm_volume: float,
    out_mp4: Path,
    out_srt: Path,
    out_vtt: Path,
) -> float:
    """Concatenate chapter shots, generate exact SRT/VTT, mix scene BGM tracks, and optionally burn KR subtitles."""
    if not shots_with_paths:
        raise RuntimeError("조립할 샷 클립이 없습니다.")

    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    list_file = out_mp4.with_suffix(".concat.txt")
    raw_concat = out_mp4.with_suffix(".raw_concat.mp4")
    tmp_final = out_mp4.with_suffix(".tmp.mp4")

    list_lines = [f"file '{_escape_concat_path(item['clip_path'])}'" for item in shots_with_paths]
    list_file.write_text("\n".join(list_lines) + "\n", encoding="utf-8")

    # 1. Instant concat of normalized shot clips
    await _run_cmd(
        [
            "ffmpeg",
            "-y",
            "-f",
            "concat",
            "-safe",
            "0",
            "-i",
            str(list_file),
            "-c",
            "copy",
            str(raw_concat),
        ]
    )

    # 2. Compute exact timecodes & subtitles from real probed clip durations
    cues: list[tuple[float, float, str]] = []
    cursor = 0.0
    for item in shots_with_paths:
        dur = await probe_duration(item["clip_path"])
        if dur <= 0.1:
            dur = float(item.get("duration_sec", 5.0))
        dialogue = (item.get("dialogue_text") or "").strip()
        speaker = (item.get("speaker_name") or "").strip()
        if dialogue:
            label = f"{speaker}: {dialogue}" if speaker else dialogue
            cues.append((cursor + 0.2, max(cursor + 0.8, cursor + dur - 0.25), label))
        cursor += dur
    total_dur = round(cursor, 3)
    _write_subtitles(cues, out_srt, out_vtt)

    # 3. Mix scene BGM tracks + optional subtitle burn-in
    valid_bgms = [
        seg for seg in scene_bgm_segments if seg.get("bgm_path") and Path(seg["bgm_path"]).exists()
    ]
    cmd = ["ffmpeg", "-y", "-i", str(raw_concat)]
    for seg in valid_bgms:
        cmd += ["-i", str(seg["bgm_path"])]

    filter_parts: list[str] = []
    vol = max(0.0, min(0.8, float(bgm_volume)))
    if valid_bgms and vol > 0.0:
        mix_inputs = ["[0:a]"]
        for i, seg in enumerate(valid_bgms, start=1):
            start_ms = max(0, int(round(float(seg["start_sec"]) * 1000)))
            seg_dur = max(1.0, float(seg["duration_sec"]))
            fade_out_start = max(0.2, seg_dur - 1.2)
            label = f"[bgm{i}]"
            filter_parts.append(
                f"[{i}:a]atrim=0:{seg_dur:.3f},asetpts=PTS-STARTPTS,"
                f"afade=t=in:st=0:d=1.0,afade=t=out:st={fade_out_start:.3f}:d=1.2,"
                f"volume={vol:.3f},adelay={start_ms}|{start_ms}{label}"
            )
            mix_inputs.append(label)
        n_inputs = len(mix_inputs)
        # normalize=0 keeps full dialogue level while layering quiet BGM underneath; alimiter prevents clipping
        filter_parts.append(
            f"{''.join(mix_inputs)}amix=inputs={n_inputs}:duration=first:dropout_transition=0:normalize=0,"
            f"alimiter=limit=0.95[aout]"
        )
    else:
        filter_parts.append("[0:a]anull[aout]")

    use_burn = burn_subtitles and bool(cues) and out_srt.exists()
    if use_burn:
        # Execute inside out_mp4.parent and pass bare filename to avoid libass colon escaping bugs
        safe_srt_name = out_srt.name.replace("'", "\\'")
        style = (
            "FontName=Noto Sans CJK KR,FontSize=20,PrimaryColour=&H00F2EFE9,"
            "OutlineColour=&HAA090A0D,BorderStyle=1,Outline=2,Shadow=1,MarginV=24"
        )
        filter_parts.append(f"[0:v]subtitles='{safe_srt_name}':force_style='{style}'[vout]")
        v_map = "[vout]"
    else:
        v_map = "0:v:0"

    cmd += [
        "-filter_complex",
        ";".join(filter_parts),
        "-map",
        v_map,
        "-map",
        "[aout]",
        "-c:v",
        "libx264",
        "-preset",
        "fast",
        "-crf",
        "20",
        "-pix_fmt",
        "yuv420p",
        "-r",
        str(DEFAULT_FPS),
        "-c:a",
        "aac",
        "-b:a",
        "192k",
        "-ar",
        str(DEFAULT_AUDIO_SAMPLE_RATE),
        "-ac",
        str(DEFAULT_AUDIO_CHANNELS),
        "-movflags",
        "+faststart",
        str(tmp_final),
    ]

    try:
        await _run_cmd(cmd, cwd=out_mp4.parent)
    finally:
        list_file.unlink(missing_ok=True)
        raw_concat.unlink(missing_ok=True)

    os.replace(tmp_final, out_mp4)
    actual_dur = await probe_duration(out_mp4)
    return actual_dur if actual_dur > 0 else total_dur


def _parse_ts(ts: str) -> float:
    ts = ts.strip().replace(",", ".")
    parts = ts.split(":")
    if len(parts) != 3:
        return 0.0
    h, m, s = int(parts[0]), int(parts[1]), float(parts[2])
    return h * 3600 + m * 60 + s


def _shift_srt_cues(srt_text: str, offset_sec: float) -> list[tuple[float, float, str]]:
    cues: list[tuple[float, float, str]] = []
    blocks = re.split(r"\n\s*\n", srt_text.strip())
    for blk in blocks:
        lines = [ln.rstrip() for ln in blk.splitlines() if ln.strip()]
        if len(lines) < 2:
            continue
        ts_line = lines[1] if "-->" in lines[1] else (lines[0] if "-->" in lines[0] else "")
        if not ts_line:
            continue
        start_s, end_s = ts_line.split("-->")
        text_lines = lines[2:] if "-->" in lines[1] else lines[1:]
        cues.append((_parse_ts(start_s) + offset_sec, _parse_ts(end_s) + offset_sec, "\n".join(text_lines)))
    return cues


async def assemble_master_movie(
    chapter_items: list[dict[str, Any]],
    out_mp4: Path,
    out_srt: Path,
    out_vtt: Path,
) -> float:
    """Zero-reencode instant concat across completed chapter MP4s + merged master SRT/VTT."""
    valid = [c for c in chapter_items if c.get("video_path") and Path(c["video_path"]).exists()]
    if not valid:
        return 0.0

    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    list_file = out_mp4.with_suffix(".master.concat.txt")
    tmp_mp4 = out_mp4.with_suffix(".tmp.mp4")

    list_file.write_text(
        "\n".join(f"file '{_escape_concat_path(Path(c['video_path']))}'" for c in valid) + "\n",
        encoding="utf-8",
    )
    try:
        await _run_cmd(
            [
                "ffmpeg",
                "-y",
                "-f",
                "concat",
                "-safe",
                "0",
                "-i",
                str(list_file),
                "-c",
                "copy",
                "-movflags",
                "+faststart",
                str(tmp_mp4),
            ]
        )
    finally:
        list_file.unlink(missing_ok=True)
    os.replace(tmp_mp4, out_mp4)

    # Merge chapter SRTs with cumulative duration offsets
    merged_cues: list[tuple[float, float, str]] = []
    offset = 0.0
    for c in valid:
        srt_p = Path(c["srt_path"]) if c.get("srt_path") else None
        if srt_p and srt_p.exists():
            merged_cues.extend(_shift_srt_cues(srt_p.read_text(encoding="utf-8"), offset))
        dur = await probe_duration(Path(c["video_path"]))
        offset += dur
    _write_subtitles(merged_cues, out_srt, out_vtt)
    return round(offset, 3)
