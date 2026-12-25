import { useEffect, useRef, useState } from 'react'
import { Dices, RefreshCw, X } from 'lucide-react'
import { api, mediaUrl } from '../api'
import type { CameraMotion, PresetsData, ProjectDetail, QualityTier, ShotItem } from '../types'

interface ShotEditModalProps {
  project: ProjectDetail
  shot: ShotItem | null
  presets: PresetsData
  onClose: () => void
  onSaved: () => void
}

export function ShotEditModal({ project, shot, presets, onClose, onSaved }: ShotEditModalProps) {
  const dialogRef = useRef<HTMLDialogElement | null>(null)
  const [promptKo, setPromptKo] = useState('')
  const [promptEn, setPromptEn] = useState('')
  const [dialogue, setDialogue] = useState('')
  const [speakerId, setSpeakerId] = useState('')
  const [cameraMotion, setCameraMotion] = useState<CameraMotion>('zoom_in')
  const [seed, setSeed] = useState(1)
  const [renderTier, setRenderTier] = useState<QualityTier>('animatic')
  const [chainPrev, setChainPrev] = useState(false)
  const [autoTranslate, setAutoTranslate] = useState(true)
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState('')

  useEffect(() => {
    const dlg = dialogRef.current
    if (!dlg) return
    if (shot) {
      setPromptKo(shot.prompt_ko)
      setPromptEn(shot.prompt_en)
      setDialogue(shot.dialogue_text)
      setSpeakerId(shot.speaker_character_id || '')
      setCameraMotion(shot.camera_motion)
      setSeed(shot.seed)
      setRenderTier(shot.render_tier)
      setChainPrev(shot.chain_from_prev_frame)
      setAutoTranslate(true)
      setError('')
      if (!dlg.open) dlg.showModal()
    } else if (dlg.open) {
      dlg.close()
    }
  }, [shot])

  // Light-dismiss fallback when <dialog closedby> is unsupported
  useEffect(() => {
    const dlg = dialogRef.current
    if (!dlg || 'closedBy' in HTMLDialogElement.prototype) return
    let pressedOutside = false
    const outside = (e: PointerEvent) => {
      const r = dlg.getBoundingClientRect()
      return e.clientX < r.left || e.clientX > r.right || e.clientY < r.top || e.clientY > r.bottom
    }
    const onDown = (e: PointerEvent) => {
      pressedOutside = outside(e)
    }
    const onUp = (e: PointerEvent) => {
      if (pressedOutside && outside(e)) dlg.close()
    }
    dlg.addEventListener('pointerdown', onDown)
    dlg.addEventListener('pointerup', onUp)
    return () => {
      dlg.removeEventListener('pointerdown', onDown)
      dlg.removeEventListener('pointerup', onUp)
    }
  }, [])

  const handleClose = () => {
    const dlg = dialogRef.current
    if (dlg) dlg.returnValue = ''
    onClose()
  }

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!shot) return
    setSaving(true)
    setError('')
    try {
      const payload: Record<string, unknown> = {
        prompt_ko: promptKo,
        dialogue_text: dialogue,
        speaker_character_id: speakerId || null,
        camera_motion: cameraMotion,
        seed: Number(seed) || 1,
        render_tier: renderTier,
        chain_from_prev_frame: chainPrev,
        auto_translate_prompt: autoTranslate,
      }
      if (!autoTranslate || promptEn !== shot.prompt_en) {
        payload.prompt_en = promptEn
      }
      await api.regenerateShot(project.id, shot.id, payload)
      onSaved()
      handleClose()
    } catch (err) {
      setError(err instanceof Error ? err.message : '샷 재생성에 실패했습니다.')
    } finally {
      setSaving(false)
    }
  }

  return (
    <dialog
      ref={dialogRef}
      className="cf-dialog"
      id="shot-edit-dialog"
      aria-labelledby="shot-edit-title"
      {...({ closedby: 'any' } as Record<string, string>)}
      onClose={handleClose}
    >
      <div className="dialog-header">
        <h1 id="shot-edit-title">
          {shot ? `샷 #${String(shot.global_idx).padStart(2, '0')} 외과적 수정 · 재생성 (v${shot.version})` : '샷 수정'}
        </h1>
        <button type="button" className="btn btn-ghost btn-sm" onClick={handleClose} aria-label="닫기">
          <X size={18} />
        </button>
      </div>

      {shot && (
        <form onSubmit={handleSubmit}>
          <div className="dialog-body">
            {shot.keyframe_path && (
              <img
                src={mediaUrl(project.id, shot.keyframe_path, `${shot.version}_${shot.updated_at}`)}
                alt="현재 샷 미리보기"
                style={{ width: '100%', maxHeight: 210, objectFit: 'cover', borderRadius: 'var(--radius-sm)', background: '#000' }}
              />
            )}

            <div className="field">
              <label className="field-label" htmlFor="shot-prompt-ko">화면 연출 설명 (한국어)</label>
              <textarea
                id="shot-prompt-ko"
                className="textarea"
                rows={2}
                value={promptKo}
                onChange={(e) => setPromptKo(e.target.value)}
                autoFocus
              />
            </div>

            <label style={{ display: 'inline-flex', alignItems: 'center', gap: 8, fontSize: '0.82rem', color: 'var(--text-secondary)', cursor: 'pointer' }}>
              <input
                type="checkbox"
                checked={autoTranslate}
                onChange={(e) => setAutoTranslate(e.target.checked)}
              />
              저장 시 한국어 연출 설명을 영문 이미지·영상 프롬프트로 자동 최적화
            </label>

            <div className="field">
              <label className="field-label" htmlFor="shot-prompt-en">영문 비주얼 프롬프트 (ComfyUI Flux/Wan 직접 입력)</label>
              <textarea
                id="shot-prompt-en"
                className="textarea mono"
                rows={2}
                style={{ fontSize: '0.78rem' }}
                value={promptEn}
                onChange={(e) => {
                  setPromptEn(e.target.value)
                  setAutoTranslate(false)
                }}
              />
            </div>

            <div className="form-row-2">
              <div className="field">
                <label className="field-label" htmlFor="shot-speaker">화자 (음성 매핑)</label>
                <select
                  id="shot-speaker"
                  className="select"
                  value={speakerId}
                  onChange={(e) => setSpeakerId(e.target.value)}
                >
                  <option value="">(화자 없음 / 해설)</option>
                  {project.characters.map((c) => (
                    <option key={c.id} value={c.id}>{c.name} ({c.role})</option>
                  ))}
                </select>
              </div>

              <div className="field">
                <label className="field-label" htmlFor="shot-camera">카메라 모션</label>
                <select
                  id="shot-camera"
                  className="select"
                  value={cameraMotion}
                  onChange={(e) => setCameraMotion(e.target.value as CameraMotion)}
                >
                  {presets.camera_motions.map((cm) => (
                    <option key={cm.id} value={cm.id}>{cm.label}</option>
                  ))}
                </select>
              </div>
            </div>

            <div className="field">
              <label className="field-label" htmlFor="shot-dialogue">대사 (한국어 TTS & 자막)</label>
              <input
                id="shot-dialogue"
                className="input"
                type="text"
                value={dialogue}
                onChange={(e) => setDialogue(e.target.value)}
              />
            </div>

            <div className="form-row-2">
              <div className="field">
                <label className="field-label" htmlFor="shot-tier">렌더 품질 티어</label>
                <select
                  id="shot-tier"
                  className="select"
                  value={renderTier}
                  onChange={(e) => setRenderTier(e.target.value as QualityTier)}
                >
                  <option value="animatic">애니매틱 프리뷰</option>
                  <option value="full_video">풀 AI 비디오 (I2V)</option>
                </select>
              </div>

              <div className="field">
                <label className="field-label" htmlFor="shot-seed">
                  <span>시드 (Seed)</span>
                  <button
                    type="button"
                    className="btn btn-ghost btn-sm"
                    style={{ padding: '2px 6px' }}
                    onClick={() => setSeed(Math.floor(Math.random() * 999999) + 1)}
                  >
                    <Dices size={12} /> 랜덤
                  </button>
                </label>
                <input
                  id="shot-seed"
                  className="input mono"
                  type="number"
                  value={seed}
                  onChange={(e) => setSeed(Number(e.target.value))}
                />
              </div>
            </div>

            <label style={{ display: 'inline-flex', alignItems: 'center', gap: 8, fontSize: '0.84rem', color: 'var(--text-secondary)', cursor: 'pointer' }}>
              <input
                type="checkbox"
                checked={chainPrev}
                onChange={(e) => setChainPrev(e.target.checked)}
              />
              직전 샷의 마지막 프레임을 이어받아 생성 (장면 연속성 체이닝)
            </label>

            {error && <div className="status-callout err">{error}</div>}
          </div>

          <div className="dialog-footer">
            <button type="button" className="btn btn-secondary" onClick={handleClose} disabled={saving}>
              취소
            </button>
            <button type="submit" className="btn btn-primary" id="shot-regen-submit-btn" disabled={saving}>
              <RefreshCw size={14} />
              {saving ? '재생성 및 합본 중...' : '저장 후 이 샷만 재생성'}
            </button>
          </div>
        </form>
      )}
    </dialog>
  )
}
