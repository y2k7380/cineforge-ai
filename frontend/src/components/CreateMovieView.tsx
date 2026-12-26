import { useEffect, useState } from 'react'
import { Sparkles, Play, Film, Clapperboard, Trash2, FolderOpen } from 'lucide-react'
import { api, mediaUrl } from '../api'
import type { AspectRatio, EstimateData, InputMode, PresetsData, ProjectSummary, QualityTier } from '../types'

interface CreateMovieViewProps {
  presets: PresetsData
  executionMode: 'simulator' | 'live_gpu'
  projects: ProjectSummary[]
  onCreated: (projectId: string) => void
  onOpenProject: (projectId: string) => void
  onRequestDeleteProject: (project: ProjectSummary) => void
}

const SAMPLES: { label: string; mode: InputMode; style: string; text: string }[] = [
  {
    label: '빗속 서울 전당포',
    mode: 'idea',
    style: 'korean_noir',
    text: '빗속의 서울 을지로, 타인의 잊고 싶은 기억을 담보로 받는 전당포 주인에게 어젯밤을 지워버린 의뢰인이 찾아오며 벌어지는 한국 누아르 스릴러.',
  },
  {
    label: '2089 화성 기지',
    mode: 'synopsis',
    style: 'scifi_cyberpunk',
    text: '2089년 고립된 화성 기지. 산소 고갈까지 48시간 남은 순간, 이미 폐기된 지구 궤도 위성에서 정체불명의 한국어 모스 신호가 수신된다. 통신관 도윤과 AI 연구원 지안은 마지막 안테나를 열어 진실을 마주한다.',
  },
  {
    label: '멈춘 시골 기차역',
    mode: 'idea',
    style: 'anime_film',
    text: '시간이 오후 3시 17분에 멈춘 시골 바닷가 간이역. 10년 만에 필름 카메라를 들고 돌아온 사진작가 지망생이 매일 시계를 감는 역무원과 여름의 마지막 열차를 기다린다.',
  },
]

function formatDuration(sec: number): string {
  const m = Math.floor(sec / 60)
  const s = Math.floor(sec % 60)
  return `${String(m).padStart(2, '0')}:${String(s).padStart(2, '0')}`
}

