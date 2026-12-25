import { useCallback, useEffect, useState } from 'react'
import { Film, LayoutGrid, Users, Trash2 } from 'lucide-react'
import { api } from './api'
import { TopNav } from './components/TopNav'
import { CreateMovieView } from './components/CreateMovieView'
import { PipelineProgress } from './components/PipelineProgress'
import { CinemaPlayer } from './components/CinemaPlayer'
import { ShotGridEditor } from './components/ShotGridEditor'
import { BiblePanel } from './components/BiblePanel'
import { ShotEditModal } from './components/ShotEditModal'
import { SettingsModal } from './components/SettingsModal'
import type { AppSettings, PresetsData, ProjectDetail, ProjectSummary, ShotItem } from './types'

type WorkspaceTab = 'player' | 'storyboard' | 'bible'

export default function App() {
  const [presets, setPresets] = useState<PresetsData | null>(null)
  const [settings, setSettings] = useState<AppSettings | null>(null)
  const [projects, setProjects] = useState<ProjectSummary[]>([])
  const [activeProject, setActiveProject] = useState<ProjectDetail | null>(null)
  const [view, setView] = useState<'create' | 'workspace'>('create')
  const [wsTab, setWsTab] = useState<WorkspaceTab>('player')
  const [editingShot, setEditingShot] = useState<ShotItem | null>(null)
  const [settingsOpen, setSettingsOpen] = useState(false)
  const [toast, setToast] = useState<string | null>(null)

  const showToast = useCallback((msg: string) => {
    setToast(msg)
    window.setTimeout(() => setToast((cur) => (cur === msg ? null : cur)), 3200)
  }, [])

  const loadProjects = useCallback(async () => {
    const res = await api.listProjects()
    setProjects(res.projects)
  }, [])

  const openProject = useCallback(async (id: string) => {
    const detail = await api.getProject(id)
    setActiveProject(detail)
    setView('workspace')
    await loadProjects()
  }, [loadProjects])

  const refreshActive = useCallback(async () => {
    if (!activeProject) return
    const detail = await api.getProject(activeProject.id)
    setActiveProject(detail)
    await loadProjects()
  }, [activeProject, loadProjects])

  useEffect(() => {
    Promise.all([api.presets(), api.getSettings(), api.listProjects()])
      .then(([p, s, pr]) => {
        setPresets(p)
        setSettings(s)
        setProjects(pr.projects)
      })
      .catch((err) => showToast(`초기 로드 오류: ${String(err)}`))
  }, [showToast])

  // Real-time SSE subscription for the active project
  useEffect(() => {
    if (!activeProject?.id) return
    const pid = activeProject.id
    const es = new EventSource(`/api/projects/${encodeURIComponent(pid)}/events`)
    let refreshTimer: number | null = null
    const scheduleRefresh = () => {
      if (refreshTimer) return
      refreshTimer = window.setTimeout(() => {
        refreshTimer = null
        api.getProject(pid).then((d) => setActiveProject(d)).catch(() => {})
        api.listProjects().then((r) => setProjects(r.projects)).catch(() => {})
      }, 350)
    }
    es.onmessage = (ev) => {
      try {
        const msg = JSON.parse(ev.data) as { type: string; data?: Record<string, unknown> }
        if (msg.type === 'refresh' || msg.type === 'status' || msg.type === 'log') {
          scheduleRefresh()
        } else if (msg.type === 'chapter_ready') {
          showToast(`챕터 ${String(msg.data?.idx ?? '')} 미리보기 MP4 완성! 지금 재생할 수 있습니다.`)
          scheduleRefresh()
        } else if (msg.type === 'project_completed') {
          showToast('영화 마스터 MP4와 자막(SRT/WebVTT) 생성이 완료되었습니다!')
          scheduleRefresh()
        }
      } catch {
        // ignore keepalive parse errors
      }
    }
    return () => {
      if (refreshTimer) window.clearTimeout(refreshTimer)
      es.close()
    }
  }, [activeProject?.id, showToast])

  const handleDeleteActive = async () => {
    if (!activeProject) return
    await api.deleteProject(activeProject.id)
    setActiveProject(null)
    setView('create')
    await loadProjects()
    showToast('프로젝트가 삭제되었습니다.')
  }

  const executionMode = settings?.execution_mode || 'simulator'

  if (!presets || !settings) {
    return (
      <div className="app-shell" style={{ alignItems: 'center', justifyContent: 'center', color: 'var(--text-secondary)' }}>
        CineForge AI 스튜디오 불러오는 중...
      </div>
    )
  }

  return (
    <div className="app-shell">
      <TopNav
        projects={projects}
        activeProjectId={view === 'workspace' ? activeProject?.id ?? null : null}
        executionMode={executionMode}
        onSelectProject={(id) => openProject(id)}
        onNewMovie={() => setView('create')}
        onOpenSettings={() => setSettingsOpen(true)}
      />

      <main className="main-container">
        {view === 'create' || !activeProject ? (
          <CreateMovieView
            presets={presets}
            executionMode={executionMode}
            onCreated={async (id) => {
              setWsTab('player')
              await openProject(id)
              showToast('원클릭 자동 제작 파이프라인이 시작되었습니다.')
            }}
          />
        ) : (
          <div className="workspace">
            <div className="project-banner">
              <div className="project-title-block">
                <h1>{activeProject.title}</h1>
                <div className="project-meta-row">
                  <span className={`badge ${activeProject.status === 'completed' ? 'done' : activeProject.status === 'running' ? 'running' : activeProject.status === 'failed' ? 'failed' : ''}`}>
                    {activeProject.status === 'completed'
                      ? '완성'
                      : activeProject.status === 'running'
                      ? '자동 생성 중'
                      : activeProject.status === 'paused'
                      ? '일시정지'
                      : activeProject.status === 'failed'
                      ? '오류'
                      : activeProject.status}
                  </span>
                  <span className="badge amber">
                    {activeProject.quality_tier === 'full_video' ? '풀 AI 비디오' : '애니매틱 프리뷰'}
                  </span>
                  <span>{activeProject.aspect_ratio}</span>
                  <span>·</span>
                  <span>{activeProject.style_preset}</span>
                  <span>·</span>
                  <span>{activeProject.stats.chapters}챕터 / {activeProject.stats.shots}샷</span>
                </div>
                <p style={{ fontSize: '0.88rem', color: 'var(--text-secondary)', maxWidth: '80ch', marginTop: 2 }}>
                  {activeProject.logline}
                </p>
              </div>

              <button type="button" className="btn btn-ghost btn-sm" onClick={handleDeleteActive} title="프로젝트 삭제">
                <Trash2 size={14} /> 삭제
              </button>
            </div>

            <PipelineProgress
              project={activeProject}
              onPause={() => api.pauseProject(activeProject.id).then(refreshActive)}
              onResume={() => api.resumeProject(activeProject.id).then(refreshActive)}
              onCancel={() => api.cancelProject(activeProject.id).then(refreshActive)}
              onRetryFallbacks={() =>
                api.retryFallbacks(activeProject.id).then(() => {
                  showToast('폴백 샷 재시도를 시작했습니다.')
                  refreshActive()
                })
              }
            />

            <div className="ws-tabs" role="tablist" aria-label="스튜디오 작업 탭">
              <button
                type="button"
                role="tab"
                id="tab-player"
                aria-selected={wsTab === 'player'}
                className={`ws-tab ${wsTab === 'player' ? 'active' : ''}`}
                onClick={() => setWsTab('player')}
              >
                <Film size={15} /> 상영관
              </button>
              <button
                type="button"
                role="tab"
                id="tab-storyboard"
                aria-selected={wsTab === 'storyboard'}
                className={`ws-tab ${wsTab === 'storyboard' ? 'active' : ''}`}
                onClick={() => setWsTab('storyboard')}
              >
                <LayoutGrid size={15} /> 스토리보드 · 샷 편집 ({activeProject.stats.shots})
              </button>
              <button
                type="button"
                role="tab"
                id="tab-bible"
                aria-selected={wsTab === 'bible'}
                className={`ws-tab ${wsTab === 'bible' ? 'active' : ''}`}
                onClick={() => setWsTab('bible')}
              >
                <Users size={15} /> 캐릭터 · 장소 바이블 ({activeProject.characters.length + activeProject.locations.length})
              </button>
            </div>

            {wsTab === 'player' && (
              <CinemaPlayer
                project={activeProject}
                onEditShot={(sh) => setEditingShot(sh)}
                onUpgradeAll={() =>
                  api.upgradeTier(activeProject.id, {}).then((res) => {
                    showToast(`${res.upgraded_count}개 샷을 풀 AI 비디오로 업그레이드합니다.`)
                    refreshActive()
                  })
                }
              />
            )}

            {wsTab === 'storyboard' && (
              <ShotGridEditor
                project={activeProject}
                onEditShot={(sh) => setEditingShot(sh)}
                onUpgradeScene={(sceneId) =>
                  api.upgradeTier(activeProject.id, { scene_id: sceneId }).then((res) => {
                    showToast(`해당 씬의 ${res.upgraded_count}개 샷을 풀 AI 비디오로 업그레이드합니다.`)
                    refreshActive()
                  })
                }
              />
            )}

            {wsTab === 'bible' && (
              <BiblePanel project={activeProject} presets={presets} onRefresh={refreshActive} />
            )}
          </div>
        )}
      </main>

      {activeProject && (
        <ShotEditModal
          project={activeProject}
          shot={editingShot}
          presets={presets}
          onClose={() => setEditingShot(null)}
          onSaved={() => {
            showToast('샷 재생성 및 마스터 MP4 증분 재합성이 완료되었습니다.')
            refreshActive()
          }}
        />
      )}

      <SettingsModal
        open={settingsOpen}
        presets={presets}
        settings={settings}
        onClose={() => setSettingsOpen(false)}
        onSaved={(next) => {
          setSettings(next)
          showToast('엔진 설정이 저장되었습니다.')
        }}
      />

      {toast && (
        <div
          role="status"
          aria-live="polite"
          style={{
            position: 'fixed',
            bottom: 22,
            right: 22,
            padding: '11px 16px',
            borderRadius: 'var(--radius-md)',
            background: 'var(--bg-surface-3)',
            border: '1px solid rgba(224, 154, 67, 0.45)',
            color: 'var(--text-primary)',
            boxShadow: 'var(--shadow-soft)',
            fontSize: '0.86rem',
            zIndex: 50,
            maxWidth: 380,
          }}
        >
          {toast}
        </div>
      )}
    </div>
  )
}
