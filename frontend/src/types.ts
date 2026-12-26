export type InputMode = 'idea' | 'synopsis' | 'script'
export type QualityTier = 'animatic' | 'full_video'
export type AspectRatio = '16:9' | '2.39:1' | '9:16'
export type CameraMotion = 'zoom_in' | 'zoom_out' | 'pan_left' | 'pan_right' | 'static'

export interface LengthPreset {
  id: string
  label: string
  short_label: string
  target_minutes: number
  chapters: number
  scenes_per_chapter: number
  shots_per_scene: number
  avg_shot_sec: number
  description: string
}

export interface StylePreset {
  id: string
  label: string
  description: string
}

export interface AspectRatioOption {
  id: AspectRatio
  label: string
  width: number
  height: number
}

export interface VoiceOption {
  id: string
  label: string
  gender: string
}

export interface CameraMotionOption {
  id: CameraMotion
  label: string
}

export interface PresetsData {
  length_presets: LengthPreset[]
  style_presets: StylePreset[]
  aspect_ratios: AspectRatioOption[]
  voices: VoiceOption[]
  camera_motions: CameraMotionOption[]
  workflows: { name: string; label: string; description: string; task_type: string }[]
}

export interface EstimateData {
  length_preset: string
  quality_tier: string
  chapters: number
  scenes: number
  total_shots: number
  estimated_runtime_min: number
  estimated_render_minutes: number
  estimated_vram_gb: number
  estimated_disk_mb: number
  estimated_cloud_gpu_usd: number
  notes: string[]
}

export interface CharacterItem {
  id: string
  project_id: string
  name: string
  role: string
  bio_ko: string
  visual_dna_en: string
  voice_id: string
  seed: number
  ref_image_path: string | null
  status: string
  updated_at: string
}

export interface LocationItem {
  id: string
  project_id: string
  name: string
  description_ko: string
  visual_dna_en: string
  seed: number
  ref_image_path: string | null
  status: string
  updated_at: string
}

export interface ShotItem {
  id: string
  project_id: string
  chapter_id: string
  scene_id: string
  idx: number
  global_idx: number
  shot_type: string
  camera_motion: CameraMotion
  prompt_ko: string
  prompt_en: string
  negative_prompt_en: string
  character_ids: string[]
  speaker_character_id: string | null
  dialogue_text: string
  duration_sec: number
  seed: number
  render_tier: QualityTier
  chain_from_prev_frame: boolean
  keyframe_path: string | null
  raw_video_path: string | null
  audio_path: string | null
  clip_path: string | null
  status: string
  attempts: number
  last_error: string | null
  version: number
  updated_at: string
}

export interface SceneItem {
  id: string
  project_id: string
  chapter_id: string
  idx: number
  title: string
  location_id: string | null
  time_of_day: string
  mood: string
  bgm_prompt_en: string
  bgm_audio_path: string | null
  status: string
  shots: ShotItem[]
}

export interface ChapterItem {
  id: string
  project_id: string
  idx: number
  title: string
  summary_ko: string
  status: string
  video_path: string | null
  srt_path: string | null
  vtt_path: string | null
  duration_sec: number
  updated_at: string
  scenes: SceneItem[]
}

export interface PipelineLog {
  id: number
  project_id: string
  level: string
  stage: string
  message: string
  created_at: string
}

export interface ProjectSummary {
  id: string
  title: string
  logline: string
  length_preset: string
  quality_tier: QualityTier
  aspect_ratio: AspectRatio
  style_preset: string
  status: string
  current_stage: string
  progress_pct: number
  chapter_count: number
  shot_count: number
  completed_shots: number
  fallback_shots: number
  thumbnail_path: string | null
  total_duration_sec: number
  updated_at: string
}

export interface ProjectDetail {
  id: string
  title: string
  logline: string
  input_mode: InputMode
  input_text: string
  length_preset: string
  quality_tier: QualityTier
  aspect_ratio: AspectRatio
  style_preset: string
  language: string
  burn_subtitles: boolean
  status: string
  current_stage: string
  progress_pct: number
  error_message: string | null
  master_video_path: string | null
  master_srt_path: string | null
  master_vtt_path: string | null
  created_at: string
  updated_at: string
  characters: CharacterItem[]
  locations: LocationItem[]
  chapters: ChapterItem[]
  stats: {
    chapters: number
    scenes: number
    shots: number
    completed_shots: number
    fallback_shots: number
    animatic_shots: number
  }
  logs: PipelineLog[]
}

export interface ProjectScriptData {
  project_id: string
  title: string
  logline: string
  characters: CharacterItem[]
  scenes: {
    chapter_idx: number
    chapter_title: string
    scene_id: string
    scene_idx: number
    title: string
    time_of_day: string
    mood: string
    shots: {
      id: string
      code: string
      global_idx: number
      shot_type: string
      camera_motion: string
      duration_sec: number
      prompt_ko: string
      speaker_name: string
      dialogue_text: string
      version: number
    }[]
  }[]
  plain_text: string
}

export interface ComfyNode {
  id: string
  name: string
  url: string
  enabled: boolean
  max_concurrency: number
}

export interface AppSettings {
  execution_mode: 'simulator' | 'live_gpu'
  llm: {
    mode: 'simulator' | 'openai_compat'
    base_url: string
    api_key: string
    model: string
    temperature: number
  }
  comfyui_nodes: ComfyNode[]
  tts: {
    mode: 'edge_tts' | 'openai_compat' | 'procedural'
    base_url: string
    api_key: string
    model: string
    timeout_sec: number
  }
  bgm: {
    mode: 'procedural' | 'comfyui' | 'http'
    http_url: string
    api_key: string
    volume: number
  }
  defaults: {
    burn_subtitles: boolean
    max_retries: number
    concurrency: number
    enable_lipsync: boolean
  }
}

export interface WorkflowInfo {
  name: string
  label: string
  description: string
  task_type: string
  template: Record<string, unknown>
  node_mappings: Record<string, unknown> | null
  is_custom: boolean
}
