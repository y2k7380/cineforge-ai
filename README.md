# CineForge AI — 원클릭 장편영화 자동 제작 스튜디오

아이디어 한 줄, 시놉시스, 또는 기존 대본을 넣으면 **기획/시나리오 → 캐릭터·장소 레퍼런스 바이블 → 샷별 키프레임/AI 영상(I2V) → 다중 화자 한국어 TTS & BGM → SRT/WebVTT/번인 자막 → FFmpeg 마스터 MP4**까지 원클릭으로 자동 생성하는 로컬/셀프호스트 영화 제작 앱입니다.

## 주요 기능

- **원클릭 자동 생성 + 사후 외과적 수정**: 완성 후 마음에 안 드는 샷만 클릭해 프롬프트·대사·화자·카메라 모션·시드를 수정하면 **해당 샷만 재생성**하고 챕터 및 전체 마스터 MP4를 증분 재합성합니다.
- **2단계 품질 티어 + 6종 길이 프리셋**: `애니매틱 프리뷰` ↔ `풀 AI 비디오(ComfyUI Wan I2V)`, `1분 트레일러`부터 `120분 대작 장편`(챕터 단위 LLM 분할 확장)까지 지원하며 시작 전 예상 샷 수·시간·VRAM·비용을 안내합니다.
- **자체 GPU 서버(ComfyUI) 네이티브 연동**: 멀티 GPU 노드 풀, `/system_stats` 헬스 체크, 커스텀 워크플로우 API JSON 업로드/편집(`{{PROMPT}}`, `{{SEED}}`, `{{START_FRAME}}` 등 치환 토큰 지원).
- **체크포인트 복구 & 폴백 안정성**: 중단/재개 지원, 챕터별 중간 MP4 즉시 미리보기, 반복 실패 샷 자동 애니매틱 폴백 및 사후 일괄 재시도.
- **내장 시뮬레이터 모드**: GPU가 없는 환경에서도 Pillow 기반 시네마 스토리보드·캐릭터 시트 + TTS/오프라인 스테레오 BGM + FFmpeg H.264/AAC 렌더링으로 전체 E2E 파이프라인을 즉시 검증할 수 있습니다.

## 빠른 시작

```bash
chmod +x start.sh
./start.sh
```

브라우저에서 `http://localhost:8000`에 접속합니다.

## 실제 로컬 GPU / 오픈소스 모델 연결 방법

웹 UI 우측 상단 **설정** 버튼을 열고 **자체 GPU Live 모드**로 전환하세요.

1. **LLM (Ollama / vLLM / LM Studio / 클라우드 OpenAI 호환)**
   - 예: `ollama pull qwen2.5:14b` → Base URL: `http://localhost:11434/v1`, Model: `qwen2.5:14b`
2. **ComfyUI GPU 노드 (Flux · Wan 2.1 I2V · ACE-Step BGM)**
   - 하나 이상의 ComfyUI URL(`http://127.0.0.1:8188`)을 등록하고 **전체 노드 헬스 체크**를 클릭하세요.
   - `backend/app/workflows/`의 기본 API JSON 템플릿을 그대로 쓰거나, **워크플로우 JSON** 탭에서 본인 ComfyUI API JSON을 업로드해 교체할 수 있습니다.
3. **음성(TTS) & 배경음악(BGM)**
   - 기본: 설치가 필요 없는 **Edge-TTS 한국어 신경망 음성** (오프라인 시 자동 폴백) + **내장 스테레오 앰비언트 스코어**.
   - 확장: 로컬 Kokoro/CosyVoice/Fish-Speech(`/v1/audio/speech`), ComfyUI ACE-Step BGM 워크플로우 선택 가능.

## 테스트 실행

```bash
backend/.venv/bin/pytest -v backend/tests
```
