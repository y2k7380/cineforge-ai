import { useEffect, useRef, useState } from 'react'
import { Plus, Trash2, Upload, CheckCircle2, X, Activity, RotateCcw, ShieldCheck } from 'lucide-react'
import { api } from '../api'
import type { AppSettings, PresetsData, WorkflowInfo } from '../types'

interface SettingsModalProps {
  open: boolean
  presets: PresetsData
  settings: AppSettings
  onClose: () => void
  onSaved: (next: AppSettings) => void
}

type SettingsTab = 'llm' | 'comfy' | 'workflows' | 'audio'

const LLM_PRESETS = [
  { label: 'Ollama 로컬', base_url: 'http://localhost:11434/v1', model: 'qwen2.5:14b' },
  { label: 'LM Studio', base_url: 'http://localhost:1234/v1', model: 'local-model' },
  { label: 'vLLM 서버', base_url: 'http://localhost:8001/v1', model: 'Qwen/Qwen2.5-14B-Instruct' },
  { label: 'OpenAI API', base_url: 'https://api.openai.com/v1', model: 'gpt-4o-mini' },
  { label: 'Gemini OpenAI 호환', base_url: 'https://generativelanguage.googleapis.com/v1beta/openai', model: 'gemini-helium' },
]

interface CheckItem {
  label: string
  state: 'ok' | 'warn' | 'err'
  detail: string
}

