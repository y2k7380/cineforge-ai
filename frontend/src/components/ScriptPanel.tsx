import { useEffect, useState } from 'react'
import { Copy, Check, Download, Edit3 } from 'lucide-react'
import { api } from '../api'
import type { ProjectDetail, ProjectScriptData, ShotItem } from '../types'

interface ScriptPanelProps {
  project: ProjectDetail
  onEditShot: (shot: ShotItem) => void
}

export function ScriptPanel({ project, onEditShot }: ScriptPanelProps) {
  const [script, setScript] = useState<ProjectScriptData | null>(null)
  const [loading, setLoading] = useState(true)
  const [copied, setCopied] = useState(false)

  useEffect(() => {
    let active = true
    setLoading(true)
    api
      .getProjectScript(project.id)
      .then((res) => {
        if (active) setScript(res)
      })
      .catch(() => {
        if (active) setScript(null)
      })
      .finally(() => {
        if (active) setLoading(false)
      })
    return () => {
      active = false
    }
  }, [project.id, project.updated_at])

  const shotById = new Map<string, ShotItem>()
  for (const ch of project.chapters) {
    for (const sc of ch.scenes) {
      for (const sh of sc.shots) {
        shotById.set(sh.id, sh)
      }
    }
  }

  const handleCopy = async () => {
    if (!script) return
    try {
      await navigator.clipboard.writeText(script.plain_text)
      setCopied(true)
      window.setTimeout(() => setCopied(false), 1800)
    } catch {
      // clipboard blocked fallback
    }
  }

  const handleDownload = () => {
    if (!script) return
    const blob = new Blob([script.plain_text], { type: 'text/plain;charset=utf-8' })
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = `${project.title}_대본.txt`
    document.body.appendChild(a)
    a.click()
    a.remove()
    URL.revokeObjectURL(url)
  }

  if (loading) {
    return (
      <div className="panel" style={{ alignItems: 'center', color: 'var(--text-muted)' }}>
        대본을 불러오는 중입니다...
      </div>
    )
  }

  if (!script || script.scenes.length === 0) {
    return (
      <div className="panel" style={{ alignItems: 'center', color: 'var(--text-muted)' }}>
        아직 생성된 대본이 없습니다. 제작 파이프라인이 대본·샷 분해 단계를 마치면 자동으로 표시됩니다.
      </div>
    )
  }

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 18 }}>
      <div className="toolbar-row">
        <span style={{ fontSize: '0.84rem', color: 'var(--text-secondary)' }}>
          대사 줄을 클릭하면 해당 샷을 즉시 수정·재생성할 수 있습니다.
        </span>
        <div style={{ display: 'flex', gap: 8 }}>
          <button type="button" className="btn btn-secondary btn-sm" onClick={handleCopy} id="script-copy-btn">
            {copied ? <Check size={14} /> : <Copy size={14} />}
            {copied ? '복사됨' : '대본 전체 복사'}
          </button>
          <button type="button" className="btn btn-primary btn-sm" onClick={handleDownload} id="script-download-btn">
            <Download size={14} />
            대본 .txt 다운로드
          </button>
        </div>
      </div>

      <article className="script-page">
        <header className="script-title-header">
          <h2 style={{ fontFamily: 'var(--font-serif)', fontSize: '1.5rem' }}>{script.title}</h2>
          <p style={{ color: 'var(--text-secondary)', fontSize: '0.9rem' }}>{script.logline}</p>
          <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8, marginTop: 6 }}>
            {script.characters.map((c) => (
              <span key={c.id} className="badge">
                {c.name} · {c.role}
              </span>
            ))}
          </div>
        </header>

        {script.scenes.map((sc) => (
          <section key={sc.scene_id} className="script-scene-card">
            <div className="script-scene-heading">
              <strong style={{ fontFamily: 'var(--font-serif)', fontSize: '1.02rem' }}>
                S#{String(sc.scene_idx).padStart(2, '0')}. {sc.title}
              </strong>
              <span className="mono" style={{ fontSize: '0.74rem', color: 'var(--text-muted)' }}>
                {sc.chapter_title} · {sc.time_of_day} / {sc.mood}
              </span>
            </div>

            <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
              {sc.shots.map((entry) => {
                const rawShot = shotById.get(entry.id)
                return (
                  <button
                    key={entry.id}
                    type="button"
                    className="script-line"
                    onClick={() => rawShot && onEditShot(rawShot)}
                  >
                    <div className="script-line-meta">
                      <span className="mono" style={{ color: 'var(--accent)', fontWeight: 600 }}>
                        {entry.code} (v{entry.version})
                      </span>
                      <span className="mono" style={{ color: 'var(--text-muted)' }}>
                        {entry.shot_type} · {entry.camera_motion} · {entry.duration_sec.toFixed(1)}s
                      </span>
                      <span className="script-edit-hint">
                        <Edit3 size={12} /> 수정
                      </span>
                    </div>
                    <p className="script-action">{entry.prompt_ko}</p>
                    {entry.dialogue_text && (
                      <p className="script-dialogue">
                        <strong>{entry.speaker_name}:</strong> {entry.dialogue_text}
                      </p>
                    )}
                  </button>
                )
              })}
            </div>
          </section>
        ))}
      </article>
    </div>
  )
}
