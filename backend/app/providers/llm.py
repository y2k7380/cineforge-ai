"""LLM provider supporting OpenAI-compatible endpoints (Ollama/vLLM/Cloud) and built-in Korean simulator."""

from __future__ import annotations

import json
import re
from typing import Any

import httpx

from app.config import KOREAN_VOICES, LENGTH_PRESETS, STYLE_PRESETS


def _strip_json_fences(raw: str) -> str:
    text = raw.strip()
    m = re.search(r"```(?:json)?\s*([\s\S]*?)```", text, re.IGNORECASE)
    if m:
        return m.group(1).strip()
    start = text.find("{")
    end = text.rfind("}")
    if start != -1 and end != -1 and end > start:
        return text[start : end + 1]
    return text


async def _openai_chat_json(
    settings: dict[str, Any],
    system_prompt: str,
    user_prompt: str,
    retries: int = 3,
) -> dict[str, Any]:
    llm_cfg = settings.get("llm", {})
    base_url = (llm_cfg.get("base_url") or "http://localhost:11434/v1").rstrip("/")
    api_key = llm_cfg.get("api_key") or "ollama"
    model = llm_cfg.get("model") or "qwen2.5:14b"
    temperature = float(llm_cfg.get("temperature", 0.7))

    headers = {"Content-Type": "application/json"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"

    payload = {
        "model": model,
        "temperature": temperature,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
    }

    last_err: Exception | None = None
    async with httpx.AsyncClient(timeout=120.0) as client:
        for attempt in range(retries):
            try:
                resp = await client.post(f"{base_url}/chat/completions", headers=headers, json=payload)
                resp.raise_for_status()
                data = resp.json()
                content = data["choices"][0]["message"]["content"]
                return json.loads(_strip_json_fences(content))
            except Exception as exc:  # noqa: BLE001
                last_err = exc
                if attempt + 1 < retries:
                    payload["messages"].append(
                        {"role": "user", "content": "이전 응답이 올바른 JSON이 아니었습니다. 오직 유효한 JSON 객체만 반환하세요."}
                    )
    raise RuntimeError(f"LLM JSON 생성 실패: {last_err}")


def _extract_theme_keywords(input_text: str) -> dict[str, Any]:
    text = input_text.strip()
    first_line = text.splitlines()[0].strip() if text.splitlines() else "이름 없는 기억"
    title = re.sub(r"^[\[#\-*\s]+", "", first_line)[:28].strip() or "이름 없는 밤"

    is_scifi = any(k in text for k in ("화성", "우주", "미래", "기지", "AI", "로봇", "2089", "209", "사이버", "통신", "행성"))
    is_rural = any(k in text for k in ("기차역", "시골", "여름", "바다", "시간", "할머니", "학교", "편지", "추억"))
    is_noir = any(k in text for k in ("빗", "비", "서울", "전당포", "기억", "형사", "밤", "살인", "비밀", "누아르", "골목"))

    if is_scifi:
        genre = "scifi"
        characters = [
            {
                "name": "한도윤",
                "role": "화성 기지 통신관",
                "bio_ko": "고립된 기지의 마지막 신호를 지키며 지구로의 귀환 가능성을 포기하지 않는 엔지니어.",
                "visual_dna_en": "35yo Korean male engineer, worn dark slate spacesuit jacket with amber patch, calm tired eyes, short black hair",
                "voice_id": KOREAN_VOICES[0]["id"],
            },
            {
                "name": "서지안",
                "role": "생명유지 AI 연구원",
                "bio_ko": "산소 고갈 시점과 미지의 신호가 연결되어 있음을 가장 먼저 알아챈 분석가.",
                "visual_dna_en": "32yo Korean female scientist, minimalist charcoal turtleneck, silver visor earpiece, bob haircut, sharp determined expression",
                "voice_id": KOREAN_VOICES[1]["id"],
            },
            {
                "name": "박건우",
                "role": "기지 사령관",
                "bio_ko": "모든 대원의 생존을 위해 냉정한 결단을 내려야 하는 노련한 지휘관.",
                "visual_dna_en": "50yo Korean male commander, heavy olive tactical coat, graying temples, deep furrow on brow",
                "voice_id": KOREAN_VOICES[2]["id"],
            },
        ]
        locations = [
            {
                "name": "붉은 평원 통신 돔",
                "description_ko": "거대한 안테나가 붉은 먼지 폭풍 속에 서 있는 화성 외곽 관측 기지.",
                "visual_dna_en": "brutalist Martian communication dome, swirling dust storm, glowing amber beacon lights, teal interior glass",
                "time_of_day": "dusk",
                "mood": "scifi",
            },
            {
                "name": "중앙 관제 브리지",
                "description_ko": "오래된 CRT 파형과 홀로그램 궤도 지도가 교차하는 어두운 지휘실.",
                "visual_dna_en": "dimly lit spacecraft control room, curved telemetry consoles, cyan radar reflections, floating dust motes",
                "time_of_day": "night",
                "mood": "tense",
            },
            {
                "name": "에어록 복도",
                "description_ko": "비상등이 깜박이며 긴장감을 고조시키는 금속 격벽 통로.",
                "visual_dna_en": "narrow pressurized metallic corridor, flickering warm warning lights, volumetric mist near steel hatch",
                "time_of_day": "night",
                "mood": "thriller",
            },
        ]
    elif is_rural:
        genre = "drama"
        characters = [
            {
                "name": "이여름",
                "role": "사진작가 지망생",
                "bio_ko": "오래된 필름 카메라를 들고 10년 만에 고향 간이역을 다시 찾은 주인공.",
                "visual_dna_en": "24yo Korean woman, cream linen shirt over olive cardigan, vintage film camera strap, warm gentle gaze",
                "voice_id": KOREAN_VOICES[5]["id"],
            },
            {
                "name": "김민재",
                "role": "역무원 보조",
                "bio_ko": "폐역 직전의 기차역 시계를 매일 수동으로 감아두며 비밀을 간직한 청년.",
                "visual_dna_en": "26yo Korean man, neat navy vest over rolled white shirt sleeves, soft smile, nostalgic eyes",
                "voice_id": KOREAN_VOICES[4]["id"],
            },
            {
                "name": "최정숙",
                "role": "역전 매점 주인",
                "bio_ko": "멈춰버린 열차의 시간을 누구보다 잘 기억하는 마을의 어른.",
                "visual_dna_en": "65yo Korean grandmother, soft wool shawl, silver hair tied neatly, warm wrinkled smile",
                "voice_id": KOREAN_VOICES[6]["id"],
            },
        ]
        locations = [
            {
                "name": "멈춘 간이역 승강장",
                "description_ko": "노을빛이 길게 내려앉은 낡은 목조 지붕과 녹슨 철로.",
                "visual_dna_en": "nostalgic rural Korean train station platform, golden hour sunlight, wild grass along tracks, wooden shelter",
                "time_of_day": "sunset",
                "mood": "hopeful",
            },
            {
                "name": "대합실 괘종시계 앞",
                "description_ko": "먼지가 빛나는 오후, 3시 17분에 멈춘 낡은 시계와 나무 벤치.",
                "visual_dna_en": "sun-drenched vintage waiting room, antique wooden clock, long afternoon shadows, dust rays",
                "time_of_day": "day",
                "mood": "warm",
            },
            {
                "name": "바다가 보이는 철길 건널목",
                "description_ko": "여름 바람과 매미 소리가 가득한 언덕 아래 해안선 풍경.",
                "visual_dna_en": "coastal railway crossing overlooking calm sea at twilight, glowing crossing lamp, drifting clouds",
                "time_of_day": "dawn",
                "mood": "hopeful",
            },
        ]
    else:
        genre = "noir" if is_noir else "drama"
        characters = [
            {
                "name": "강태수",
                "role": "전당포 주인",
                "bio_ko": "타인의 잊고 싶은 기억을 담보로 받는 고독한 전당포 운영자.",
                "visual_dna_en": "38yo Korean male, dark charcoal wool trench coat, wet hair, sharp jawline, weary eyes, amber rim light",
                "voice_id": KOREAN_VOICES[0]["id"],
            },
            {
                "name": "윤서연",
                "role": "실종자를 찾는 의뢰인",
                "bio_ko": "자신이 지워버린 하룻밤의 기억을 되찾기 위해 비 오는 밤 문을 두드린 인물.",
                "visual_dna_en": "29yo Korean female, beige raincoat with damp collar, expressive dark eyes, subtle silver earring",
                "voice_id": KOREAN_VOICES[1]["id"],
            },
            {
                "name": "조현우",
                "role": "강력계 형사",
                "bio_ko": "기억 거래의 흔적을 쫓으며 태수의 과거를 파헤치는 집요한 추적자.",
                "visual_dna_en": "46yo Korean male detective, worn leather jacket, stubble, intense gaze, rain droplets on shoulders",
                "voice_id": KOREAN_VOICES[3]["id"],
            },
        ]
        locations = [
            {
                "name": "을지로 뒷골목 전당포",
                "description_ko": "젖은 간판 불빛이 흘러내리는 낡은 벽돌 건물 지하의 기억 전당포.",
                "visual_dna_en": "rain-soaked Seoul alley, vintage neon pawnshop sign, warm tungsten interior leaking onto wet cobblestones",
                "time_of_day": "night",
                "mood": "noir",
            },
            {
                "name": "유리 보관실",
                "description_ko": "수백 개의 투명 유리병 속에 빛나는 기억의 테이프가 정렬된 서늘한 공간.",
                "visual_dna_en": "moody archive vault lined with glass jars glowing faintly amber, deep shadows, cinematic depth",
                "time_of_day": "night",
                "mood": "thriller",
            },
            {
                "name": "새벽의 한강 다리",
                "description_ko": "안개가 낮게 깔리고 도시의 첫빛이 번지는 고요한 강변 도로.",
                "visual_dna_en": "misty Seoul river bridge at dawn, pale blue horizon mixed with dying orange streetlights, solitary asphalt road",
                "time_of_day": "dawn",
                "mood": "hopeful",
            },
        ]

    # Try harvesting user's own sentences for dialogue weaving
    sentences = [
        s.strip()
        for s in re.split(r"[.!?\n]+", text)
        if len(s.strip()) >= 6 and s.strip() != first_line
    ]
    return {
        "title": title,
        "logline": text[:160].replace("\n", " "),
        "genre": genre,
        "characters": characters,
        "locations": locations,
        "user_sentences": sentences,
    }


async def generate_master_bible(
    input_mode: str,
    input_text: str,
    length_preset: str,
    style_preset: str,
    settings: dict[str, Any],
    title_hint: str | None = None,
) -> dict[str, Any]:
    preset = LENGTH_PRESETS.get(length_preset) or LENGTH_PRESETS["trailer_1m"]
    style = STYLE_PRESETS.get(style_preset) or STYLE_PRESETS["cinematic_live"]
    ch_count = int(preset["chapters"])

    use_live_llm = settings.get("execution_mode") == "live_gpu" or settings.get("llm", {}).get("mode") == "openai_compat"
    if use_live_llm and settings.get("llm", {}).get("mode") == "openai_compat":
        sys_prompt = (
            "당신은 한국어 장편영화 수석 각본가이자 프로듀서입니다. "
            "반드시 아래 JSON 스키마만 출력하세요(마크다운 설명 금지). "
            "대사·설명·제목은 자연스러운 한국어로 작성하고, visual_dna_en은 Flux/Wan용 정교한 영문 프롬프트로 작성하세요."
        )
        user_prompt = (
            f"입력 방식: {input_mode}\n"
            f"원문:\n{input_text}\n\n"
            f"화풍: {style['label']} ({style['prompt_suffix_en']})\n"
            f"목표 챕터 수: {ch_count}개\n"
            f"제목 힌트: {title_hint or '자동 생성'}\n\n"
            "다음 JSON 구조로 출력:\n"
            "{\n"
            '  "title": "영화 제목",\n'
            '  "logline": "한 줄 로그라인",\n'
            '  "characters": [{"name":"", "role":"", "bio_ko":"", "visual_dna_en":"", "voice_index": 0}],\n'
            '  "locations": [{"name":"", "description_ko":"", "visual_dna_en":"", "time_of_day":"night|day|sunset|dawn|dusk", "mood":"noir|tense|thriller|hopeful|warm|scifi"}],\n'
            '  "chapters": [{"idx": 1, "title":"", "summary_ko":""}]\n'
            "}"
        )
        data = await _openai_chat_json(settings, sys_prompt, user_prompt)
        chars = data.get("characters") or []
        for i, c in enumerate(chars):
            v_idx = int(c.get("voice_index", i)) % len(KOREAN_VOICES)
            c["voice_id"] = KOREAN_VOICES[v_idx]["id"]
        data["characters"] = chars[:5]
        data["locations"] = (data.get("locations") or [])[:5]
        data["chapters"] = (data.get("chapters") or [])[:ch_count]
        while len(data["chapters"]) < ch_count:
            next_i = len(data["chapters"]) + 1
            data["chapters"].append(
                {
                    "idx": next_i,
                    "title": f"제 {next_i}장: 전개와 균열",
                    "summary_ko": f"{data.get('title', '이야기')}의 {next_i}번째 챕터 전개.",
                }
            )
        return data

    # Built-in Simulator LLM (zero external dependency, reflects user's Korean input)
    parsed = _extract_theme_keywords(input_text)
    arc_titles = [
        "첫 균열과 부름",
        "그림자의 증언",
        "되돌릴 수 없는 문",
        "감춰진 기록",
        "엇갈린 신뢰",
        "폭풍의 한가운데",
        "잃어버린 시간의 흔적",
        "진실의 대가",
        "마지막 교신",
        "붕괴 직전의 선택",
        "새벽의 귀환",
        "남겨진 여운",
    ]
    chapters = []
    for i in range(ch_count):
        chapters.append(
            {
                "idx": i + 1,
                "title": f"제 {i + 1}장 · {arc_titles[i % len(arc_titles)]}",
                "summary_ko": (
                    f"{parsed['title']}의 {i + 1}번째 장. "
                    f"'{parsed['logline'][:60]}'에서 시작된 사건이 새로운 국면으로 진입한다."
                ),
            }
        )

    return {
        "title": (title_hint or parsed["title"]).strip(),
        "logline": parsed["logline"],
        "characters": parsed["characters"],
        "locations": parsed["locations"],
        "chapters": chapters,
        "_user_sentences": parsed["user_sentences"],
    }


async def generate_chapter_breakdown(
    bible: dict[str, Any],
    chapter_outline: dict[str, Any],
    prev_chapter_summary: str,
    scenes_per_chapter: int,
    shots_per_scene: int,
    style_preset: str,
    settings: dict[str, Any],
) -> dict[str, Any]:
    style = STYLE_PRESETS.get(style_preset) or STYLE_PRESETS["cinematic_live"]
    chars = bible.get("characters", [])
    locs = bible.get("locations", [])

    if settings.get("llm", {}).get("mode") == "openai_compat":
        sys_prompt = (
            "당신은 영화 감독 겸 촬영감독(DP)입니다. "
            "장편영화의 한 챕터를 씬과 샷으로 분해해 오직 유효한 JSON으로 반환하세요. "
            "dialogue_text는 자연스러운 한국어 대사, prompt_en은 영문 시네마 프롬프트로 작성하세요."
        )
        char_list = ", ".join(f"{c['name']}({c['role']})" for c in chars)
        loc_list = ", ".join(l["name"] for l in locs)
        user_prompt = (
            f"영화: {bible.get('title')} / 로그라인: {bible.get('logline')}\n"
            f"이전 챕터 요약: {prev_chapter_summary or '오프닝 챕터'}\n"
            f"현재 챕터: 제 {chapter_outline['idx']}장 - {chapter_outline['title']} ({chapter_outline['summary_ko']})\n"
            f"등장인물: {char_list}\n"
            f"장소: {loc_list}\n"
            f"화풍: {style['prompt_suffix_en']}\n"
            f"요청: 정확히 {scenes_per_chapter}개의 씬, 각 씬당 {shots_per_scene}개의 샷을 생성하세요.\n"
            "JSON 구조:\n"
            "{\n"
            '  "scenes": [{\n'
            '    "idx": 1, "title": "", "location_name": "", "time_of_day": "night", "mood": "noir", "bgm_prompt_en": "",\n'
            '    "shots": [{\n'
            '      "idx": 1, "shot_type": "wide|medium|close_up|over_shoulder",\n'
            '      "camera_motion": "zoom_in|zoom_out|pan_left|pan_right|static",\n'
            '      "prompt_ko": "", "prompt_en": "",\n'
            '      "character_names": [], "speaker_name": "", "dialogue_text": "",\n'
            '      "duration_sec": 5.5, "chain_from_prev_frame": false\n'
            "    }]\n"
            "  }]\n"
            "}"
        )
        return await _openai_chat_json(settings, sys_prompt, user_prompt)

    # Simulator Breakdown: deterministic, atmospheric Korean script tied to bible & user text
    ch_idx = int(chapter_outline["idx"])
    user_sents: list[str] = bible.get("_user_sentences") or []
    c0 = chars[0]["name"] if len(chars) > 0 else "주인공"
    c1 = chars[1]["name"] if len(chars) > 1 else c0
    c2 = chars[2]["name"] if len(chars) > 2 else c0

    dialogue_bank = [
        (c0, "기억이라는 건, 끝까지 지우려 할수록 더 또렷하게 되돌아오더군."),
        (c1, "어젯밤 여기서 멈췄던 시계… 분명 나 혼자만의 착각이 아니었어요."),
        (c0, "우리가 지금 듣고 있는 이 신호가 마지막 단서일지 모릅니다."),
        (c2, "시간이 많지 않아. 진실을 열면 예전으로는 절대 돌아갈 수 없다."),
        (c1, "그래도 확인해야 해요. 남겨진 사람을 그대로 둘 순 없잖아요."),
        (c0, "잠깐, 저 너머 불빛을 봐. 누군가 이미 여기 다녀갔어."),
        (c2, "모든 기록은 거짓말을 하지 않아. 다만 우리가 읽기 싫어했을 뿐이지."),
        (c1, "이 문 너머에 답이 있다면, 이제는 피하지 않겠습니다."),
    ]
    shot_templates = [
        ("wide", "pan_right", "공간의 공기와 빛을 담아내는 와이드 설정 샷"),
        ("medium", "zoom_in", "두 인물의 미묘한 거리감을 포착하는 미디엄 샷"),
        ("close_up", "zoom_in", "결심이 스치는 눈빛을 가까이 잡은 클로즈업"),
        ("over_shoulder", "static", "대화 상대의 어깨 너머로 긴장을 압축하는 샷"),
        ("medium", "pan_left", "움직임을 따라 천천히 이동하는 트래킹 미디엄 샷"),
        ("wide", "zoom_out", "여운을 남기며 멀어지는 엔딩 와이드 샷"),
    ]

    scenes = []
    sent_cursor = (ch_idx - 1) * scenes_per_chapter * shots_per_scene
    for s_i in range(scenes_per_chapter):
        loc = locs[(ch_idx - 1 + s_i) % max(1, len(locs))] if locs else {
            "name": "도심의 골목",
            "visual_dna_en": "moody urban alley at night",
            "time_of_day": "night",
            "mood": "noir",
        }
        mood = loc.get("mood", "noir")
        bgm_map = {
            "noir": "minimalist dark cello drone, distant rain ambience, slow minor 7th piano motif, cinema underscore",
            "tense": "deep pulsing analog bass, suspended strings tension, atmospheric suspense score",
            "thriller": "subtle ticking percussion, low brass swell, dark cinematic thriller soundtrack",
            "scifi": "expansive ethereal synth pad, distant sonar pulse, melancholic hard sci-fi film score",
            "hopeful": "warm felt piano chords, soft chamber strings swelling, emotional movie ending theme",
            "warm": "gentle acoustic guitar harmonics, soft nostalgic Rhodes pad, summer cinema soundtrack",
        }
        scene_shots = []
        for sh_i in range(shots_per_scene):
            st_type, cam_motion, desc_ko = shot_templates[(s_i + sh_i) % len(shot_templates)]
            if user_sents and sent_cursor < len(user_sents):
                speaker_name = [c0, c1, c2][sent_cursor % 3]
                dialogue_text = user_sents[sent_cursor][:80]
            else:
                speaker_name, dialogue_text = dialogue_bank[(sent_cursor + sh_i) % len(dialogue_bank)]
            sent_cursor += 1

            cast_names = [speaker_name]
            if st_type in ("medium", "over_shoulder") and c1 != speaker_name:
                cast_names.append(c1)

            cast_dna = "; ".join(c["visual_dna_en"] for c in chars if c["name"] in cast_names)
            prompt_ko = f"[{loc['name']}] {desc_ko}. {speaker_name}의 감정선이 드러나는 장면 ({bible.get('title', '')})."
            prompt_en = (
                f"{st_type.replace('_', ' ')} shot, {loc['visual_dna_en']}, {cast_dna}, "
                f"time of day: {loc.get('time_of_day', 'night')}, camera movement: {cam_motion.replace('_', ' ')}, "
                f"{style['prompt_suffix_en']}"
            )
            scene_shots.append(
                {
                    "idx": sh_i + 1,
                    "shot_type": st_type,
                    "camera_motion": cam_motion,
                    "prompt_ko": prompt_ko,
                    "prompt_en": prompt_en,
                    "character_names": cast_names,
                    "speaker_name": speaker_name,
                    "dialogue_text": dialogue_text,
                    "duration_sec": 5.5 if sh_i % 2 == 0 else 6.0,
                    "chain_from_prev_frame": (sh_i > 0 and st_type in ("close_up", "over_shoulder")),
                }
            )
        scenes.append(
            {
                "idx": s_i + 1,
                "title": f"{loc['name']} — 장면 {s_i + 1}",
                "location_name": loc["name"],
                "time_of_day": loc.get("time_of_day", "night"),
                "mood": mood,
                "bgm_prompt_en": bgm_map.get(mood, bgm_map["noir"]),
                "shots": scene_shots,
            }
        )
    return {"scenes": scenes}


async def translate_or_optimize_prompt(
    prompt_ko: str,
    style_preset: str,
    character_dnas: list[str],
    location_dna: str,
    settings: dict[str, Any],
) -> str:
    style = STYLE_PRESETS.get(style_preset) or STYLE_PRESETS["cinematic_live"]
    if settings.get("llm", {}).get("mode") == "openai_compat":
        try:
            sys_prompt = "한국어 영화 샷 묘사를 Flux/Wan 이미지·영상 생성용 간결한 영문 시네마 프롬프트로 번역 및 최적화하세요. JSON {\"prompt_en\":\"...\"} 만 반환."
            user_prompt = (
                f"샷 묘사(한국어): {prompt_ko}\n"
                f"캐릭터 DNA: {' | '.join(character_dnas)}\n"
                f"장소 DNA: {location_dna}\n"
                f"화풍: {style['prompt_suffix_en']}"
            )
            data = await _openai_chat_json(settings, sys_prompt, user_prompt, retries=2)
            if data.get("prompt_en"):
                return str(data["prompt_en"])
        except Exception:  # noqa: BLE001
            pass

    parts = [location_dna, ", ".join(d for d in character_dnas if d), f"cinematic moment: {prompt_ko}", style["prompt_suffix_en"]]
    return ", ".join(p for p in parts if p)


async def test_llm_connection(base_url: str, api_key: str, model: str) -> dict[str, Any]:
    url = base_url.rstrip("/")
    headers = {"Authorization": f"Bearer {api_key or 'ollama'}"}
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.get(f"{url}/models", headers=headers)
            resp.raise_for_status()
            data = resp.json()
            models = [m.get("id", "") for m in data.get("data", [])][:15]
            return {"ok": True, "models": models, "target_model": model, "message": f"연결 성공 ({len(models)}개 모델 확인)"}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "models": [], "message": f"연결 실패: {exc}"}
