import { useState } from 'react'
import { Edit3, Sparkles, Link2 } from 'lucide-react'
import { mediaUrl } from '../api'
import type { ProjectDetail, ShotItem } from '../types'

interface ShotGridEditorProps {
  project: ProjectDetail
  onEditShot: (shot: ShotItem) => void
  onUpgradeScene: (sceneId: string) => void
}

type FilterMode = 'all' | 'fallback' | 'animatic'

export function ShotGridEditor({ project, onEditShot, onUpgradeScene }: ShotGridEditorProps) {
  const [filter, setFilter] = useState<FilterMode>('all')
  const charMap = new Map(project.characters.map((c) => [c.id, c]))

  const matches = (shot: ShotItem) => {
    if (filter === 'fallback') return shot.status === 'fallback' || shot.status === 'failed'
    if (filter === 'animatic') return shot.render_tier === 'animatic'
    return true
  }

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 18 }}>
      <div className="toolbar-row">
        <div className="filter-pills">
          <button type="button" className={`filter-pill ${filter === 'all' ? 'active' : ''}`} onClick={() => setFilter('all')}>
            전체 ({project.stats.shots})
          </button>
          <button type="button" className={`filter-pill ${filter === 'fallback' ? 'active' : ''}`} onClick={() => setFilter('fallback')}>
            폴백/실패만 ({project.stats.fallback_shots})
          </button>
          <button type="button" className={`filter-pill ${filter === 'animatic' ? 'active' : ''}`} onClick={() => setFilter('animatic')}>
            애니매틱만 ({project.stats.animatic_shots})
          </button>
        </div>
        <span style={{ fontSize: '0.8rem', color: 'var(--text-secondary)' }}>
          샷 카드를 눌러 대사·프롬프트·시드를 수정하면 해당 샷만 재생성 후 마스터 MP4가 자동 갱신됩니다.
        </span>
      </div>

      {project.chapters.length === 0 && (
        <div className="panel" style={{ alignItems: 'center', color: 'var(--text-muted)' }}>
          대본 및 샷 리스트를 생성하는 중입니다...
        </div>
      )}

      {project.chapters.map((ch) => (
        <div key={ch.id} style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
          <h2 className="section-heading" style={{ marginBottom: 0 }}>{ch.title}</h2>

          {ch.scenes.map((sc) => {
            const visibleShots = sc.shots.filter(matches)
            if (visibleShots.length === 0 && filter !== 'all') return null
            const hasAnimatic = sc.shots.some((s) => s.render_tier === 'animatic')
            return (
              <div key={sc.id} className="scene-block">
                <div className="scene-header">
                  <div>
                    <strong style={{ fontSize: '0.94rem' }}>{sc.title}</strong>
                    <span style={{ marginLeft: 10, fontSize: '0.78rem', color: 'var(--text-muted)' }}>
                      {sc.time_of_day} · 분위기: {sc.mood} · {sc.shots.length}샷
                    </span>
                  </div>
                  {hasAnimatic && (
                    <button
                      type="button"
                      className="btn btn-secondary btn-sm"
                      onClick={() => onUpgradeScene(sc.id)}
                    >
                      <Sparkles size={13} />
                      이 씬 풀 AI 비디오 업그레이드
                    </button>
                  )}
                </div>

                <div className="shot-grid">
                  {visibleShots.map((sh) => {
                    const speaker = sh.speaker_character_id ? charMap.get(sh.speaker_character_id) : undefined
                    return (
                      <article
                        key={sh.id}
                        className={`shot-card ${sh.status === 'fallback' ? 'fallback' : ''}`}
                      >
                        {sh.keyframe_path ? (
                          <img
                            className="shot-thumb"
                            src={mediaUrl(project.id, sh.keyframe_path, `${sh.version}_${sh.updated_at}`)}
                            alt={`샷 ${sh.global_idx} 키프레임`}
                            loading="lazy"
                          />
                        ) : (
                          <div className="shot-thumb-placeholder">키프레임 생성 대기 중...</div>
                        )}

                        <div className="shot-body">
                          <div className="shot-top-row">
                            <span className="mono" style={{ fontSize: '0.76rem', color: 'var(--accent)', fontWeight: 600 }}>
                              S{String(sc.idx).padStart(2, '0')}-SH{String(sh.idx).padStart(2, '0')} (v{sh.version})
                            </span>
                            <div style={{ display: 'flex', gap: 5, flexWrap: 'wrap' }}>
                              {sh.chain_from_prev_frame && (
                                <span className="badge info" title="직전 샷 마지막 프레임 이어붙이기">
                                  <Link2 size={10} /> 체이닝
                                </span>
                              )}
                              <span className={`badge ${sh.render_tier === 'full_video' ? 'amber' : ''}`}>
                                {sh.render_tier === 'full_video' ? '풀비디오' : '애니매틱'}
                              </span>
                              <span
                                className={`badge ${
                                  sh.status === 'done'
                                    ? 'done'
                                    : sh.status === 'fallback'
                                    ? 'fallback'
                                    : sh.status === 'running'
                                    ? 'running'
                                    : sh.status === 'failed'
                                    ? 'failed'
                                    : ''
                                }`}
                              >
                                {sh.status === 'done'
                                  ? '완료'
                                  : sh.status === 'fallback'
                                  ? '폴백'
                                  : sh.status === 'running'
                                  ? '생성중'
                                  : '대기'}
                              </span>
                            </div>
                          </div>

                          <p className="shot-dialogue">
                            {speaker ? <strong style={{ color: 'var(--accent)' }}>{speaker.name}: </strong> : null}
                            {sh.dialogue_text || '(대사 없음)'}
                          </p>
                          <p className="shot-prompt-preview">{sh.prompt_ko}</p>

                          {sh.last_error && (
                            <div style={{ fontSize: '0.72rem', color: 'var(--status-warn)' }}>
                              폴백 사유: {sh.last_error}
                            </div>
                          )}

                          <div className="shot-footer">
                            <span className="mono" style={{ fontSize: '0.74rem', color: 'var(--text-muted)' }}>
                              {sh.duration_sec.toFixed(1)}s · {sh.camera_motion} · #{sh.seed}
                            </span>
                            <button
                              type="button"
                              className="btn btn-secondary btn-sm"
                              onClick={() => onEditShot(sh)}
                              id={`edit-shot-btn-${sh.global_idx}`}
                            >
                              <Edit3 size={13} />
                              수정·재생성
                            </button>
                          </div>
                        </div>
                      </article>
                    )
                  })}
                </div>
              </div>
            )
          })}
        </div>
      ))}
    </div>
  )
}
