import { useState } from 'react'
import { Pause, Play, Square, RotateCcw, ChevronDown, ChevronUp } from 'lucide-react'
import type { ProjectDetail } from '../types'

interface PipelineProgressProps {
  project: ProjectDetail
  onPause: () => void
  onResume: () => void
  onCancel: () => void
  onRetryFallbacks: () => void
}

const STAGES = [
  { id: 'planning', label: '기획·구성' },
  { id: 'bible_assets', label: '캐릭터·장소 시트' },
  { id: 'scripting', label: '대본·샷 분해' },
  { id: 'production', label: '영상·음성·조립' },
  { id: 'finalizing', label: '최종 합본' },
]

function stageIndex(stage: string): number {
  if (stage === 'completed') return 5
  const idx = STAGES.findIndex((s) => s.id === stage)
  return idx >= 0 ? idx : 0
}

export function PipelineProgress({
  project,
  onPause,
  onResume,
  onCancel,
  onRetryFallbacks,
}: PipelineProgressProps) {
  const [showLogs, setShowLogs] = useState(project.status === 'running')
  const curIdx = stageIndex(project.current_stage)
  const lastLog = project.logs[project.logs.length - 1]
  const isRunning = project.status === 'running'
  const isPausedOrFailed = ['paused', 'failed', 'cancelled', 'created'].includes(project.status)

  return (
    <section className="pipeline-card" aria-label="자동 제작 진행 현황">
      <div className="pipeline-top">
        <div className="stage-rail">
          {STAGES.map((st, idx) => {
            const cls =
              project.status === 'completed' || idx < curIdx
                ? 'done'
                : idx === curIdx && isRunning
                ? 'active'
                : ''
            return (
              <span key={st.id} className={`stage-pill ${cls}`}>
                {st.label}
              </span>
            )
          })}
        </div>

        <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
          {project.stats.fallback_shots > 0 && !isRunning && (
            <button type="button" className="btn btn-secondary btn-sm" onClick={onRetryFallbacks}>
              <RotateCcw size={13} />
              폴백 샷 재시도 ({project.stats.fallback_shots})
            </button>
          )}
          {isRunning && (
            <>
              <button type="button" className="btn btn-secondary btn-sm" onClick={onPause}>
                <Pause size={13} />
                일시정지
              </button>
              <button type="button" className="btn btn-danger btn-sm" onClick={onCancel}>
                <Square size={13} />
                취소
              </button>
            </>
          )}
          {isPausedOrFailed && (
            <button type="button" className="btn btn-primary btn-sm" onClick={onResume}>
              <Play size={13} />
              {project.status === 'paused' ? '체크포인트에서 재개' : '이어서 생성'}
            </button>
          )}
          <button type="button" className="btn btn-ghost btn-sm" onClick={() => setShowLogs((v) => !v)}>
            로그 {showLogs ? <ChevronUp size={14} /> : <ChevronDown size={14} />}
          </button>
        </div>
      </div>

      <div style={{ display: 'flex', alignItems: 'center', gap: 12 }}>
        <progress
          className="cf-progress"
          max={100}
          value={Math.min(100, Math.max(0, project.progress_pct))}
          aria-label="영화 제작 진행률"
        />
        <span className="mono" style={{ fontSize: '0.82rem', color: 'var(--accent)', minWidth: '48px', textAlign: 'right' }}>
          {Math.round(project.progress_pct)}%
        </span>
      </div>

      <div
        role="status"
        aria-live="polite"
        style={{ fontSize: '0.82rem', color: project.status === 'failed' ? 'var(--status-error)' : 'var(--text-secondary)' }}
      >
        {project.status === 'completed'
          ? `완성됨 · 총 ${project.stats.chapters}개 챕터, ${project.stats.shots}개 샷이 마스터 MP4로 합본되었습니다.`
          : project.status === 'failed'
          ? `오류 중단: ${project.error_message || '상세 로그를 확인하세요.'}`
          : lastLog?.message || '파이프라인 대기 중...'}
      </div>

      {showLogs && project.logs.length > 0 && (
        <div className="log-drawer scroller">
          {project.logs.slice(-40).map((lg) => (
            <div key={lg.id} className={`log-line ${lg.level}`}>
              <span style={{ color: 'var(--text-muted)', flexShrink: 0 }}>[{lg.stage}]</span>
              <span>{lg.message}</span>
            </div>
          ))}
        </div>
      )}
    </section>
  )
}
