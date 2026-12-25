"""Cinematic Pillow storyboard, character sheet, and location concept art generator for simulator mode."""

from __future__ import annotations

import asyncio
import hashlib
import math
import os
import random
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageFilter, ImageFont

from app.config import FONT_SANS_KR, FONT_SERIF_KR, STYLE_PRESETS


def _hex_to_rgb(hex_color: str) -> tuple[int, int, int]:
    h = hex_color.lstrip("#")
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


def _lerp_color(c1: tuple[int, int, int], c2: tuple[int, int, int], t: float) -> tuple[int, int, int]:
    t = max(0.0, min(1.0, t))
    return (
        int(c1[0] + (c2[0] - c1[0]) * t),
        int(c1[1] + (c2[1] - c1[1]) * t),
        int(c1[2] + (c2[2] - c1[2]) * t),
    )


def _load_font(path: str, size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    try:
        return ImageFont.truetype(path, size=size)
    except OSError:
        try:
            return ImageFont.truetype(FONT_SANS_KR, size=size)
        except OSError:
            return ImageFont.load_default()


def _atomic_save_png(img: Image.Image, out_path: Path) -> None:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = out_path.with_suffix(".tmp.png")
    img.convert("RGB").save(str(tmp), format="PNG", optimize=False)
    os.replace(tmp, out_path)


def _draw_vertical_gradient(draw: ImageDraw.ImageDraw, width: int, height: int, top: tuple[int, int, int], bottom: tuple[int, int, int]) -> None:
    for y in range(height):
        t = y / max(1, height - 1)
        color = _lerp_color(top, bottom, t)
        draw.line([(0, y), (width, y)], fill=color)


def _apply_vignette_and_grain(img: Image.Image, rng: random.Random, strength: float = 0.45) -> Image.Image:
    w, h = img.size
    overlay = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    od = ImageDraw.Draw(overlay)
    # Soft radial-style edge darkening via concentric ellipses
    steps = 12
    for i in range(steps):
        frac = i / steps
        alpha = int(125 * strength * (frac**2.1))
        pad_x = int(w * 0.48 * (1.0 - frac))
        pad_y = int(h * 0.48 * (1.0 - frac))
        od.rectangle([0, 0, w, max(0, int(h * 0.09 * frac))], fill=(0, 0, 0, alpha))
        od.rectangle([0, min(h, h - int(h * 0.09 * frac)), w, h], fill=(0, 0, 0, alpha))
        od.rectangle([0, 0, max(0, int(w * 0.06 * frac)), h], fill=(0, 0, 0, alpha))
        od.rectangle([min(w, w - int(w * 0.06 * frac)), 0, w, h], fill=(0, 0, 0, alpha))
        _ = (pad_x, pad_y)
    # Subtle warm/cool atmospheric haze flecks
    dust_count = max(25, (w * h) // 18000)
    for _ in range(dust_count):
        x = rng.randint(0, w - 1)
        y = rng.randint(0, h - 1)
        r = rng.randint(1, 3)
        a = rng.randint(12, 42)
        od.ellipse([x - r, y - r, x + r, y + r], fill=(245, 232, 210, a))
    return Image.alpha_composite(img.convert("RGBA"), overlay).convert("RGB")


def _draw_silhouette_person(
    layer: Image.Image,
    cx: float,
    base_y: float,
    scale: float,
    coat_color: tuple[int, int, int],
    skin_color: tuple[int, int, int],
    rim_color: tuple[int, int, int],
    facing: int = 1,
    seed: int = 0,
) -> None:
    d = ImageDraw.Draw(layer)
    # Soft rim backlight halo behind character
    halo_r = int(85 * scale)
    hx = int(cx + facing * 10 * scale)
    hy = int(base_y - 165 * scale)
    d.ellipse(
        [hx - halo_r, hy - halo_r, hx + halo_r, hy + halo_r],
        fill=(*rim_color, 34),
    )

    # Shoulders & torso coat
    sh_w = 56 * scale
    waist_w = 46 * scale
    head_r = 25 * scale
    neck_y = base_y - 168 * scale
    head_cy = neck_y - head_r * 1.15

    # Coat body polygon
    body_pts = [
        (cx - sh_w, neck_y + 18 * scale),
        (cx - sh_w * 0.65, neck_y),
        (cx + sh_w * 0.65, neck_y),
        (cx + sh_w, neck_y + 18 * scale),
        (cx + waist_w * 1.18, base_y + 30 * scale),
        (cx - waist_w * 1.18, base_y + 30 * scale),
    ]
    d.polygon(body_pts, fill=(*coat_color, 255))

    # Collar / lapel detail
    collar_color = _lerp_color(coat_color, rim_color, 0.28)
    d.polygon(
        [
            (cx - 14 * scale, neck_y + 2 * scale),
            (cx, neck_y + 44 * scale),
            (cx + 14 * scale, neck_y + 2 * scale),
        ],
        fill=(*collar_color, 255),
    )

    # Neck & Head
    d.rectangle(
        [cx - 9 * scale, neck_y - 8 * scale, cx + 9 * scale, neck_y + 8 * scale],
        fill=(*skin_color, 255),
    )
    d.ellipse(
        [cx - head_r * 0.88, head_cy - head_r, cx + head_r * 0.88, head_cy + head_r],
        fill=(*skin_color, 255),
    )
    # Hair silhouette varied by seed
    hair_color = _lerp_color(coat_color, (12, 12, 16), 0.72)
    hair_style = seed % 3
    if hair_style == 0:
        d.chord(
            [cx - head_r * 0.94, head_cy - head_r * 1.08, cx + head_r * 0.94, head_cy + head_r * 0.4],
            start=180,
            end=360,
            fill=(*hair_color, 255),
        )
    elif hair_style == 1:
        d.pieslice(
            [cx - head_r * 0.98, head_cy - head_r * 1.08, cx + head_r * 0.98, head_cy + head_r * 0.85],
            start=165,
            end=375,
            fill=(*hair_color, 255),
        )
        d.rectangle(
            [cx - head_r * 0.96, head_cy, cx - head_r * 0.62, head_cy + head_r * 1.15],
            fill=(*hair_color, 255),
        )
        d.rectangle(
            [cx + head_r * 0.62, head_cy, cx + head_r * 0.96, head_cy + head_r * 1.15],
            fill=(*hair_color, 255),
        )
    else:
        d.chord(
            [cx - head_r * 0.95, head_cy - head_r * 1.12, cx + head_r * 0.95, head_cy + head_r * 0.25],
            start=170,
            end=370,
            fill=(*hair_color, 255),
        )

    # Rim light arc along face/shoulder facing key light
    rim_side = 1 if facing >= 0 else -1
    d.arc(
        [cx - head_r * 0.92, head_cy - head_r, cx + head_r * 0.92, head_cy + head_r],
        start=-50 if rim_side > 0 else 130,
        end=55 if rim_side > 0 else 235,
        fill=(*rim_color, 210),
        width=max(2, int(2.6 * scale)),
    )


def _character_palette(char_seed: int, style_palette: dict[str, str]) -> tuple[tuple[int, int, int], tuple[int, int, int], tuple[int, int, int]]:
    wardrobes = [
        (36, 44, 58),
        (68, 42, 38),
        (34, 54, 52),
        (58, 52, 42),
        (44, 38, 52),
    ]
    skins = [
        (218, 184, 158),
        (206, 172, 146),
        (226, 196, 172),
        (196, 160, 134),
    ]
    coat = wardrobes[char_seed % len(wardrobes)]
    skin = skins[(char_seed // 2) % len(skins)]
    rim = _hex_to_rgb(style_palette["accent"])
    return coat, skin, rim


def _draw_environment(
    img: Image.Image,
    style_palette: dict[str, str],
    time_of_day: str,
    seed: int,
    mood: str,
) -> None:
    w, h = img.size
    rng = random.Random(seed)
    base_top = _hex_to_rgb(style_palette["sky_top"])
    base_bot = _hex_to_rgb(style_palette["sky_bottom"])
    accent = _hex_to_rgb(style_palette["accent"])
    shadow = _hex_to_rgb(style_palette["shadow"])
    highlight = _hex_to_rgb(style_palette["highlight"])
    fog = _hex_to_rgb(style_palette["fog"])

    if time_of_day in ("day", "morning"):
        base_top = _lerp_color(base_top, (110, 148, 188), 0.55)
        base_bot = _lerp_color(base_bot, (226, 200, 170), 0.5)
    elif time_of_day in ("sunset", "dusk"):
        base_top = _lerp_color(base_top, (48, 46, 82), 0.4)
        base_bot = _lerp_color(base_bot, (214, 118, 72), 0.6)
    elif time_of_day == "dawn":
        base_top = _lerp_color(base_top, (28, 48, 76), 0.4)
        base_bot = _lerp_color(base_bot, (186, 138, 122), 0.45)

    draw = ImageDraw.Draw(img)
    _draw_vertical_gradient(draw, w, h, base_top, base_bot)

    # Distant sun / moon / volumetric light source
    glow_layer = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    gd = ImageDraw.Draw(glow_layer)
    lx = int(w * rng.uniform(0.22, 0.78))
    ly = int(h * rng.uniform(0.22, 0.48))
    max_r = int(min(w, h) * 0.58)
    for i in range(10, 0, -1):
        r = int(max_r * (i / 10))
        a = int(16 + (10 - i) * 7)
        c = highlight if time_of_day != "night" else accent
        gd.ellipse([lx - r, ly - r, lx + r, ly + r], fill=(*c, a))
    # Subtle slanted light shafts
    for _ in range(3):
        bx = lx + rng.randint(-120, 120)
        bw = rng.randint(40, 110)
        gd.polygon(
            [(bx, 0), (bx + bw, 0), (bx + bw + 190, h), (bx + 100, h)],
            fill=(*highlight, 14),
        )
    img.paste(Image.alpha_composite(img.convert("RGBA"), glow_layer).convert("RGB"))

    # Layered architecture / horizon silhouettes for cinematic depth
    horizon_y = int(h * rng.uniform(0.54, 0.68))
    d = ImageDraw.Draw(img)
    layers = [
        (0.32, fog, 12),
        (0.62, _lerp_color(fog, shadow, 0.55), 9),
        (0.92, shadow, 6),
    ]
    for depth_idx, (height_factor, color, count) in enumerate(layers):
        x = -20
        while x < w + 40:
            bw = rng.randint(int(w * 0.05), int(w * 0.14))
            bh = int(rng.uniform(0.08, 0.36) * h * height_factor)
            top_y = horizon_y - bh + depth_idx * int(h * 0.03)
            d.rectangle([x, top_y, x + bw, h], fill=color)
            # Distant lit windows / neon accents
            if depth_idx >= 1:
                win_rows = rng.randint(2, 6)
                win_cols = max(1, bw // 22)
                for wy in range(win_rows):
                    for wx in range(win_cols):
                        if rng.random() < 0.34:
                            px = x + 8 + wx * 18
                            py = top_y + 12 + wy * 22
                            if py < horizon_y - 6:
                                wc = accent if rng.random() < 0.68 else highlight
                                d.rectangle([px, py, px + 7, py + 10], fill=wc)
            x += bw + rng.randint(4, 24)

    # Ground plane with wet reflections
    d.rectangle([0, horizon_y, w, h], fill=_lerp_color(shadow, base_bot, 0.16))
    for _ in range(18):
        rx = rng.randint(0, w - 1)
        ry = rng.randint(horizon_y + 6, h - 10)
        rw = rng.randint(24, 150)
        rc = _lerp_color(accent if rng.random() < 0.6 else highlight, shadow, 0.52)
        d.line([(rx, ry), (rx + rw, ry)], fill=rc, width=rng.randint(1, 3))

    # Rain streaks for noir / moody scenes
    if mood in ("noir", "thriller", "tense") or "rain" in mood:
        rain_layer = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        rd = ImageDraw.Draw(rain_layer)
        for _ in range(110):
            rx = rng.randint(0, w)
            ry = rng.randint(0, h)
            length = rng.randint(18, 48)
            rd.line([(rx, ry), (rx - 6, ry + length)], fill=(210, 224, 240, 48), width=1)
        img.paste(Image.alpha_composite(img.convert("RGBA"), rain_layer).convert("RGB"))


def _render_character_sheet_sync(character: dict[str, Any], style_preset: str, out_path: Path) -> None:
    style = STYLE_PRESETS.get(style_preset, STYLE_PRESETS["cinematic_live"])
    pal = style["palette"]
    seed = int(character.get("seed", 42))
    rng = random.Random(seed)
    w, h = 1024, 576
    img = Image.new("RGB", (w, h), _hex_to_rgb("#13151a"))
    d = ImageDraw.Draw(img)
    _draw_vertical_gradient(d, w, h, _hex_to_rgb("#191c24"), _hex_to_rgb("#0d0f13"))

    # Studio subtle backdrop columns for 3-view character sheet
    coat, skin, rim = _character_palette(seed, pal)
    views = [
        ("정면 (FRONT)", w * 0.22, 0.92, 1),
        ("3/4 측면 (PROFILE)", w * 0.50, 1.02, 1),
        ("클로즈업 (PORTRAIT)", w * 0.78, 1.48, -1),
    ]
    char_layer = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    label_font = _load_font(FONT_SANS_KR, 15)
    title_font = _load_font(FONT_SERIF_KR, 34)
    meta_font = _load_font(FONT_SANS_KR, 17)

    for idx, (label, cx, sc, facing) in enumerate(views):
        x0 = int(w * (0.06 + idx * 0.30))
        x1 = x0 + int(w * 0.27)
        d.rounded_rectangle([x0, 92, x1, 472], radius=10, fill=_hex_to_rgb("#181b22"), outline=_hex_to_rgb("#2a2f3a"), width=1)
        panel_layer = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        _draw_silhouette_person(panel_layer, cx, 442 if idx < 2 else 555, sc, coat, skin, rim, facing=facing, seed=seed)
        # Clip silhouette inside panel box
        mask = Image.new("L", (w, h), 0)
        ImageDraw.Draw(mask).rounded_rectangle([x0 + 1, 93, x1 - 1, 471], radius=9, fill=255)
        char_layer.paste(panel_layer, (0, 0), mask)
        d.text((x0 + 14, 106), label, font=label_font, fill=(195, 198, 206))

    img = Image.alpha_composite(img.convert("RGBA"), char_layer).convert("RGB")
    d = ImageDraw.Draw(img)

    # Header & Metadata
    name = character.get("name", "인물")
    role = character.get("role", "")
    d.text((48, 28), f"{name}", font=title_font, fill=(242, 238, 229))
    d.text((48 + min(260, len(name) * 34 + 24), 43), f"|  {role}  ·  CHARACTER REFERENCE SHEET", font=meta_font, fill=_hex_to_rgb(pal["accent"]))

    # Color swatches
    swatches = [coat, skin, rim, _hex_to_rgb(pal["fog"])]
    for i, sc in enumerate(swatches):
        sx = 48 + i * 44
        d.rounded_rectangle([sx, 502, sx + 32, 530], radius=5, fill=sc, outline=(220, 220, 220), width=1)

    dna = (character.get("visual_dna_en") or "")[:95]
    d.text((246, 506), f"Seed {seed}  ·  {dna}", font=label_font, fill=(164, 168, 178))
    img = _apply_vignette_and_grain(img, rng, strength=0.25)
    _atomic_save_png(img, out_path)


def _render_location_sheet_sync(location: dict[str, Any], style_preset: str, out_path: Path) -> None:
    style = STYLE_PRESETS.get(style_preset, STYLE_PRESETS["cinematic_live"])
    pal = style["palette"]
    seed = int(location.get("seed", 101))
    rng = random.Random(seed)
    w, h = 1280, 720
    img = Image.new("RGB", (w, h))
    _draw_environment(img, pal, time_of_day="night" if style_preset == "korean_noir" else "dusk", seed=seed, mood=style_preset)
    img = _apply_vignette_and_grain(img, rng, strength=0.45)

    overlay = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    od = ImageDraw.Draw(overlay)
    # Subtle lower gradient scrim for readable title badge
    od.rectangle([0, h - 120, w, h], fill=(8, 9, 12, 160))
    title_font = _load_font(FONT_SERIF_KR, 36)
    sub_font = _load_font(FONT_SANS_KR, 18)
    od.text((48, h - 98), location.get("name", "로케이션"), font=title_font, fill=(242, 238, 229, 245))
    od.text((48, h - 46), f"LOCATION PLATE  ·  {style['label']}  ·  Seed {seed}", font=sub_font, fill=(*_hex_to_rgb(pal["accent"]), 230))
    img = Image.alpha_composite(img.convert("RGBA"), overlay).convert("RGB")
    _atomic_save_png(img, out_path)


def _render_shot_keyframe_sync(
    shot: dict[str, Any],
    scene: dict[str, Any],
    characters: list[dict[str, Any]],
    location: dict[str, Any] | None,
    style_preset: str,
    width: int,
    height: int,
    out_path: Path,
) -> None:
    style = STYLE_PRESETS.get(style_preset, STYLE_PRESETS["cinematic_live"])
    pal = style["palette"]
    loc_seed = int((location or {}).get("seed", 101))
    shot_seed = int(shot.get("seed", 1))
    env_hash = int(hashlib.md5(f"{loc_seed}:{scene.get('time_of_day','night')}:{shot_seed}".encode()).hexdigest()[:8], 16)
    rng = random.Random(env_hash)

    img = Image.new("RGB", (width, height))
    _draw_environment(
        img,
        pal,
        time_of_day=scene.get("time_of_day", "night"),
        seed=loc_seed + (shot.get("idx", 0) * 13),
        mood=scene.get("mood", "noir"),
    )

    # Slight soft background blur for close-up / medium shots (shallow depth of field)
    shot_type = (shot.get("shot_type") or "medium").lower()
    if "close" in shot_type:
        img = img.filter(ImageFilter.GaussianBlur(radius=3.8))
    elif "medium" in shot_type or "over" in shot_type:
        img = img.filter(ImageFilter.GaussianBlur(radius=1.5))

    # Composite consistent character figures
    char_layer = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    scale_base = min(width, height) / 720.0
    if characters:
        shown = characters[:3]
        n = len(shown)
        for i, ch in enumerate(shown):
            c_seed = int(ch.get("seed", 42))
            coat, skin, rim = _character_palette(c_seed, pal)
            if "close" in shot_type:
                cx = width * 0.5 + (i - (n - 1) / 2.0) * width * 0.34
                base_y = height * 1.18
                sc = scale_base * 2.55
            elif "wide" in shot_type or "establish" in shot_type:
                cx = width * 0.5 + (i - (n - 1) / 2.0) * width * 0.16
                base_y = height * 0.88
                sc = scale_base * 0.92
            else:
                cx = width * 0.5 + (i - (n - 1) / 2.0) * width * 0.25
                base_y = height * 1.04
                sc = scale_base * 1.62
            facing = 1 if i % 2 == 0 else -1
            _draw_silhouette_person(char_layer, cx, base_y, sc, coat, skin, rim, facing=facing, seed=c_seed)

    img = Image.alpha_composite(img.convert("RGBA"), char_layer).convert("RGB")
    img = _apply_vignette_and_grain(img, rng, strength=0.45)

    # Unobtrusive corner film slate badge (keeps image clean & readable)
    overlay = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    od = ImageDraw.Draw(overlay)
    badge_font = _load_font(FONT_SANS_KR, max(13, int(15 * scale_base)))
    sub_font = _load_font(FONT_SANS_KR, max(11, int(12 * scale_base)))

    g_idx = int(shot.get("global_idx", 1))
    s_idx = int(scene.get("idx", 1))
    sh_idx = int(shot.get("idx", 1))
    cam = (shot.get("camera_motion") or "zoom_in").upper()
    slate_text = f"S{s_idx:02d}-SH{sh_idx:02d}  ·  {shot_type.upper()}  ·  {cam}"
    od.rounded_rectangle([18, 16, 18 + max(230, len(slate_text) * 9), 46], radius=6, fill=(10, 11, 14, 155))
    od.text((30, 22), slate_text, font=badge_font, fill=(238, 232, 220, 230))

    # Subtle bottom-right scene location tag
    loc_name = (location or {}).get("name", "")
    if loc_name:
        tag = f"#{g_idx:03d}  {loc_name}"
        tw = max(120, len(tag) * 14)
        od.rounded_rectangle([width - tw - 24, 16, width - 18, 46], radius=6, fill=(10, 11, 14, 140))
        od.text((width - tw - 12, 23), tag, font=sub_font, fill=(*_hex_to_rgb(pal["accent"]), 230))

    img = Image.alpha_composite(img.convert("RGBA"), overlay).convert("RGB")
    _atomic_save_png(img, out_path)


async def render_character_sheet(character: dict[str, Any], style_preset: str, out_path: Path) -> None:
    await asyncio.to_thread(_render_character_sheet_sync, character, style_preset, out_path)


async def render_location_sheet(location: dict[str, Any], style_preset: str, out_path: Path) -> None:
    await asyncio.to_thread(_render_location_sheet_sync, location, style_preset, out_path)


async def render_shot_keyframe(
    shot: dict[str, Any],
    scene: dict[str, Any],
    characters: list[dict[str, Any]],
    location: dict[str, Any] | None,
    style_preset: str,
    width: int,
    height: int,
    out_path: Path,
) -> None:
    await asyncio.to_thread(
        _render_shot_keyframe_sync,
        shot,
        scene,
        characters,
        location,
        style_preset,
        width,
        height,
        out_path,
    )
