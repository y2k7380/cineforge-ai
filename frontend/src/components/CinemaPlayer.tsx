import { useMemo, useRef, useState } from 'react'
import { Download, Film, Sparkles, Edit3 } from 'lucide-react'
import { mediaUrl } from '../api'
import type { ProjectDetail, ShotItem } from '../types'

interface CinemaPlayerProps {
  project: ProjectDetail
  onEditShot: (shot: ShotItem) => void
  onUpgradeAll: () => void
}

function formatSec(sec: number): string {
  const m = Math.floor(sec / 60)
  const s = Math.floor(sec % 60)
  return `${String(m).padStart(2, '0')}:${String(s).padStart(2, '0')}`
}

export function CinemaPlayer({ project, onEditShot, onUpgradeAll }: CinemaPlayerProps) {
  const videoRef = useRef<HTMLVideoElement | null>(null)
  const [selectedSource, setSelectedSource] = useState<string>('master')
  const [activeShotId, setActiveShotId] = useState<string | null>(null)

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
    const items: { shot: ShotItem; startSec: number; sceneTitle: string }[] = []
    let cursor = 0
    for (const ch of targetChapters) {
      for (const sc of ch.scenes) {
        for (const sh of sc.shots) {
          items.push({ shot: sh, startSec: cursor, sceneTitle: sc.title })
          cursor += sh.duration_sec || 5
        }
      }
    }
    return items
  }, [project.chapters, selectedSource, selectedChapter])

  const jumpToShot = (shot: ShotItem, startSec: number) => {
    setActiveShotId(shot.id)
    if (videoRef.current) {
      videoRef.current.currentTime = startSec
      videoRef.current.play().catch(() => {})
    }
  }

  const handleEditCurrentShot = () => {
    if (activeShotId) {
      const m = markers.find((x) => x.shot.id === activeShotId)
      if (m) {
        onEditShot(m.shot)
        return
      }
    }
    const t = videoRef.current?.currentTime ?? 0
    const found =
      [...markers].reverse().find((m) => t >= m.startSec - 0.1) || markers[0]
    if (found) onEditShot(found.shot)
  }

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

          <div className="screen-bar">
            <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
              <span className="badge amber">
                {selectedSource === 'master' ? '전체 마스터 합본' : `제 ${selectedChapter?.idx}장`}
              </span>
              {videoRel && (
                <button type="button" className="btn btn-secondary btn-sm" onClick={handleEditCurrentShot}>
                  <Edit3 size={13} />
                  현재 재생 샷 수정·재생성
                </button>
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
              {markers.map(({ shot, startSec }) => (
                <button
                  key={shot.id}
                  type="button"
                  className={`marker-btn ${activeShotId === shot.id ? 'active' : ''}`}
                  onClick={() => jumpToShot(shot, startSec)}
                >
                  <span className="mono" style={{ fontSize: '0.72rem', color: 'var(--accent)' }}>
                    {formatSec(startSec)} · #{String(shot.global_idx).padStart(2, '0')}
                  </span>
                  <span style={{ fontSize: '0.75rem', color: 'var(--text-secondary)', whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis', maxWidth: 150 }}>
                    {shot.dialogue_text || shot.prompt_ko}
                  </span>
                </button>
              ))}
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
