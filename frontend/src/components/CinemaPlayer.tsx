import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { Download, Film, Sparkles, Edit3, RefreshCw } from 'lucide-react'
import { mediaUrl } from '../api'
import type { ProjectDetail, ShotItem } from '../types'

interface CinemaPlayerProps {
  project: ProjectDetail
  onEditShot: (shot: ShotItem) => void
  onRerollShot: (shot: ShotItem) => Promise<void>
  onUpgradeAll: () => void
}

function formatSec(sec: number): string {
  const m = Math.floor(sec / 60)
  const s = Math.floor(sec % 60)
  return `${String(m).padStart(2, '0')}:${String(s).padStart(2, '0')}`
}

export function CinemaPlayer({ project, onEditShot, onRerollShot, onUpgradeAll }: CinemaPlayerProps) {
  const videoRef = useRef<HTMLVideoElement | null>(null)
  const markerRefs = useRef<Record<string, HTMLButtonElement | null>>({})
  const [selectedSource, setSelectedSource] = useState<string>('master')
  const [activeShotId, setActiveShotId] = useState<string | null>(null)
  const [rerolling, setRerolling] = useState(false)

  const charMap = useMemo(() => new Map(project.characters.map((c) => [c.id, c])), [project.characters])
  const selectedChapter = project.chapters.find((c) => c.id === selectedSource)
  const videoRel =
    selectedSource === 'master' ? project.master_video_path : selectedChapter?.video_path ?? null
  const vttRel =
    selectedSource === 'master' ? project.master_vtt_path : selectedChapter?.vtt_path ?? null
  const srtRel =
    selectedSource === 'master' ? project.master_srt_path : selectedChapter?.srt_path ?? null

  const cacheBust = `${project.updated_at}_${selectedChapter?.updated_at || ''}`

  const markers = useMemo(() => {
    const targetChapters = selectedSource === 'master' ? project.chapters : selectedChapter ? [selectedChapter] : []
    const items: { shot: ShotItem; startSec: number; endSec: number; code: string }[] = []
    let cursor = 0
    for (const ch of targetChapters) {
      for (const sc of ch.scenes) {
        for (const sh of sc.shots) {
          const dur = sh.duration_sec || 5
          items.push({
            shot: sh,
            startSec: cursor,
            endSec: cursor + dur,
            code: `S${String(sc.idx).padStart(2, '0')}-SH${String(sh.idx).padStart(2, '0')}`,
          })
          cursor += dur
        }
      }
    }
    return items
  }, [project.chapters, selectedSource, selectedChapter])

  const currentMarker = useMemo(() => {
    if (activeShotId) {
      const m = markers.find((x) => x.shot.id === activeShotId)
      if (m) return m
    }
    return markers[0] || null
  }, [activeShotId, markers])

  const jumpToShot = useCallback((shot: ShotItem, startSec: number) => {
    setActiveShotId(shot.id)
    if (videoRef.current) {
      videoRef.current.currentTime = startSec
      videoRef.current.play().catch(() => {})
    }
    markerRefs.current[shot.id]?.scrollIntoView({ behavior: 'smooth', inline: 'center', block: 'nearest' })
  }, [])

  const handleTimeUpdate = () => {
    const t = videoRef.current?.currentTime ?? 0
    const found = markers.find((m) => t >= m.startSec - 0.05 && t < m.endSec) || markers[markers.length - 1]
    if (found && found.shot.id !== activeShotId) {
      setActiveShotId(found.shot.id)
    }
  }

  // Keyboard shortcuts: Space play/pause, Left/Right shot jump, E edit active shot
  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if (document.querySelector('dialog[open]')) return
      const tag = (e.target as HTMLElement | null)?.tagName
      if (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT' || tag === 'BUTTON') return

      if (e.code === 'Space' && videoRef.current) {
        e.preventDefault()
        if (videoRef.current.paused) videoRef.current.play().catch(() => {})
        else videoRef.current.pause()
      } else if ((e.key === 'ArrowRight' || e.key === 'ArrowLeft') && markers.length > 0) {
        e.preventDefault()
        const idx = markers.findIndex((m) => m.shot.id === currentMarker?.shot.id)
        const nextIdx =
          e.key === 'ArrowRight'
            ? Math.min(markers.length - 1, (idx < 0 ? 0 : idx) + 1)
            : Math.max(0, (idx < 0 ? 0 : idx) - 1)
        const target = markers[nextIdx]
        if (target) jumpToShot(target.shot, target.startSec)
      } else if ((e.key === 'e' || e.key === 'E') && currentMarker) {
        e.preventDefault()
        onEditShot(currentMarker.shot)
      }
    }
    window.addEventListener('keydown', onKeyDown)
    return () => window.removeEventListener('keydown', onKeyDown)
  }, [markers, currentMarker, jumpToShot, onEditShot])

  const handleQuickReroll = async () => {
    if (!currentMarker || rerolling) return
    setRerolling(true)
    try {
      await onRerollShot(currentMarker.shot)
    } finally {
      setRerolling(false)
    }
  }

  const speaker = currentMarker?.shot.speaker_character_id
    ? charMap.get(currentMarker.shot.speaker_character_id)
    : undefined

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 18 }}>
      {project.stats.animatic_shots > 0 && project.status === 'completed' && (
        <div className="upgrade-strip">
          <div>
            <strong style={{ color: 'var(--accent)', fontSize: '0.92rem' }}>
              애니매틱 프리뷰 {project.stats.animatic_shots}개 샷이 준비되었습니다
            </strong>
            <p style={{ fontSize: '0.82rem', color: 'var(--text-secondary)', marginTop: 2 }}>
              시나리오·캐릭터 시트·음성·BGM을 100% 재사용하고, 영상 트랙만 풀 AI 비디오(Wan I2V)로 승격할 수 있습니다.
            </p>
          </div>
          <button type="button" className="btn btn-primary btn-sm" onClick={onUpgradeAll}>
            <Sparkles size={14} />
            전체 풀 AI 비디오로 업그레이드
          </button>
        </div>
      )}

      <div className="player-layout">
        <div className="screen-frame">
          {videoRel ? (
            <video
              key={`${videoRel}_${cacheBust}`}
              ref={videoRef}
              controls
              playsInline
              preload="metadata"
              onTimeUpdate={handleTimeUpdate}
              src={mediaUrl(project.id, videoRel, cacheBust)}
              id="cinema-video-player"
            >
              {vttRel && (
                <track
                  label="한국어 자막"
                  kind="subtitles"
                  srcLang="ko"
                  src={mediaUrl(project.id, vttRel, cacheBust)}
                  default={!project.burn_subtitles}
                />
              )}
            </video>
          ) : (
            <div className="screen-empty">
              <Film size={34} />
              <strong>첫 번째 챕터 MP4가 완성되는 즉시 여기서 재생됩니다</strong>
              <span style={{ fontSize: '0.82rem' }}>나머지 챕터가 제작되는 동안에도 완성된 챕터를 미리 감상할 수 있습니다.</span>
            </div>
          )}

          {videoRel && currentMarker && (
            <div className="now-playing-bar" id="now-playing-bar">
              <div style={{ display: 'flex', alignItems: 'center', gap: 10, minWidth: 0, flex: 1 }}>
                <span className="badge amber mono">
                  {currentMarker.code} (v{currentMarker.shot.version})
                </span>
                <p className="now-playing-dialogue">
                  {speaker ? <strong style={{ color: 'var(--accent)' }}>{speaker.name}: </strong> : null}
                  {currentMarker.shot.dialogue_text || currentMarker.shot.prompt_ko}
                </p>
              </div>
              <div style={{ display: 'flex', alignItems: 'center', gap: 6, flexShrink: 0 }}>
                <button
                  type="button"
                  className="btn btn-secondary btn-sm"
                  id="player-reroll-shot-btn"
                  disabled={rerolling}
                  onClick={handleQuickReroll}
                >
                  <RefreshCw size={13} />
                  {rerolling ? '재촬영 중...' : '이 샷 바로 다시 찍기'}
                </button>
                <button
                  type="button"
                  className="btn btn-secondary btn-sm"
                  onClick={() => onEditShot(currentMarker.shot)}
                >
                  <Edit3 size={13} />
                  수정
                </button>
              </div>
            </div>
          )}

          <div className="screen-bar">
            <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
              <span className="badge">
                {selectedSource === 'master' ? '전체 마스터 합본' : `제 ${selectedChapter?.idx}장`}
              </span>
              {selectedSource === 'master' && project.master_video_path && (
                <span className="mono" style={{ fontSize: '0.76rem', color: 'var(--text-muted)' }}>
                  {markers.length}샷
                </span>
              )}
            </div>

            <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
              {videoRel && (
                <a
                  className="btn btn-secondary btn-sm"
                  href={mediaUrl(project.id, videoRel, cacheBust)}
                  download={`${project.title}_${selectedSource}.mp4`}
                  style={{ textDecoration: 'none' }}
                >
                  <Download size={13} />
                  MP4
                </a>
              )}
              {srtRel && (
                <a
                  className="btn btn-ghost btn-sm"
                  href={mediaUrl(project.id, srtRel, cacheBust)}
                  download={`${project.title}_${selectedSource}.srt`}
                  style={{ textDecoration: 'none' }}
                >
                  SRT
                </a>
              )}
              {vttRel && (
                <a
                  className="btn btn-ghost btn-sm"
                  href={mediaUrl(project.id, vttRel, cacheBust)}
                  download={`${project.title}_${selectedSource}.vtt`}
                  style={{ textDecoration: 'none' }}
                >
                  WebVTT
                </a>
              )}
            </div>
          </div>

          {markers.length > 0 && (
            <div className="timeline-markers scroller" aria-label="샷 타임코드 마커">
              {markers.map(({ shot, startSec, code }) => (
                <button
                  key={shot.id}
                  ref={(el) => {
                    markerRefs.current[shot.id] = el
                  }}
                  type="button"
                  className={`marker-btn ${currentMarker?.shot.id === shot.id ? 'active' : ''}`}
                  onClick={() => jumpToShot(shot, startSec)}
                >
                  <span className="mono" style={{ fontSize: '0.72rem', color: 'var(--accent)' }}>
                    {formatSec(startSec)} · {code}
                  </span>
                  <span style={{ fontSize: '0.75rem', color: 'var(--text-secondary)', whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis', maxWidth: 150 }}>
                    {shot.dialogue_text || shot.prompt_ko}
                  </span>
                </button>
              ))}
            </div>
          )}

          {videoRel && (
            <div className="shortcut-hints" aria-label="플레이어 단축키">
              <span><span className="kbd">Space</span> 재생/일시정지</span>
              <span><span className="kbd">←</span> / <span className="kbd">→</span> 이전·다음 샷</span>
              <span><span className="kbd">E</span> 현재 샷 수정</span>
            </div>
          )}
        </div>

        <aside className="chapter-sidebar">
          <h2 className="section-heading" style={{ marginBottom: 4, fontSize: '1rem' }}>상영 목록</h2>

          <button
            type="button"
            className={`chapter-item ${selectedSource === 'master' ? 'active' : ''}`}
            onClick={() => setSelectedSource('master')}
          >
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
              <strong style={{ fontSize: '0.88rem' }}>전체 영화 마스터</strong>
              <span className={`badge ${project.master_video_path ? 'done' : ''}`}>
                {project.master_video_path ? '재생 가능' : '대기'}
              </span>
            </div>
            <span style={{ fontSize: '0.76rem', color: 'var(--text-secondary)' }}>
              {project.stats.chapters}챕터 · {project.stats.completed_shots}/{project.stats.shots}샷
            </span>
          </button>

          {project.chapters.map((ch) => (
            <button
              key={ch.id}
              type="button"
              className={`chapter-item ${selectedSource === ch.id ? 'active' : ''}`}
              onClick={() => setSelectedSource(ch.id)}
            >
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 6 }}>
                <strong style={{ fontSize: '0.84rem', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                  {ch.title}
                </strong>
                <span className={`badge ${ch.video_path ? 'done' : ''}`}>
                  {ch.video_path ? `${Math.round(ch.duration_sec)}s` : '생성중'}
                </span>
              </div>
              <span style={{ fontSize: '0.74rem', color: 'var(--text-muted)' }}>
                {ch.scenes.length}씬 · {ch.scenes.reduce((acc, s) => acc + s.shots.length, 0)}샷
              </span>
            </button>
          ))}
        </aside>
      </div>
    </div>
  )
}