export function CreateMovieView({
  presets,
  executionMode,
  projects,
  onCreated,
  onOpenProject,
  onRequestDeleteProject,
}: CreateMovieViewProps) {
  const [inputMode, setInputMode] = useState<InputMode>('idea')
  const [titleHint, setTitleHint] = useState('')
  const [inputText, setInputText] = useState(SAMPLES[0].text)
  const [lengthPreset, setLengthPreset] = useState('trailer_1m')
  const [qualityTier, setQualityTier] = useState<QualityTier>('animatic')
  const [aspectRatio, setAspectRatio] = useState<AspectRatio>('16:9')
  const [stylePreset, setStylePreset] = useState('korean_noir')
  const [burnSubtitles, setBurnSubtitles] = useState(true)
  const [estimate, setEstimate] = useState<EstimateData | null>(null)
  const [submitting, setSubmitting] = useState(false)
  const [error, setError] = useState('')

  useEffect(() => {
    let active = true
    api
      .estimate({ length_preset: lengthPreset, quality_tier: qualityTier, execution_mode: executionMode })
      .then((res) => {
        if (active) setEstimate(res)
      })
      .catch(() => {
        if (active) setEstimate(null)
      })
    return () => {
      active = false
    }
  }, [lengthPreset, qualityTier, executionMode])

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!inputText.trim() || inputText.trim().length < 4) {
      setError('아이디어, 시놉시스 또는 대본을 4자 이상 입력해 주세요.')
      return
    }
    setError('')
    setSubmitting(true)
    try {
      const proj = await api.createProject({
        input_mode: inputMode,
        input_text: inputText.trim(),
        title_hint: titleHint.trim() || null,
        length_preset: lengthPreset,
        quality_tier: qualityTier,
        aspect_ratio: aspectRatio,
        style_preset: stylePreset,
        burn_subtitles: burnSubtitles,
        auto_start: true,
      })
      onCreated(proj.id)
    } catch (err) {
      setError(err instanceof Error ? err.message : '프로젝트 생성에 실패했습니다.')
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <div className="create-wrap">
      {projects.length > 0 && (
        <section className="library-section" aria-label="내 영화 보관함">
          <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 10 }}>
            <h2 className="section-heading" style={{ marginBottom: 0 }}>
              내 영화 보관함 ({projects.length})
            </h2>
            <span style={{ fontSize: '0.78rem', color: 'var(--text-muted)' }}>
              이전 작품을 바로 열거나 아래에서 새 영화를 시작하세요
            </span>
          </div>
          <div className="library-grid">
            {projects.map((p) => (
              <article key={p.id} className="library-card">
                <button
                  type="button"
                  className="library-thumb-btn"
                  onClick={() => onOpenProject(p.id)}
                  aria-label={`${p.title} 열기`}
                >
                  {p.thumbnail_path ? (
                    <img
                      className="library-thumb"
                      src={mediaUrl(p.id, p.thumbnail_path, p.updated_at)}
                      alt={p.title}
                      loading="lazy"
                    />
                  ) : (
                    <div className="shot-thumb-placeholder" style={{ height: '100%' }}>
                      <Film size={22} />
                    </div>
                  )}
                  {p.total_duration_sec > 0 && (
                    <span className="library-duration">{formatDuration(p.total_duration_sec)}</span>
                  )}
                </button>
                <div className="library-body">
                  <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 6 }}>
                    <span className={`badge ${p.status === 'completed' ? 'done' : p.status === 'running' ? 'running' : p.status === 'failed' ? 'failed' : ''}`}>
                      {p.status === 'completed'
                        ? '완성'
                        : p.status === 'running'
                        ? '제작중'
                        : p.status === 'paused'
                        ? '일시정지'
                        : p.status === 'failed'
                        ? '오류'
                        : p.status}
                    </span>
                    <span className="mono" style={{ fontSize: '0.72rem', color: 'var(--text-muted)' }}>
                      {p.completed_shots}/{p.shot_count || '?'}샷 · {p.aspect_ratio}
                    </span>
                  </div>
                  <div className="library-title" title={p.title}>{p.title}</div>
                  <div className="library-footer">
                    <button
                      type="button"
                      className="btn btn-secondary btn-sm"
                      onClick={() => onOpenProject(p.id)}
                      id={`open-project-btn-${p.id}`}
                    >
                      <FolderOpen size={13} />
                      스튜디오 열기
                    </button>
                    <button
                      type="button"
                      className="btn btn-ghost btn-sm"
                      aria-label={`${p.title} 삭제`}
                      onClick={() => onRequestDeleteProject(p)}
                    >
                      <Trash2 size={13} />
                    </button>
                  </div>
                </div>
              </article>
            ))}
          </div>
        </section>
      )}

      <div className="create-hero">
        <h1>아이디어 한 줄로, 장편영화를 처음부터 끝까지</h1>
        <p>
          시나리오 확장부터 캐릭터·장소 레퍼런스 시트, 키프레임/AI 영상, 다중 화자 한국어 더빙, 씬별 BGM, 자막 합성까지
          원클릭으로 자동 생성합니다. 완성 후에는 마음에 들지 않는 샷만 골라 다시 찍을 수 있습니다.
        </p>
      </div>

      <form onSubmit={handleSubmit} className="panel" id="create-movie-form">
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 12 }}>
          <div className="segmented" role="tablist" aria-label="입력 방식">
            <button
              type="button"
              role="tab"
              aria-selected={inputMode === 'idea'}
              className={inputMode === 'idea' ? 'active' : ''}
              onClick={() => setInputMode('idea')}
            >
              한 줄 아이디어
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={inputMode === 'synopsis'}
              className={inputMode === 'synopsis' ? 'active' : ''}
              onClick={() => setInputMode('synopsis')}
            >
              시놉시스
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={inputMode === 'script'}
              className={inputMode === 'script' ? 'active' : ''}
              onClick={() => setInputMode('script')}
            >
              기존 대본 붙여넣기
            </button>
          </div>

          <div className="sample-row">
            <span style={{ fontSize: '0.76rem', color: 'var(--text-muted)' }}>예시 채우기:</span>
            {SAMPLES.map((s) => (
              <button
                key={s.label}
                type="button"
                className="sample-chip"
                onClick={() => {
                  setInputMode(s.mode)
                  setStylePreset(s.style)
                  setInputText(s.text)
                  setTitleHint('')
                }}
              >
                {s.label}
              </button>
            ))}
          </div>
        </div>

        <div className="field">
          <label className="field-label" htmlFor="movie-title-input">
            작품 제목 (선택 — 비워두면 AI가 자동 작명)
          </label>
          <input
            id="movie-title-input"
            className="input"
            type="text"
            placeholder="예: 빗속의 전당포"
            value={titleHint}
            onChange={(e) => setTitleHint(e.target.value)}
          />
        </div>

        <div className="field">
          <label className="field-label" htmlFor="movie-story-input">
            {inputMode === 'idea'
              ? '영화 아이디어'
              : inputMode === 'synopsis'
              ? '줄거리 및 시놉시스'
              : '대본 원문 (장면·대사 포함)'}
          </label>
          <textarea
            id="movie-story-input"
            className="textarea"
            rows={inputMode === 'script' ? 7 : 4}
            placeholder="한국어로 자유롭게 입력하세요. 이미지·영상 프롬프트는 내부에서 영문으로 자동 최적화됩니다."
            value={inputText}
            onChange={(e) => setInputText(e.target.value)}
          />
        </div>

        <div className="field">
          <span className="field-label">길이 프리셋 (장편은 챕터 단위로 분할 생성)</span>
          <div className="option-grid three-col">
            {presets.length_presets.map((lp) => (
              <button
                key={lp.id}
                type="button"
                className={`choice-tile ${lengthPreset === lp.id ? 'selected' : ''}`}
                onClick={() => setLengthPreset(lp.id)}
              >
                <span className="choice-title">{lp.label}</span>
                <span className="choice-desc">{lp.description}</span>
              </button>
            ))}
          </div>
        </div>

        <div className="field">
          <span className="field-label">영상 품질 티어</span>
          <div className="option-grid two-col">
            <button
              type="button"
              className={`choice-tile ${qualityTier === 'animatic' ? 'selected' : ''}`}
              onClick={() => setQualityTier('animatic')}
            >
              <span className="choice-title" style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
                <Film size={15} /> 애니매틱 프리뷰 (빠름·저비용 권장)
              </span>
              <span className="choice-desc">
                일관된 키프레임 + 부드러운 카메라 모션 + 다중 화자 TTS + BGM + 자막. 완성 후 원하는 씬만 1클릭 풀비디오 승격 가능.
              </span>
            </button>
            <button
              type="button"
              className={`choice-tile ${qualityTier === 'full_video' ? 'selected' : ''}`}
              onClick={() => setQualityTier('full_video')}
            >
              <span className="choice-title" style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
                <Clapperboard size={15} /> 풀 AI 비디오 (ComfyUI Wan I2V)
              </span>
              <span className="choice-desc">
                모든 샷을 I2V AI 영상으로 생성하며 직전 샷 마지막 프레임 체이닝과 실패 샷 자동 폴백을 지원합니다.
              </span>
            </button>
          </div>
        </div>

        <div className="form-row-2">
          <div className="field">
            <label className="field-label" htmlFor="aspect-select">화면 비율</label>
            <select
              id="aspect-select"
              className="select"
              value={aspectRatio}
              onChange={(e) => setAspectRatio(e.target.value as AspectRatio)}
            >
              {presets.aspect_ratios.map((ar) => (
                <option key={ar.id} value={ar.id}>{ar.label}</option>
              ))}
            </select>
          </div>

          <div className="field">
            <label className="field-label" htmlFor="style-select">화풍 프리셋</label>
            <select
              id="style-select"
              className="select"
              value={stylePreset}
              onChange={(e) => setStylePreset(e.target.value)}
            >
              {presets.style_presets.map((st) => (
                <option key={st.id} value={st.id}>{st.label} — {st.description}</option>
              ))}
            </select>
          </div>
        </div>

        <label style={{ display: 'inline-flex', alignItems: 'center', gap: 8, cursor: 'pointer', fontSize: '0.88rem', color: 'var(--text-secondary)' }}>
          <input
            type="checkbox"
            checked={burnSubtitles}
            onChange={(e) => setBurnSubtitles(e.target.checked)}
          />
          한국어 자막을 MP4 영상에 직접 입히기 (SRT·WebVTT 별도 파일도 항상 함께 생성)
        </label>

        {estimate && (
          <div className="estimator-strip" aria-live="polite">
            <div className="estimator-metrics">
              <div className="metric-item">
                <span className="metric-label">구성</span>
                <span className="metric-val">{estimate.chapters}장 · {estimate.scenes}씬</span>
              </div>
              <div className="metric-item">
                <span className="metric-label">총 샷 수</span>
                <span className="metric-val amber">{estimate.total_shots} 샷</span>
              </div>
              <div className="metric-item">
                <span className="metric-label">예상 러닝타임</span>
                <span className="metric-val">~{estimate.estimated_runtime_min}분</span>
              </div>
              <div className="metric-item">
                <span className="metric-label">예상 제작 시간</span>
                <span className="metric-val">~{estimate.estimated_render_minutes}분</span>
              </div>
              <div className="metric-item">
                <span className="metric-label">{executionMode === 'simulator' ? '예상 비용' : '권장 VRAM / 참고 비용'}</span>
                <span className="metric-val">
                  {executionMode === 'simulator'
                    ? '무료 (로컬 시뮬레이터)'
                    : `${estimate.estimated_vram_gb}GB / ~$${estimate.estimated_cloud_gpu_usd}`}
                </span>
              </div>
            </div>
            <div className="estimator-notes">
              {estimate.notes.map((n, idx) => (
                <span key={idx}>• {n}</span>
              ))}
            </div>
          </div>
        )}

        {error && <div className="status-callout err">{error}</div>}

        <div style={{ display: 'flex', justifyContent: 'flex-end', alignItems: 'center', gap: 12 }}>
          <button
            type="submit"
            className="btn btn-primary btn-lg"
            id="start-auto-generation-btn"
            disabled={submitting}
          >
            {submitting ? <Sparkles size={18} /> : <Play size={18} />}
            {submitting ? '스튜디오 가동 중...' : '원클릭 장편영화 자동 생성 시작'}
          </button>
        </div>
      </form>
    </div>
  )
}
