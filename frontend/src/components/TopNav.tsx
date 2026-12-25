import { Clapperboard, Plus, Settings, Cpu, FlaskConical } from 'lucide-react'
import type { ProjectSummary } from '../types'

interface TopNavProps {
  projects: ProjectSummary[]
  activeProjectId: string | null
  executionMode: 'simulator' | 'live_gpu'
  onSelectProject: (id: string) => void
  onNewMovie: () => void
  onOpenSettings: () => void
}

export function TopNav({
  projects,
  activeProjectId,
  executionMode,
  onSelectProject,
  onNewMovie,
  onOpenSettings,
}: TopNavProps) {
  return (
    <header className="top-nav">
      <div className="brand-group">
        <button type="button" className="brand-btn" onClick={onNewMovie} id="nav-home-btn">
          <span className="brand-mark" aria-hidden="true">
            <Clapperboard size={16} />
          </span>
          <span>
            <span className="brand-wordmark">CineForge</span>{' '}
            <span className="brand-sub">AI Studio</span>
          </span>
        </button>

        {projects.length > 0 && (
          <select
            className="select"
            id="nav-project-select"
            aria-label="프로젝트 선택"
            style={{ width: 'auto', minWidth: '200px', maxWidth: '300px', padding: '6px 10px' }}
            value={activeProjectId ?? ''}
            onChange={(e) => {
              if (e.target.value) onSelectProject(e.target.value)
            }}
          >
            <option value="">프로젝트 선택...</option>
            {projects.map((p) => (
              <option key={p.id} value={p.id}>
                {p.title} ({p.completed_shots}/{p.shot_count || '?'})
              </option>
            ))}
          </select>
        )}
      </div>

      <div className="nav-controls">
        <span className={`mode-chip ${executionMode === 'live_gpu' ? 'live' : 'sim'}`}>
          {executionMode === 'live_gpu' ? (
            <>
              <Cpu size={13} />
              자체 GPU 연결 모드
            </>
          ) : (
            <>
              <FlaskConical size={13} />
              시뮬레이터 모드
            </>
          )}
        </span>

        <button type="button" className="btn btn-secondary btn-sm" onClick={onNewMovie} id="nav-new-movie-btn">
          <Plus size={14} />
          새 영화
        </button>

        <button type="button" className="btn btn-secondary btn-sm" onClick={onOpenSettings} id="nav-settings-btn">
          <Settings size={14} />
          설정
        </button>
      </div>
    </header>
  )
}