export function SettingsModal({ open, presets, settings, onClose, onSaved }: SettingsModalProps) {
  const dialogRef = useRef<HTMLDialogElement | null>(null)
  const fileInputRef = useRef<HTMLInputElement | null>(null)
  const [tab, setTab] = useState<SettingsTab>('llm')
  const [draft, setDraft] = useState<AppSettings>(settings)
  const [workflows, setWorkflows] = useState<WorkflowInfo[]>([])
  const [selectedWfName, setSelectedWfName] = useState('wan_i2v')
  const [wfJsonText, setWfJsonText] = useState('')
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null)
  const [nodeStatuses, setNodeStatuses] = useState<Record<string, { ok: boolean; message: string }>>({})
  const [systemChecks, setSystemChecks] = useState<CheckItem[] | null>(null)
  const [checkingAll, setCheckingAll] = useState(false)
  const [saving, setSaving] = useState(false)

  useEffect(() => {
    const dlg = dialogRef.current
    if (!dlg) return
    if (open) {
      setDraft(JSON.parse(JSON.stringify(settings)) as AppSettings)
      setMsg(null)
      setSystemChecks(null)
      api
        .getWorkflows()
        .then((res) => {
          setWorkflows(res.workflows)
          const first = res.workflows.find((w) => w.name === selectedWfName) || res.workflows[0]
          if (first) {
            setSelectedWfName(first.name)
            setWfJsonText(JSON.stringify(first.template, null, 2))
          }
        })
        .catch(() => {})
      if (!dlg.open) dlg.showModal()
    } else if (dlg.open) {
      dlg.close()
    }
  }, [open, settings])

  useEffect(() => {
    const dlg = dialogRef.current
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

  const handleClose = () => {
    if (dialogRef.current) dialogRef.current.returnValue = ''
    onClose()
  }

  const handleSave = async () => {
    setSaving(true)
    setMsg(null)
    try {
      const saved = await api.saveSettings(draft)
      onSaved(saved)
      setMsg({ ok: true, text: '설정이 저장되었습니다.' })
    } catch (err) {
      setMsg({ ok: false, text: err instanceof Error ? err.message : '저장 실패' })
    } finally {
      setSaving(false)
    }
  }

  const handleRunSystemCheck = async () => {
    setCheckingAll(true)
    setMsg(null)
    try {
      const [health, ttsRes, comfyRes, llmRes] = await Promise.all([
        api.health(),
        api.testTts(presets.voices[0]?.id || 'ko-KR-InJoonNeural'),
        draft.execution_mode === 'live_gpu' ? api.testComfyui() : Promise.resolve(null),
        draft.llm.mode === 'openai_compat'
          ? api.testLlm({ base_url: draft.llm.base_url, api_key: draft.llm.api_key, model: draft.llm.model })
          : Promise.resolve(null),
      ])

      const checks: CheckItem[] = [
        {
          label: 'FFmpeg & 자막 폰트',
          state: health.ffmpeg && health.ffprobe && health.font_sans_kr ? 'ok' : 'err',
          detail: health.ffmpeg && health.font_sans_kr ? 'H.264 · AAC · Noto Sans KR 정상' : 'FFmpeg 또는 한글 폰트 누락',
        },
        {
          label: '시나리오 LLM',
          state: llmRes ? (llmRes.ok ? 'ok' : 'err') : 'ok',
          detail: llmRes ? llmRes.message : '내장 시뮬레이터 LLM 대기',
        },
        {
          label: 'ComfyUI GPU 노드',
          state: comfyRes
            ? comfyRes.nodes.some((n) => n.ok)
              ? 'ok'
              : 'warn'
            : 'ok',
          detail: comfyRes
            ? `${comfyRes.nodes.filter((n) => n.ok).length}/${comfyRes.nodes.length}대 연결`
            : '시뮬레이터 모드 (GPU 불필요)',
        },
        {
          label: '한국어 TTS 음성',
          state: ttsRes.ok ? 'ok' : 'warn',
          detail: ttsRes.message,
        },
      ]
      setSystemChecks(checks)
    } catch (err) {
      setMsg({ ok: false, text: `점검 실패: ${String(err)}` })
    } finally {
      setCheckingAll(false)
    }
  }

  const handleTestLlm = async () => {
    setMsg({ ok: true, text: 'LLM 서버 연결 확인 중...' })
    const res = await api.testLlm({
      base_url: draft.llm.base_url,
      api_key: draft.llm.api_key,
      model: draft.llm.model,
    })
    setMsg({ ok: res.ok, text: res.message })
  }

  const handleTestComfy = async () => {
    setMsg({ ok: true, text: 'ComfyUI GPU 노드 상태 확인 중...' })
    try {
      const res = await api.testComfyui()
      const map: Record<string, { ok: boolean; message: string }> = {}
      for (const n of res.nodes) {
        map[n.url] = { ok: n.ok, message: n.message }
      }
      setNodeStatuses(map)
      const okCnt = res.nodes.filter((n) => n.ok).length
      setMsg({ ok: okCnt > 0, text: `GPU 노드 ${okCnt}/${res.nodes.length}대 연결 확인됨.` })
    } catch (err) {
      setMsg({ ok: false, text: String(err) })
    }
  }

  const handleSelectWf = (name: string) => {
    setSelectedWfName(name)
    const found = workflows.find((w) => w.name === name)
    if (found) setWfJsonText(JSON.stringify(found.template, null, 2))
  }

  const handleSaveWf = async () => {
    try {
      const parsed = JSON.parse(wfJsonText) as Record<string, unknown>
      const saved = await api.saveWorkflow(selectedWfName, parsed, null)
      setWorkflows((prev) => prev.map((w) => (w.name === saved.name ? { ...w, ...saved } : w)))
      setMsg({ ok: true, text: `워크플로우 '${selectedWfName}' 저장 완료.` })
    } catch (err) {
      setMsg({ ok: false, text: `JSON 형식 오류: ${err instanceof Error ? err.message : String(err)}` })
    }
  }

  const handleResetWf = async () => {
    try {
      const restored = await api.resetWorkflow(selectedWfName)
      setWorkflows((prev) => prev.map((w) => (w.name === restored.name ? { ...w, ...restored } : w)))
      setWfJsonText(JSON.stringify(restored.template, null, 2))
      setMsg({ ok: true, text: `워크플로우 '${selectedWfName}'을(를) 기본 템플릿으로 복원했습니다.` })
    } catch (err) {
      setMsg({ ok: false, text: String(err) })
    }
  }

  const handleUploadWfFile = async (file: File | undefined) => {
    if (!file) return
    const text = await file.text()
    setWfJsonText(text)
    setMsg({ ok: true, text: `'${file.name}' 파일을 불러왔습니다. [워크플로우 저장]을 눌러 적용하세요.` })
  }

  const handleTestTts = async () => {
    setMsg({ ok: true, text: '한국어 TTS 음성 합성 테스트 중...' })
    const res = await api.testTts(presets.voices[0]?.id || 'ko-KR-InJoonNeural')
    setMsg({ ok: res.ok, text: res.message })
  }

  const activeWf = workflows.find((w) => w.name === selectedWfName)

  return (
    <dialog
      ref={dialogRef}
      className="cf-dialog wide"
      id="settings-dialog"
      aria-labelledby="settings-title"
      {...({ closedby: 'any' } as Record<string, string>)}
      onClose={handleClose}
    >
      <div className="dialog-header">
        <h1 id="settings-title">엔진 설정 — LLM · ComfyUI GPU · 오디오</h1>
        <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
          <button
            type="button"
            className="btn btn-secondary btn-sm"
            id="settings-system-check-btn"
            disabled={checkingAll}
            onClick={handleRunSystemCheck}
          >
            <ShieldCheck size={14} />
            {checkingAll ? '점검 중...' : '전체 시스템 점검'}
          </button>
          <button type="button" className="btn btn-ghost btn-sm" onClick={handleClose} aria-label="닫기">
            <X size={18} />
          </button>
        </div>
      </div>

      <div className="dialog-body">
        {systemChecks && (
          <div className="readiness-grid" aria-live="polite">
            {systemChecks.map((item) => (
              <div key={item.label} className={`readiness-item ${item.state}`}>
                <strong style={{ color: item.state === 'ok' ? 'var(--status-ready)' : item.state === 'warn' ? 'var(--status-warn)' : 'var(--status-error)' }}>
                  {item.label}
                </strong>
                <span style={{ color: 'var(--text-secondary)', fontSize: '0.74rem' }}>{item.detail}</span>
              </div>
            ))}
          </div>
        )}

        <div className="ws-tabs" role="tablist">
          <button type="button" role="tab" aria-selected={tab === 'llm'} className={`ws-tab ${tab === 'llm' ? 'active' : ''}`} onClick={() => setTab('llm')}>
            실행 모드 & LLM
          </button>
          <button type="button" role="tab" aria-selected={tab === 'comfy'} className={`ws-tab ${tab === 'comfy' ? 'active' : ''}`} onClick={() => setTab('comfy')}>
            ComfyUI GPU 노드 ({draft.comfyui_nodes.length})
          </button>
          <button type="button" role="tab" aria-selected={tab === 'workflows'} className={`ws-tab ${tab === 'workflows' ? 'active' : ''}`} onClick={() => setTab('workflows')}>
            워크플로우 JSON
          </button>
          <button type="button" role="tab" aria-selected={tab === 'audio'} className={`ws-tab ${tab === 'audio' ? 'active' : ''}`} onClick={() => setTab('audio')}>
            음성(TTS) & BGM
          </button>
        </div>

        {tab === 'llm' && (
          <div style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
            <div className="field">
              <span className="field-label">전체 실행 모드</span>
              <div className="option-grid two-col">
                <button
                  type="button"
                  className={`choice-tile ${draft.execution_mode === 'simulator' ? 'selected' : ''}`}
                  onClick={() =>
                    setDraft({ ...draft, execution_mode: 'simulator', llm: { ...draft.llm, mode: 'simulator' } })
                  }
                >
                  <span className="choice-title">내장 시뮬레이터 모드 (GPU 불필요)</span>
                  <span className="choice-desc">시나리오·스토리보드·BGM·MP4 파이프라인을 즉시 테스트합니다.</span>
                </button>
                <button
                  type="button"
                  className={`choice-tile ${draft.execution_mode === 'live_gpu' ? 'selected' : ''}`}
                  onClick={() =>
                    setDraft({ ...draft, execution_mode: 'live_gpu', llm: { ...draft.llm, mode: 'openai_compat' } })
                  }
                >
                  <span className="choice-title">자체 GPU Live 모드 (ComfyUI + Ollama)</span>
                  <span className="choice-desc">연결된 OpenAI 호환 LLM 및 ComfyUI 노드로 실제 AI 영상을 생성합니다.</span>
                </button>
              </div>
            </div>

            <div className="field">
              <span className="field-label">원클릭 LLM 서버 프리셋</span>
              <div className="preset-chip-row">
                {LLM_PRESETS.map((p) => (
                  <button
                    key={p.label}
                    type="button"
                    className="sample-chip"
                    onClick={() =>
                      setDraft({
                        ...draft,
                        llm: { ...draft.llm, mode: 'openai_compat', base_url: p.base_url, model: p.model },
                      })
                    }
                  >
                    {p.label}
                  </button>
                ))}
              </div>
            </div>

            <div className="form-row-2">
              <div className="field">
                <label className="field-label" htmlFor="llm-mode">시나리오 LLM 엔진</label>
                <select
                  id="llm-mode"
                  className="select"
                  value={draft.llm.mode}
                  onChange={(e) =>
                    setDraft({ ...draft, llm: { ...draft.llm, mode: e.target.value as 'simulator' | 'openai_compat' } })
                  }
                >
                  <option value="simulator">내장 한국어 시뮬레이터 LLM</option>
                  <option value="openai_compat">OpenAI 호환 서버 (Ollama · vLLM · 클라우드)</option>
                </select>
              </div>
              <div className="field">
                <label className="field-label" htmlFor="llm-model">모델 이름</label>
                <input
                  id="llm-model"
                  className="input mono"
                  value={draft.llm.model}
                  onChange={(e) => setDraft({ ...draft, llm: { ...draft.llm, model: e.target.value } })}
                  placeholder="qwen2.5:14b"
                />
              </div>
            </div>

            <div className="form-row-2">
              <div className="field">
                <label className="field-label" htmlFor="llm-url">Base URL</label>
                <input
                  id="llm-url"
                  className="input mono"
                  value={draft.llm.base_url}
                  onChange={(e) => setDraft({ ...draft, llm: { ...draft.llm, base_url: e.target.value } })}
                  placeholder="http://localhost:11434/v1"
                />
              </div>
              <div className="field">
                <label className="field-label" htmlFor="llm-key">API Key (로컬 Ollama는 비워둠)</label>
                <input
                  id="llm-key"
                  className="input mono"
                  type="password"
                  value={draft.llm.api_key}
                  onChange={(e) => setDraft({ ...draft, llm: { ...draft.llm, api_key: e.target.value } })}
                />
              </div>
            </div>

            <div>
              <button type="button" className="btn btn-secondary btn-sm" onClick={handleTestLlm}>
                <Activity size={13} /> LLM 서버 연결 테스트
              </button>
            </div>
          </div>
        )}

        {tab === 'comfy' && (
          <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
            <p style={{ fontSize: '0.84rem', color: 'var(--text-secondary)' }}>
              여러 대의 ComfyUI GPU 서버를 등록하면 여유 큐 기준으로 샷을 병렬 분산 생성합니다.
            </p>
            {draft.comfyui_nodes.map((node, idx) => {
              const st = nodeStatuses[node.url.replace(/\/$/, '')]
              return (
                <div key={node.id} style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
                  <div className="node-row">
                    <input
                      className="input"
                      aria-label="노드 이름"
                      value={node.name}
                      onChange={(e) => {
                        const next = [...draft.comfyui_nodes]
                        next[idx] = { ...node, name: e.target.value }
                        setDraft({ ...draft, comfyui_nodes: next })
                      }}
                    />
                    <input
                      className="input mono"
                      aria-label="ComfyUI URL"
                      value={node.url}
                      onChange={(e) => {
                        const next = [...draft.comfyui_nodes]
                        next[idx] = { ...node, url: e.target.value }
                        setDraft({ ...draft, comfyui_nodes: next })
                      }}
                      placeholder="http://127.0.0.1:8188"
                    />
                    <input
                      className="input mono"
                      type="number"
                      min={1}
                      max={8}
                      aria-label="동시 작업 수"
                      value={node.max_concurrency}
                      onChange={(e) => {
                        const next = [...draft.comfyui_nodes]
                        next[idx] = { ...node, max_concurrency: Number(e.target.value) || 1 }
                        setDraft({ ...draft, comfyui_nodes: next })
                      }}
                    />
                    <button
                      type="button"
                      className="btn btn-danger btn-sm"
                      aria-label="노드 삭제"
                      onClick={() =>
                        setDraft({
                          ...draft,
                          comfyui_nodes: draft.comfyui_nodes.filter((_, i) => i !== idx),
                        })
                      }
                    >
                      <Trash2 size={14} />
                    </button>
                  </div>
                  {st && (
                    <div className={`status-callout ${st.ok ? 'ok' : 'err'}`} style={{ fontSize: '0.76rem' }}>
                      {st.message}
                    </div>
                  )}
                </div>
              )
            })}

            <div style={{ display: 'flex', gap: 8 }}>
              <button
                type="button"
                className="btn btn-secondary btn-sm"
                onClick={() =>
                  setDraft({
                    ...draft,
                    comfyui_nodes: [
                      ...draft.comfyui_nodes,
                      {
                        id: `node-${Date.now()}`,
                        name: `GPU 노드 #${draft.comfyui_nodes.length + 1}`,
                        url: 'http://127.0.0.1:8188',
                        enabled: true,
                        max_concurrency: 1,
                      },
                    ],
                  })
                }
              >
                <Plus size={13} /> GPU 노드 추가
              </button>
              <button type="button" className="btn btn-secondary btn-sm" onClick={handleTestComfy}>
                <Activity size={13} /> 전체 노드 헬스 체크
              </button>
            </div>
          </div>
        )}

        {tab === 'workflows' && (
          <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
            <div style={{ display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap' }}>
              <select
                className="select"
                style={{ maxWidth: 300 }}
                value={selectedWfName}
                onChange={(e) => handleSelectWf(e.target.value)}
                aria-label="워크플로우 템플릿 선택"
              >
                {workflows.map((w) => (
                  <option key={w.name} value={w.name}>
                    {w.label} {w.is_custom ? '(커스텀)' : '(기본)'}
                  </option>
                ))}
              </select>
              <input
                ref={fileInputRef}
                type="file"
                accept=".json,application/json"
                style={{ display: 'none' }}
                onChange={(e) => handleUploadWfFile(e.target.files?.[0])}
              />
              <button type="button" className="btn btn-secondary btn-sm" onClick={() => fileInputRef.current?.click()}>
                <Upload size={13} /> API JSON 업로드
              </button>
              <button type="button" className="btn btn-primary btn-sm" onClick={handleSaveWf}>
                <CheckCircle2 size={13} /> 워크플로우 저장
              </button>
              {activeWf?.is_custom && (
                <button type="button" className="btn btn-secondary btn-sm" id="wf-reset-btn" onClick={handleResetWf}>
                  <RotateCcw size={13} /> 기본값 복원
                </button>
              )}
            </div>
            <p style={{ fontSize: '0.78rem', color: 'var(--text-muted)' }}>
              치환 토큰: <code>{'{{PROMPT}}'}</code>, <code>{'{{NEGATIVE_PROMPT}}'}</code>, <code>{'{{SEED}}'}</code>,{' '}
              <code>{'{{WIDTH}}'}</code>, <code>{'{{HEIGHT}}'}</code>, <code>{'{{REF_IMAGE_1}}'}</code>,{' '}
              <code>{'{{START_FRAME}}'}</code>, <code>{'{{DURATION_FRAMES}}'}</code>, <code>{'{{BGM_PROMPT}}'}</code>
            </p>
            <textarea
              className="textarea mono scroller"
              style={{ minHeight: 280, fontSize: '0.75rem', lineHeight: 1.5 }}
              value={wfJsonText}
              onChange={(e) => setWfJsonText(e.target.value)}
              spellCheck={false}
            />
          </div>
        )}

        {tab === 'audio' && (
          <div style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
            <div className="form-row-2">
              <div className="field">
                <label className="field-label" htmlFor="tts-mode">다중 화자 TTS 엔진</label>
                <select
                  id="tts-mode"
                  className="select"
                  value={draft.tts.mode}
                  onChange={(e) =>
                    setDraft({
                      ...draft,
                      tts: { ...draft.tts, mode: e.target.value as AppSettings['tts']['mode'] },
                    })
                  }
                >
                  <option value="edge_tts">Edge-TTS 한국어 신경망 음성 (설치 불필요)</option>
                  <option value="openai_compat">로컬 TTS 서버 (Kokoro · Fish-Speech · CosyVoice)</option>
                  <option value="procedural">오프라인 시뮬레이터 음성 톤</option>
                </select>
              </div>
              <div className="field">
                <label className="field-label" htmlFor="tts-url">로컬 TTS Base URL</label>
                <input
                  id="tts-url"
                  className="input mono"
                  value={draft.tts.base_url}
                  onChange={(e) => setDraft({ ...draft, tts: { ...draft.tts, base_url: e.target.value } })}
                />
              </div>
            </div>

            <div className="form-row-2">
              <div className="field">
                <label className="field-label" htmlFor="bgm-mode">씬 배경음악(BGM) 엔진</label>
                <select
                  id="bgm-mode"
                  className="select"
                  value={draft.bgm.mode}
                  onChange={(e) =>
                    setDraft({
                      ...draft,
                      bgm: { ...draft.bgm, mode: e.target.value as AppSettings['bgm']['mode'] },
                    })
                  }
                >
                  <option value="procedural">내장 스테레오 앰비언트 스코어 (무료·오프라인)</option>
                  <option value="comfyui">ComfyUI 오디오 워크플로우 (ACE-Step)</option>
                  <option value="http">커스텀 HTTP 음악 API</option>
                </select>
              </div>
              <div className="field">
                <label className="field-label" htmlFor="bgm-vol">
                  <span>BGM 믹싱 볼륨</span>
                  <span className="mono">{Math.round(draft.bgm.volume * 100)}%</span>
                </label>
                <input
                  id="bgm-vol"
                  type="range"
                  min={0}
                  max={0.6}
                  step={0.02}
                  value={draft.bgm.volume}
                  onChange={(e) => setDraft({ ...draft, bgm: { ...draft.bgm, volume: Number(e.target.value) } })}
                />
              </div>
            </div>

            <div>
              <button type="button" className="btn btn-secondary btn-sm" onClick={handleTestTts}>
                <Activity size={13} /> 한국어 TTS 테스트
              </button>
            </div>
          </div>
        )}

        {msg && <div className={`status-callout ${msg.ok ? 'ok' : 'err'}`}>{msg.text}</div>}
      </div>

      <div className="dialog-footer">
        <button type="button" className="btn btn-secondary" onClick={handleClose}>닫기</button>
        <button type="button" className="btn btn-primary" onClick={handleSave} disabled={saving} id="settings-save-btn">
          {saving ? '저장 중...' : '설정 저장'}
        </button>
      </div>
    </dialog>
  )
}
