import { useRef, useState } from 'react'
import { RefreshCw, Upload } from 'lucide-react'
import { api, mediaUrl } from '../api'
import type { PresetsData, ProjectDetail } from '../types'

interface BiblePanelProps {
  project: ProjectDetail
  presets: PresetsData
  onRefresh: () => void
}

export function BiblePanel({ project, presets, onRefresh }: BiblePanelProps) {
  const [busyId, setBusyId] = useState<string | null>(null)
  const fileRefs = useRef<Record<string, HTMLInputElement | null>>({})

  const handleVoiceChange = async (charId: string, voiceId: string) => {
    setBusyId(charId)
    try {
      await api.updateCharacter(project.id, charId, { voice_id: voiceId })
      onRefresh()
    } finally {
      setBusyId(null)
    }
  }

  const handleRegenChar = async (charId: string) => {
    setBusyId(charId)
    try {
      await api.regenerateCharacter(project.id, charId)
      onRefresh()
    } finally {
      setBusyId(null)
    }
  }

  const handleUploadChar = async (charId: string, file: File | undefined) => {
    if (!file) return
    setBusyId(charId)
    try {
      await api.uploadCharacterRef(project.id, charId, file)
      onRefresh()
    } finally {
      setBusyId(null)
    }
  }

  const handleRegenLoc = async (locId: string) => {
    setBusyId(locId)
    try {
      await api.regenerateLocation(project.id, locId)
      onRefresh()
    } finally {
      setBusyId(null)
    }
  }

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 28 }}>
      <section>
        <h2 className="section-heading">캐릭터 레퍼런스 바이블 ({project.characters.length})</h2>
        <div className="bible-grid">
          {project.characters.map((ch) => (
            <article key={ch.id} className="bible-card">
              {ch.ref_image_path ? (
                <img
                  className="bible-img"
                  src={mediaUrl(project.id, ch.ref_image_path, ch.updated_at)}
                  alt={`${ch.name} 레퍼런스 시트`}
                />
              ) : (
                <div className="shot-thumb-placeholder">레퍼런스 시트 생성 중...</div>
              )}
              <div className="bible-body">
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                  <strong style={{ fontSize: '1.05rem', fontFamily: 'var(--font-serif)' }}>{ch.name}</strong>
                  <span className="badge amber">{ch.role}</span>
                </div>
                <p style={{ fontSize: '0.84rem', color: 'var(--text-secondary)' }}>{ch.bio_ko}</p>
                <p className="mono" style={{ fontSize: '0.72rem', color: 'var(--text-muted)', lineHeight: 1.45 }}>
                  DNA: {ch.visual_dna_en}
                </p>

                <div className="field" style={{ marginTop: 4 }}>
                  <label className="field-label" htmlFor={`voice-${ch.id}`}>전담 한국어 성우(TTS)</label>
                  <select
                    id={`voice-${ch.id}`}
                    className="select"
                    value={ch.voice_id}
                    disabled={busyId === ch.id}
                    onChange={(e) => handleVoiceChange(ch.id, e.target.value)}
                  >
                    {presets.voices.map((v) => (
                      <option key={v.id} value={v.id}>{v.label}</option>
                    ))}
                  </select>
                </div>

                <div style={{ display: 'flex', gap: 8, marginTop: 4 }}>
                  <button
                    type="button"
                    className="btn btn-secondary btn-sm"
                    disabled={busyId === ch.id}
                    onClick={() => handleRegenChar(ch.id)}
                  >
                    <RefreshCw size={13} />
                    시트 재생성
                  </button>
                  <input
                    ref={(el) => {
                      fileRefs.current[ch.id] = el
                    }}
                    type="file"
                    accept="image/png,image/jpeg,image/webp"
                    style={{ display: 'none' }}
                    onChange={(e) => handleUploadChar(ch.id, e.target.files?.[0])}
                  />
                  <button
                    type="button"
                    className="btn btn-secondary btn-sm"
                    disabled={busyId === ch.id}
                    onClick={() => fileRefs.current[ch.id]?.click()}
                  >
                    <Upload size={13} />
                    이미지 교체
                  </button>
                </div>
              </div>
            </article>
          ))}
        </div>
      </section>

      <section>
        <h2 className="section-heading">로케이션 컨셉 플레이트 ({project.locations.length})</h2>
        <div className="bible-grid">
          {project.locations.map((loc) => (
            <article key={loc.id} className="bible-card">
              {loc.ref_image_path ? (
                <img
                  className="bible-img"
                  src={mediaUrl(project.id, loc.ref_image_path, loc.updated_at)}
                  alt={`${loc.name} 로케이션 플레이트`}
                />
              ) : (
                <div className="shot-thumb-placeholder">배경 플레이트 생성 중...</div>
              )}
              <div className="bible-body">
                <strong style={{ fontSize: '1.02rem', fontFamily: 'var(--font-serif)' }}>{loc.name}</strong>
                <p style={{ fontSize: '0.84rem', color: 'var(--text-secondary)' }}>{loc.description_ko}</p>
                <p className="mono" style={{ fontSize: '0.72rem', color: 'var(--text-muted)' }}>
                  DNA: {loc.visual_dna_en}
                </p>
                <div style={{ marginTop: 4 }}>
                  <button
                    type="button"
                    className="btn btn-secondary btn-sm"
                    disabled={busyId === loc.id}
                    onClick={() => handleRegenLoc(loc.id)}
                  >
                    <RefreshCw size={13} />
                    배경 재생성
                  </button>
                </div>
              </div>
            </article>
          ))}
        </div>
      </section>
    </div>
  )
}
