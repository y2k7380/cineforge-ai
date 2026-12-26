import { useEffect, useRef, useState } from 'react'
import {
  Edit3,
  Sparkles,
  Link2,
  Search,
  Volume2,
  VolumeX,
  Play,
  Image as ImageIcon,
  RefreshCw,
  ArrowLeft,
  ArrowRight,
  Plus,
  Trash2,
  X,
} from 'lucide-react'
import { api, mediaUrl } from '../api'
import type { CameraMotion, PresetsData, ProjectDetail, SceneItem, ShotItem } from '../types'

interface ShotGridEditorProps {
  project: ProjectDetail
  presets: PresetsData
  onEditShot: (shot: ShotItem) => void
  onRerollShot: (shot: ShotItem) => Promise<void>
  onRequestDeleteShot: (shot: ShotItem) => void
  onUpgradeScene: (sceneId: string) => void
  onRefresh: () => void
  onToast: (msg: string) => void
}

type FilterMode = 'all' | 'fallback' | 'animatic'

export function ShotGridEditor({
  project,
  presets,
  onEditShot,
  onRerollShot,
  onRequestDeleteShot,
  onUpgradeScene,
  onRefresh,
  onToast,
}: ShotGridEditorProps) {
  const [filter, setFilter] = useState<FilterMode>('all')
  const [query, setQuery] = useState('')
  const [previewClipIds, setPreviewClipIds] = useState<Record<string, boolean>>({})
  const [playingAudioId, setPlayingAudioId] = useState<string | null>(null)
  const [busyShotId, setBusyShotId] = useState<string | null>(null)
  const [addingScene, setAddingScene] = useState<SceneItem | null>(null)
  const [newPromptKo, setNewPromptKo] = useState('')
  const [newDialogue, setNewDialogue] = useState('')
  const [newSpeakerId, setNewSpeakerId] = useState('')
  const [newCamera, setNewCamera] = useState<CameraMotion>('zoom_in')
  const [addingBusy, setAddingBusy] = useState(false)

  const audioRef = useRef<HTMLAudioElement | null>(null)
  const addDialogRef = useRef<HTMLDialogElement | null>(null)
  const charMap = new Map(project.characters.map((c) => [c.id, c]))

  useEffect(() => {
    const dlg = addDialogRef.current
    if (!dlg) return
    if (addingScene) {
      setNewPromptKo('')
      setNewDialogue('')
      setNewSpeakerId(project.characters[0]?.id || '')
      setNewCamera('zoom_in')
      if (!dlg.open) dlg.showModal()
    } else if (dlg.open) {
      dlg.close()
    }
  }, [addingScene, project.characters])

  useEffect(() => {
    const dlg = addDialogRef.current
    if (!dlg || 'closedBy' in HTMLDialogElement.prototype) return
    let pressedOutside = false
    const outside = (e: PointerEvent) => {
      const r = dlg.getBoundingClientRect()
      return e.clientX < r.left || e.clientX > r.right || e.clientY < r.top || e.clientY > r.bottom
    }
    const onDown = (e: PointerEvent) => { pressedOutside = outside(e) }
    const onUp = (e: PointerEvent) => { if (pressedOutside && outside(e)) dlg.close() }
    dlg.addEventListener('pointerdown', onDown)
    dlg.addEventListener('pointerup', onUp)
    return () => {
      dlg.removeEventListener('pointerdown', onDown)
      dlg.removeEventListener('pointerup', onUp)
    }
  }, [])

  const q = query.trim().toLowerCase()
  const matches = (shot: ShotItem) => {
    if (filter === 'fallback' && shot.status !== 'fallback' && shot.status !== 'failed') return false
    if (filter === 'animatic' && shot.render_tier !== 'animatic') return false
    if (!q) return true
    const sp = shot.speaker_character_id ? charMap.get(shot.speaker_character_id)?.name || '' : ''
    return (
      shot.dialogue_text.toLowerCase().includes(q) ||
      shot.prompt_ko.toLowerCase().includes(q) ||
      sp.toLowerCase().includes(q) ||
      String(shot.global_idx).includes(q)
    )
  }

  const toggleAudio = (sh: ShotItem) => {
    if (!sh.audio_path || !audioRef.current) return
    if (playingAudioId === sh.id) {
      audioRef.current.pause()
      setPlayingAudioId(null)
      return
    }
    audioRef.current.src = mediaUrl(project.id, sh.audio_path, `${sh.version}_${sh.updated_at}`)
    audioRef.current.play().catch(() => setPlayingAudioId(null))
    setPlayingAudioId(sh.id)
  }

  const handleReroll = async (sh: ShotItem) => {
    setBusyShotId(sh.id)
    try {
      await onRerollShot(sh)
    } finally {
      setBusyShotId(null)
    }
  }

  const handleMove = async (sc: SceneItem, idx: number, dir: -1 | 1) => {
    const targetIdx = idx + dir
    if (targetIdx < 0 || targetIdx >= sc.shots.length) return
    const nextIds = sc.shots.map((s) => s.id)
    const tmp = nextIds[idx]
    nextIds[idx] = nextIds[targetIdx]
    nextIds[targetIdx] = tmp
    setBusyShotId(sc.shots[idx].id)
    try {
      await api.reorderSceneShots(project.id, sc.id, nextIds)
      onToast('샷 순서를 변경하고 마스터 MP4를 재합성했습니다.')
      onRefresh()
    } catch (err) {
      onToast(err instanceof Error ? err.message : '순서 변경 실패')
    } finally {
      setBusyShotId(null)
    }
  }

  const handleAddShotSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!addingScene || !newPromptKo.trim()) return
    setAddingBusy(true)
    try {
      await api.addShot(project.id, addingScene.id, {
        prompt_ko: newPromptKo.trim(),
        dialogue_text: newDialogue.trim(),
        speaker_character_id: newSpeakerId || null,
        camera_motion: newCamera,
      })
      onToast('새 샷을 추가하고 마스터 MP4를 갱신했습니다.')
      setAddingScene(null)
      onRefresh()
    } catch (err) {
      onToast(err instanceof Error ? err.message : '샷 추가 실패')
    } finally {
      setAddingBusy(false)
    }
  }

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 18 }}>
      <audio ref={audioRef} onEnded={() => setPlayingAudioId(null)} style={{ display: 'none' }} />

      <div className="toolbar-row">
        <div style={{ display: 'flex', alignItems: 'center', gap: 10, flexWrap: 'wrap', flex: 1 }}>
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

          <div className="search-input-wrap">
            <Search size={14} />
            <input
              type="search"
              id="storyboard-search-input"
              className="input"
              placeholder="대사 · 연출 · 인물 검색..."
              aria-label="스토리보드 검색"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
            />
          </div>
        </div>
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
            if (visibleShots.length === 0 && (filter !== 'all' || q)) return null
            const hasAnimatic = sc.shots.some((s) => s.render_tier === 'animatic')
            const chTotalShots = ch.scenes.reduce((acc, item) => acc + item.shots.length, 0)
            return (
              <div key={sc.id} className="scene-block">
                <div className="scene-header">
                  <div>
                    <strong style={{ fontSize: '0.94rem' }}>{sc.title}</strong>
                    <span style={{ marginLeft: 10, fontSize: '0.78rem', color: 'var(--text-muted)' }}>
                      {sc.time_of_day} · 분위기: {sc.mood} · {sc.shots.length}샷
                    </span>
                  </div>
                  <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
                    <button
                      type="button"
                      className="btn btn-secondary btn-sm"
                      id={`add-shot-btn-${sc.idx}`}
                      onClick={() => setAddingScene(sc)}
                    >
                      <Plus size={13} />
                      샷 추가
                    </button>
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
                </div>

                <div className="shot-grid">
                  {visibleShots.map((sh) => {
                    const speaker = sh.speaker_character_id ? charMap.get(sh.speaker_character_id) : undefined
                    const rawIdx = sc.shots.findIndex((x) => x.id === sh.id)
                    const showVideo = Boolean(previewClipIds[sh.id] && sh.clip_path)
                    const isBusy = busyShotId === sh.id
                    return (
                      <article
                        key={sh.id}
                        className={`shot-card ${sh.status === 'fallback' ? 'fallback' : ''}`}
                      >
                        <div className="shot-media-wrap">
                          {showVideo ? (
                            <video
                              controls
                              autoPlay
                              loop
                              playsInline
                              src={mediaUrl(project.id, sh.clip_path, `${sh.version}_${sh.updated_at}`)}
                            />
                          ) : sh.keyframe_path ? (
                            <img
                              className="shot-thumb"
                              src={mediaUrl(project.id, sh.keyframe_path, `${sh.version}_${sh.updated_at}`)}
                              alt={`샷 ${sh.global_idx} 키프레임`}
                              loading="lazy"
                            />
                          ) : (
                            <div className="shot-thumb-placeholder">키프레임 생성 대기 중...</div>
                          )}

                          {sh.clip_path && (
                            <button
                              type="button"
                              className="shot-media-toggle"
                              onClick={() =>
                                setPreviewClipIds((prev) => ({ ...prev, [sh.id]: !prev[sh.id] }))
                              }
                            >
                              {showVideo ? <ImageIcon size={12} /> : <Play size={12} />}
                              {showVideo ? '스틸 보기' : '클립 재생'}
                            </button>
                          )}
                        </div>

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

                          <div className="shot-quick-actions">
                            {sh.audio_path && (
                              <button
                                type="button"
                                className="btn btn-ghost btn-sm"
                                title="대사 음성 미리듣기"
                                onClick={() => toggleAudio(sh)}
                              >
                                {playingAudioId === sh.id ? <VolumeX size={13} /> : <Volume2 size={13} />}
                                {playingAudioId === sh.id ? '정지' : '대사 듣기'}
                              </button>
                            )}
                            <button
                              type="button"
                              className="btn btn-ghost btn-sm"
                              title="새 시드로 빠른 재촬영"
                              disabled={isBusy}
                              onClick={() => handleReroll(sh)}
                              id={`reroll-shot-btn-${sh.global_idx}`}
                            >
                              <RefreshCw size={13} />
                              {isBusy ? '처리중' : '재촬영'}
                            </button>
                            <button
                              type="button"
                              className="btn btn-ghost btn-sm"
                              aria-label="이전 순서로 이동"
                              title="앞으로 이동"
                              disabled={isBusy || rawIdx <= 0}
                              onClick={() => handleMove(sc, rawIdx, -1)}
                              style={{ padding: '4px 6px' }}
                            >
                              <ArrowLeft size={13} />
                            </button>
                            <button
                              type="button"
                              className="btn btn-ghost btn-sm"
                              aria-label="다음 순서로 이동"
                              title="뒤로 이동"
                              disabled={isBusy || rawIdx >= sc.shots.length - 1}
                              onClick={() => handleMove(sc, rawIdx, 1)}
                              style={{ padding: '4px 6px' }}
                            >
                              <ArrowRight size={13} />
                            </button>
                            <button
                              type="button"
                              className="btn btn-ghost btn-sm"
                              aria-label="샷 삭제"
                              title="샷 삭제"
                              disabled={isBusy || chTotalShots <= 1}
                              onClick={() => onRequestDeleteShot(sh)}
                              style={{ padding: '4px 6px', marginLeft: 'auto', color: 'var(--status-error)' }}
                            >
                              <Trash2 size={13} />
                            </button>
                          </div>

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

      <dialog
        ref={addDialogRef}
        className="cf-dialog"
        id="add-shot-dialog"
        aria-labelledby="add-shot-title"
        {...({ closedby: 'any' } as Record<string, string>)}
        onClose={() => {
          if (addDialogRef.current) addDialogRef.current.returnValue = ''
          setAddingScene(null)
        }}
      >
        <div className="dialog-header">
          <h1 id="add-shot-title">
            {addingScene ? `${addingScene.title} — 새 샷 추가` : '새 샷 추가'}
          </h1>
          <button type="button" className="btn btn-ghost btn-sm" onClick={() => setAddingScene(null)} aria-label="닫기">
            <X size={18} />
          </button>
        </div>
        <form onSubmit={handleAddShotSubmit}>
          <div className="dialog-body">
            <div className="field">
              <label className="field-label" htmlFor="new-shot-prompt">연출 설명 (한국어)</label>
              <textarea
                id="new-shot-prompt"
                className="textarea"
                rows={2}
                required
                autoFocus
                placeholder="예: 비 오는 유리창 너머로 멀어지는 실루엣을 천천히 따라가는 미디엄 샷"
                value={newPromptKo}
                onChange={(e) => setNewPromptKo(e.target.value)}
              />
            </div>
            <div className="field">
              <label className="field-label" htmlFor="new-shot-dialogue">대사 (선택)</label>
              <input
                id="new-shot-dialogue"
                className="input"
                type="text"
                placeholder="예: 다음 열차는 오지 않습니다."
                value={newDialogue}
                onChange={(e) => setNewDialogue(e.target.value)}
              />
            </div>
            <div className="form-row-2">
              <div className="field">
                <label className="field-label" htmlFor="new-shot-speaker">화자</label>
                <select
                  id="new-shot-speaker"
                  className="select"
                  value={newSpeakerId}
                  onChange={(e) => setNewSpeakerId(e.target.value)}
                >
                  <option value="">(화자 없음 / 해설)</option>
                  {project.characters.map((c) => (
                    <option key={c.id} value={c.id}>{c.name} ({c.role})</option>
                  ))}
                </select>
              </div>
              <div className="field">
                <label className="field-label" htmlFor="new-shot-camera">카메라 모션</label>
                <select
                  id="new-shot-camera"
                  className="select"
                  value={newCamera}
                  onChange={(e) => setNewCamera(e.target.value as CameraMotion)}
                >
                  {presets.camera_motions.map((cm) => (
                    <option key={cm.id} value={cm.id}>{cm.label}</option>
                  ))}
                </select>
              </div>
            </div>
          </div>
          <div className="dialog-footer">
            <button type="button" className="btn btn-secondary" onClick={() => setAddingScene(null)} disabled={addingBusy}>
              취소
            </button>
            <button type="submit" className="btn btn-primary" id="add-shot-submit-btn" disabled={addingBusy}>
              <Plus size={14} />
              {addingBusy ? '생성 및 합본 중...' : '샷 추가 후 자동 재합성'}
            </button>
          </div>
        </form>
      </dialog>
    </div>
  )
}
