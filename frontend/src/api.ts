import type {
  AppSettings,
  EstimateData,
  PresetsData,
  ProjectDetail,
  ProjectScriptData,
  ProjectSummary,
  QualityTier,
  WorkflowInfo,
} from './types'

async function req<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(path, {
    headers: { 'Content-Type': 'application/json', ...(init?.headers || {}) },
    ...init,
  })
  if (!res.ok) {
    const errText = await res.text().catch(() => res.statusText)
    throw new Error(`API ${res.status}: ${errText}`)
  }
  return res.json() as Promise<T>
}

export function mediaUrl(projectId: string, relPath: string | null | undefined, cacheBust?: string | number): string {
  if (!relPath) return ''
  const q = cacheBust !== undefined ? `?v=${encodeURIComponent(String(cacheBust))}` : ''
  return `/api/media/${encodeURIComponent(projectId)}/${relPath}${q}`
}

export const api = {
  health: () =>
    req<{
      ok: boolean
      execution_mode: string
      ffmpeg: boolean
      ffprobe: boolean
      font_sans_kr: boolean
      font_serif_kr: boolean
      active_jobs: string[]
    }>('/api/health'),
  presets: () => req<PresetsData>('/api/presets'),
  estimate: (body: { length_preset: string; quality_tier: QualityTier; execution_mode: string }) =>
    req<EstimateData>('/api/estimate', { method: 'POST', body: JSON.stringify(body) }),
  getSettings: () => req<AppSettings>('/api/settings'),
  saveSettings: (settings: AppSettings) =>
    req<AppSettings>('/api/settings', { method: 'PUT', body: JSON.stringify(settings) }),
  testLlm: (body: { base_url: string; api_key: string; model: string }) =>
    req<{ ok: boolean; message: string; models: string[] }>('/api/settings/test-llm', {
      method: 'POST',
      body: JSON.stringify(body),
    }),
  testComfyui: (url?: string) =>
    req<{
      nodes: {
        ok: boolean
        url: string
        gpu_name: string | null
        vram_free_gb: number
        vram_total_gb: number
        latency_ms: number
        message: string
      }[]
    }>('/api/settings/test-comfyui', {
      method: 'POST',
      body: JSON.stringify(url ? { url } : {}),
    }),
  testTts: (voice_id: string) =>
    req<{ ok: boolean; engine: string; duration_sec: number; message: string }>('/api/settings/test-tts', {
      method: 'POST',
      body: JSON.stringify({ voice_id }),
    }),
  getWorkflows: () => req<{ workflows: WorkflowInfo[] }>('/api/workflows'),
  saveWorkflow: (name: string, template: Record<string, unknown>, node_mappings: Record<string, unknown> | null) =>
    req<WorkflowInfo>(`/api/workflows/${name}`, {
      method: 'PUT',
      body: JSON.stringify({ template, node_mappings }),
    }),
  resetWorkflow: (name: string) =>
    req<WorkflowInfo>(`/api/workflows/${name}`, { method: 'DELETE' }),
  listProjects: () => req<{ projects: ProjectSummary[] }>('/api/projects'),
  createProject: (body: Record<string, unknown>) =>
    req<ProjectDetail>('/api/projects', { method: 'POST', body: JSON.stringify(body) }),
  getProject: (id: string) => req<ProjectDetail>(`/api/projects/${id}`),
  getProjectScript: (id: string) => req<ProjectScriptData>(`/api/projects/${id}/script`),
  deleteProject: (id: string) => req<{ ok: boolean }>(`/api/projects/${id}`, { method: 'DELETE' }),
  startProject: (id: string) => req<{ ok: boolean }>(`/api/projects/${id}/start`, { method: 'POST' }),
  pauseProject: (id: string) => req<{ ok: boolean }>(`/api/projects/${id}/pause`, { method: 'POST' }),
  resumeProject: (id: string) => req<{ ok: boolean }>(`/api/projects/${id}/resume`, { method: 'POST' }),
  cancelProject: (id: string) => req<{ ok: boolean }>(`/api/projects/${id}/cancel`, { method: 'POST' }),
  retryFallbacks: (id: string) => req<{ ok: boolean; queued_count: number }>(`/api/projects/${id}/retry-fallbacks`, { method: 'POST' }),
  upgradeTier: (id: string, body: { chapter_id?: string; scene_id?: string; shot_ids?: string[] }) =>
    req<{ ok: boolean; upgraded_count: number }>(`/api/projects/${id}/upgrade-tier`, {
      method: 'POST',
      body: JSON.stringify(body),
    }),
  regenerateShot: (projectId: string, shotId: string, body: Record<string, unknown>) =>
    req<{ ok: boolean }>(`/api/projects/${projectId}/shots/${shotId}/regenerate`, {
      method: 'POST',
      body: JSON.stringify(body),
    }),
  rerollShot: (projectId: string, shotId: string) =>
    req<{ ok: boolean }>(`/api/projects/${projectId}/shots/${shotId}/reroll`, { method: 'POST' }),
  addShot: (projectId: string, sceneId: string, body: Record<string, unknown>) =>
    req<{ ok: boolean }>(`/api/projects/${projectId}/scenes/${sceneId}/shots`, {
      method: 'POST',
      body: JSON.stringify(body),
    }),
  deleteShot: (projectId: string, shotId: string) =>
    req<{ ok: boolean }>(`/api/projects/${projectId}/shots/${shotId}`, { method: 'DELETE' }),
  reorderSceneShots: (projectId: string, sceneId: string, shotIds: string[]) =>
    req<{ ok: boolean }>(`/api/projects/${projectId}/scenes/${sceneId}/reorder`, {
      method: 'POST',
      body: JSON.stringify({ shot_ids: shotIds }),
    }),
  updateCharacter: (projectId: string, charId: string, body: Record<string, unknown>) =>
    req<{ ok: boolean }>(`/api/projects/${projectId}/characters/${charId}`, {
      method: 'PATCH',
      body: JSON.stringify(body),
    }),
  regenerateCharacter: (projectId: string, charId: string) =>
    req<{ ok: boolean }>(`/api/projects/${projectId}/characters/${charId}/regenerate`, { method: 'POST' }),
  uploadCharacterRef: async (projectId: string, charId: string, file: File) => {
    const fd = new FormData()
    fd.append('file', file)
    const res = await fetch(`/api/projects/${projectId}/characters/${charId}/upload-ref`, {
      method: 'POST',
      body: fd,
    })
    if (!res.ok) throw new Error(await res.text())
    return res.json()
  },
  regenerateLocation: (projectId: string, locId: string) =>
    req<{ ok: boolean }>(`/api/projects/${projectId}/locations/${locId}/regenerate`, { method: 'POST' }),
}
