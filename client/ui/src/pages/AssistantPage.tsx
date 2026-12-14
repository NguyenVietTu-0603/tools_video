import { useEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import {
  ArrowLeft,
  ArrowRight,
  Check,
  CircleDashed,
  ClipboardList,
  FileText,
  LoaderCircle,
  Save,
  Sparkles,
} from 'lucide-react'
import { motion } from 'motion/react'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import { Input, Textarea } from '@/components/ui/input'
import { callBridge, errorMessage } from '@/lib/bridge'
import type { AiPlan, Idea, Project, Storyboard } from '@/lib/types'
import { workflowLabels } from '@/lib/utils'

type Props = {
  project: Project | null
  onCreateProject: () => void
  onToast: (message: string, type?: 'success' | 'error' | 'info') => void
  onExported: () => void
}

type Inputs = {
  topic: string
  audience: string
  platform: string
  aspect_ratio: string
  duration_seconds: number
  shot_count: number
  video_model: string
  creative_notes: string
}

const initialInputs: Inputs = {
  topic: '',
  audience: 'Người xem phổ thông',
  platform: 'youtube',
  aspect_ratio: '16:9',
  duration_seconds: 5,
  shot_count: 5,
  video_model: '2.6',
  creative_notes: '',
}

const steps = [
  { title: 'Thông tin', icon: FileText },
  { title: 'Ý tưởng', icon: Sparkles },
  { title: 'Storyboard', icon: ClipboardList },
]

export function AssistantPage({
  project,
  onCreateProject,
  onToast,
  onExported,
}: Props) {
  const isAiProject = project?.workflow === 'ai_video'
  const [inputs, setInputs] = useState<Inputs>(initialInputs)
  const [ideas, setIdeas] = useState<Idea[]>([])
  const [ideasSource, setIdeasSource] = useState<Record<string, unknown> | null>(null)
  const [selectedIdeaId, setSelectedIdeaId] = useState('')
  const [script, setScript] = useState('')
  const [storyboard, setStoryboard] = useState<Storyboard | null>(null)
  const [storyboardSource, setStoryboardSource] = useState<Record<string, unknown> | null>(null)
  const [models, setModels] = useState<string[]>(['2.6'])
  const [step, setStep] = useState(0)
  const [busy, setBusy] = useState<'ideas' | 'storyboard' | 'export' | ''>('')
  const [status, setStatus] = useState('')
  const [saveState, setSaveState] = useState<'saved' | 'saving' | 'error'>('saved')
  const [loaded, setLoaded] = useState(!isAiProject)
  const saveTimer = useRef<ReturnType<typeof setTimeout> | null>(null)
  const latestState = useRef<AiPlan>({})

  const selectedIdea = ideas.find((idea) => idea.id === selectedIdeaId)
  const canRequestStoryboard = Boolean(selectedIdea && script.trim())
  const modelOptions = useMemo(
    () => models.length ? models : ['2.6'],
    [models],
  )

  useEffect(() => {
    let active = true
    if (!isAiProject) {
      return () => {
        active = false
      }
    }

    callBridge((api) => api.get_ai_plan())
      .then((saved) => {
        if (!active) return
        const savedInputs = (saved.inputs ?? {}) as Record<string, unknown>
        const nextInputs: Inputs = {
          ...initialInputs,
          topic: String(savedInputs.topic ?? ''),
          audience: String(savedInputs.audience ?? initialInputs.audience),
          platform: String(savedInputs.platform ?? initialInputs.platform),
          aspect_ratio: String(savedInputs.aspect_ratio ?? initialInputs.aspect_ratio),
          duration_seconds: Number(savedInputs.duration_seconds ?? initialInputs.duration_seconds),
          shot_count: Number(savedInputs.shot_count ?? project?.shot_count ?? initialInputs.shot_count),
          video_model: String(savedInputs.video_model ?? initialInputs.video_model),
          creative_notes: String(savedInputs.creative_notes ?? ''),
        }
        const availableModels = ['2.6']
        const modelIds = availableModels.map((label) => label.split(' — ', 1)[0].trim())
        if (!modelIds.includes(nextInputs.video_model)) {
          nextInputs.video_model = modelIds[0] ?? '2.6'
        }
        const nextIdeas = saved.ideas ?? []
        const nextSelectedId = saved.selected_idea_id ?? nextIdeas[0]?.id ?? ''
        const nextStoryboard = saved.storyboard ?? null
        setInputs(nextInputs)
        setModels(availableModels)
        setIdeas(nextIdeas)
        setIdeasSource(saved.ideas_source ?? null)
        setSelectedIdeaId(nextSelectedId)
        setScript(nextIdeas.find((idea) => idea.id === nextSelectedId)?.script ?? '')
        setStoryboard(nextStoryboard)
        setStoryboardSource(saved.storyboard_source ?? null)
        latestState.current = saved
        setStep(nextStoryboard ? 2 : nextIdeas.length ? 1 : 0)
        setLoaded(true)
      })
      .catch((error: unknown) => {
        if (active) {
          setLoaded(true)
          setStatus(errorMessage(error))
        }
      })
    return () => {
      active = false
      if (saveTimer.current) clearTimeout(saveTimer.current)
    }
  }, [project?.folder, project?.shot_count, isAiProject])

  useEffect(() => {
    let active = true
    callBridge((api) => api.get_catalog_options('transition_video', 'text_to_video'))
      .then((catalog) => {
        if (active && catalog.models.length) {
          setModels(catalog.models)
          const ids = catalog.models.map((label) => label.split(' — ', 1)[0].trim())
          setInputs((current) => ({
            ...current,
            video_model: ids.includes(current.video_model) ? current.video_model : ids[0],
          }))
        }
      })
      .catch(() => undefined)
    return () => {
      active = false
    }
  }, [project?.folder])

  useEffect(() => {
    if (!loaded || !isAiProject) return
    const selected = ideas.find((idea) => idea.id === selectedIdeaId)
    const nextIdeas = ideas.map((idea) =>
      idea.id === selectedIdeaId ? { ...idea, script } : idea,
    )
    const state: AiPlan = {
      inputs: {
        topic: inputs.topic,
        audience: inputs.audience,
        platform: inputs.platform,
        aspect_ratio: inputs.aspect_ratio,
        duration_seconds: inputs.duration_seconds,
        shot_count: inputs.shot_count,
        video_model: inputs.video_model,
        creative_notes: inputs.creative_notes,
      },
      ideas: selected ? nextIdeas : ideas,
      ideas_source: ideasSource,
      selected_idea_id: selectedIdeaId,
      storyboard: storyboard ? editedStoryboard(storyboard) : null,
      storyboard_source: storyboardSource,
    }
    latestState.current = state
    if (saveTimer.current) clearTimeout(saveTimer.current)
    saveTimer.current = setTimeout(() => {
      setSaveState('saving')
      callBridge((api) => api.save_ai_plan(state))
        .then(() => setSaveState('saved'))
        .catch((error: unknown) => {
          setSaveState('error')
          setStatus(errorMessage(error))
        })
    }, 500)
    return () => {
      if (saveTimer.current) clearTimeout(saveTimer.current)
    }
  }, [
    loaded,
    isAiProject,
    inputs,
    ideas,
    ideasSource,
    selectedIdeaId,
    script,
    storyboard,
    storyboardSource,
  ])

  const inputPayload = (): Record<string, unknown> => {
    const topic = inputs.topic.trim()
    if (topic.length < 3) throw new Error('Nhập chủ đề có ít nhất 3 ký tự.')
    if (!Number.isInteger(inputs.shot_count) || inputs.shot_count < 1 || inputs.shot_count > 10) {
      throw new Error('Số shot phải từ 1 đến 10.')
    }
    if (![5, 10].includes(inputs.duration_seconds)) {
      throw new Error('Thời lượng mỗi shot phải là 5 hoặc 10 giây.')
    }
    return {
      topic,
      audience: inputs.audience.trim() || 'Người xem phổ thông',
      platform: inputs.platform,
      aspect_ratio: inputs.aspect_ratio,
      duration_seconds: inputs.duration_seconds,
      shot_count: inputs.shot_count,
      idea_count: 3,
    }
  }

  const requestIdeas = async () => {
    try {
      const payload = inputPayload()
      setBusy('ideas')
      setStatus('Server đang yêu cầu Gemini đề xuất ý tưởng…')
      const response = await callBridge((api) => api.generate_ideas(payload))
      const nextIdeas = response.ideas ?? []
      setIdeas(nextIdeas)
      setIdeasSource(payload)
      setSelectedIdeaId(nextIdeas[0]?.id ?? '')
      setScript(nextIdeas[0]?.script ?? '')
      setStoryboard(null)
      setStoryboardSource(null)
      setStep(1)
      setStatus(nextIdeas.length ? 'Đã nhận ý tưởng. Chọn và chỉnh sửa kịch bản.' : 'Server chưa trả về ý tưởng.')
      if (!nextIdeas.length) onToast('Server chưa trả về ý tưởng.', 'info')
    } catch (error) {
      setStatus(errorMessage(error))
      onToast(errorMessage(error), 'error')
    } finally {
      setBusy('')
    }
  }

  const selectIdea = (ideaId: string) => {
    const previous = ideas.find((idea) => idea.id === selectedIdeaId)
    const next = ideas.find((idea) => idea.id === ideaId)
    if (previous) {
      setIdeas((current) =>
        current.map((idea) => idea.id === previous.id ? { ...idea, script } : idea),
      )
    }
    if (ideaId !== selectedIdeaId && storyboard) {
      setStoryboard(null)
      setStoryboardSource(null)
    }
    setSelectedIdeaId(ideaId)
    setScript(next?.script ?? '')
  }

  const storyboardPayload = (): Record<string, unknown> => {
    const payload = inputPayload()
    if (
      !ideasSource ||
      ['topic', 'audience', 'platform'].some(
        (key) => payload[key] !== ideasSource[key],
      )
    ) {
      throw new Error('Chủ đề, đối tượng hoặc nền tảng đã đổi. Hãy đề xuất ý tưởng mới trước.')
    }
    if (!selectedIdea) throw new Error('Hãy chọn một ý tưởng trước.')
    if (!script.trim()) throw new Error('Bổ sung kịch bản cho ý tưởng đã chọn.')
    return {
      ...payload,
      selected_idea: { ...selectedIdea, script: script.trim() },
      video_model: inputs.video_model,
      creative_notes: inputs.creative_notes.trim(),
    }
  }

  const requestStoryboard = async () => {
    try {
      const payload = storyboardPayload()
      setBusy('storyboard')
      setStatus('Gemini đang phân tích kịch bản thành storyboard…')
      const result = await callBridge((api) => api.generate_storyboard(payload))
      setStoryboard(result)
      setStoryboardSource(payload)
      setStep(2)
      setStatus('Storyboard đã sẵn sàng để xem và chỉnh sửa.')
    } catch (error) {
      setStatus(errorMessage(error))
      onToast(errorMessage(error), 'error')
    } finally {
      setBusy('')
    }
  }

  const exportProject = async () => {
    if (!storyboard || !project) return
    try {
      const source = storyboardPayload()
      if (JSON.stringify(source) !== JSON.stringify(storyboardSource)) {
        throw new Error('Kế hoạch đã đổi sau khi lập storyboard. Hãy tạo lại storyboard.')
      }
      const edited = editedStoryboard(storyboard)
      if (edited.shots.some((shot) => !shot.video_prompt?.trim() || !shot.end_frame_prompt?.trim())) {
        throw new Error('Mỗi shot cần prompt khung cuối và prompt video.')
      }
      if (!edited.shots[0]?.start_frame_prompt?.trim()) {
        throw new Error('Shot đầu tiên cần prompt khung đầu.')
      }
      await flushPlan()
      setBusy('export')
      const settings = {
        duration_seconds: inputs.duration_seconds,
        aspect_ratio: inputs.aspect_ratio,
        video_model: inputs.video_model,
      }
      await callBridge((api) =>
        api.export_storyboard(
          storyboard.title || project.name,
          edited,
          settings,
        ),
      )
      onToast('Đã tạo dự án sản xuất từ storyboard.', 'success')
      onExported()
    } catch (error) {
      const message = errorMessage(error)
      setStatus(message)
      onToast(message, 'error')
    } finally {
      setBusy('')
    }
  }

  const flushPlan = async () => {
    if (saveTimer.current) clearTimeout(saveTimer.current)
    if (isAiProject) await callBridge((api) => api.save_ai_plan(latestState.current))
  }

  const updateStoryboardShot = (
    index: number,
    field: 'start_frame_prompt' | 'end_frame_prompt' | 'video_prompt',
    value: string,
  ) => {
    setStoryboard((current) => {
      if (!current) return current
      return {
        ...current,
        shots: current.shots.map((shot, shotIndex) =>
          shotIndex === index ? { ...shot, [field]: value } : shot,
        ),
      }
    })
  }

  if (!isAiProject) {
    return (
      <div className="mx-auto flex min-h-[65vh] max-w-2xl flex-col items-center justify-center text-center">
        <div className="rounded-full bg-primary/15 p-5 text-primary">
          <Sparkles size={28} />
        </div>
        <h1 className="mt-5 text-xl font-semibold">Trợ lý lập kế hoạch video</h1>
        <p className="mt-2 max-w-lg text-sm leading-6 text-muted-foreground">
          Trợ lý AI hoạt động trong một dự án riêng. Tạo workflow “Video qua trợ lý AI” để bắt đầu.
        </p>
        <Button className="mt-5" onClick={onCreateProject}>
          <Sparkles size={16} />
          Tạo dự án trợ lý AI
        </Button>
      </div>
    )
  }

  if (!loaded) {
    return (
      <div className="flex min-h-[50vh] items-center justify-center gap-3 text-sm text-muted-foreground">
        <LoaderCircle size={18} className="animate-spin" />
        Đang tải kế hoạch…
      </div>
    )
  }

  return (
    <motion.div
      className="mx-auto max-w-5xl space-y-5"
      initial={{ opacity: 0, y: 8 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ duration: 0.18 }}
    >
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <div className="flex items-center gap-2">
            <h1 className="text-xl font-semibold">Trợ lý lập kế hoạch video</h1>
            <Badge className="border-orange-500/30 bg-orange-500/10 text-orange-300">
              {workflowLabels.ai_video}
            </Badge>
          </div>
          <p className="mt-1 text-sm text-muted-foreground">
            {project?.name} · Kế hoạch được lưu trên thiết bị
          </p>
        </div>
        <span className="flex items-center gap-1.5 text-xs text-muted-foreground">
          {saveState === 'saving' ? <CircleDashed size={14} className="animate-spin" /> : <Save size={14} />}
          {saveState === 'error' ? 'Lưu chưa thành công' : saveState === 'saving' ? 'Đang lưu…' : 'Đã lưu'}
        </span>
      </div>

      <Card className="p-5">
        <div className="mx-auto flex max-w-2xl items-center">
          {steps.map(({ title, icon: Icon }, index) => (
            <div key={title} className="flex flex-1 items-center last:flex-none">
              <button
                type="button"
                onClick={() => {
                  if (index === 0 || (index === 1 && ideas.length) || (index === 2 && storyboard)) {
                    setStep(index)
                  }
                }}
                className={`flex items-center gap-2 text-sm ${
                  step === index ? 'text-foreground' : index < step ? 'text-emerald-300' : 'text-muted-foreground'
                }`}
              >
                <span className={`flex size-8 items-center justify-center rounded-full border ${
                  step === index ? 'border-primary bg-primary/15' : index < step ? 'border-emerald-500/40 bg-emerald-500/10' : 'border-border'
                }`}>
                  {index < step ? <Check size={15} /> : <Icon size={15} />}
                </span>
                <span className="hidden sm:inline">{title}</span>
              </button>
              {index < steps.length - 1 && (
                <span className={`mx-3 h-px flex-1 ${index < step ? 'bg-emerald-500/50' : 'bg-border'}`} />
              )}
            </div>
          ))}
        </div>
      </Card>

      {step === 0 && (
        <Card className="p-5">
          <div className="mb-5">
            <h2 className="font-semibold">Thông tin video</h2>
            <p className="mt-1 text-sm text-muted-foreground">
              Các trường này dùng để tạo ý tưởng và storyboard.
            </p>
          </div>
          <div className="grid gap-4 md:grid-cols-2">
            <Field label="Chủ đề">
              <Input
                value={inputs.topic}
                onChange={(event) => setInputs((current) => ({ ...current, topic: event.target.value }))}
                placeholder="Ví dụ: hành trình một hạt cà phê"
              />
            </Field>
            <Field label="Đối tượng xem">
              <Input
                value={inputs.audience}
                onChange={(event) => setInputs((current) => ({ ...current, audience: event.target.value }))}
                placeholder="Người xem phổ thông"
              />
            </Field>
            <Field label="Nền tảng">
              <select
                className="h-10 rounded-md border border-input bg-background px-3 text-sm"
                value={inputs.platform}
                onChange={(event) => setInputs((current) => ({ ...current, platform: event.target.value }))}
              >
                <option value="youtube">YouTube</option>
                <option value="tiktok">TikTok</option>
                <option value="instagram">Instagram</option>
                <option value="other">Khác</option>
              </select>
            </Field>
            <Field label="Tỉ lệ khung hình">
              <select
                className="h-10 rounded-md border border-input bg-background px-3 text-sm"
                value={inputs.aspect_ratio}
                onChange={(event) => setInputs((current) => ({ ...current, aspect_ratio: event.target.value }))}
              >
                <option value="16:9">16:9</option>
                <option value="9:16">9:16</option>
                <option value="1:1">1:1</option>
              </select>
            </Field>
            <Field label="Thời lượng mỗi shot">
              <select
                className="h-10 rounded-md border border-input bg-background px-3 text-sm"
                value={inputs.duration_seconds}
                onChange={(event) => setInputs((current) => ({ ...current, duration_seconds: Number(event.target.value) }))}
              >
                <option value={5}>5 giây</option>
                <option value={10}>10 giây</option>
              </select>
            </Field>
            <Field label="Số shot">
              <Input
                type="number"
                min={1}
                max={10}
                value={inputs.shot_count}
                onChange={(event) => setInputs((current) => ({ ...current, shot_count: Number(event.target.value) }))}
              />
            </Field>
            <Field label="Model video">
              <select
                className="h-10 rounded-md border border-input bg-background px-3 text-sm"
                value={inputs.video_model}
                onChange={(event) => setInputs((current) => ({ ...current, video_model: event.target.value }))}
              >
                {modelOptions.map((model) => (
                  <option key={model} value={model.split(' — ', 1)[0]}>{model}</option>
                ))}
              </select>
            </Field>
            <Field label="Định hướng sáng tạo">
              <Input
                value={inputs.creative_notes}
                onChange={(event) => setInputs((current) => ({ ...current, creative_notes: event.target.value }))}
                placeholder="Nhịp điệu, lời thoại, kết thúc…"
              />
            </Field>
          </div>
          <p className="mt-5 rounded-md border border-border bg-background p-3 text-xs leading-5 text-muted-foreground">
            Chủ đề và kịch bản được gửi qua server của bạn tới Google Gemini. Ảnh/video vẫn do workflow hiện có tạo; trợ lý chưa tự tìm hoặc tải ảnh tham chiếu.
          </p>
          <div className="mt-5 flex flex-wrap justify-between gap-2">
            <Button
              variant="secondary"
              onClick={() => {
                if (ideas.length) setStep(1)
              }}
              disabled={!ideas.length}
            >
              Ý tưởng đã lưu
            </Button>
            <Button onClick={() => void requestIdeas()} disabled={Boolean(busy)}>
              {busy === 'ideas' ? <LoaderCircle size={16} className="animate-spin" /> : <Sparkles size={16} />}
              {busy === 'ideas' ? 'Đang đề xuất…' : 'Đề xuất 3 ý tưởng'}
            </Button>
          </div>
        </Card>
      )}

      {step === 1 && (
        <Card className="p-5">
          <div className="mb-5 flex flex-wrap items-start justify-between gap-3">
            <div>
              <h2 className="font-semibold">Chọn và chỉnh sửa ý tưởng</h2>
              <p className="mt-1 text-sm text-muted-foreground">
                Chọn một ý tưởng, sau đó rà soát kịch bản trước khi tạo storyboard.
              </p>
            </div>
            <Button variant="secondary" size="sm" onClick={() => setStep(0)}>
              <ArrowLeft size={15} />
              Thông tin
            </Button>
          </div>
          {ideas.length === 0 ? (
            <EmptyAssistant onBack={() => setStep(0)} />
          ) : (
            <div className="grid gap-4 lg:grid-cols-[minmax(0,0.9fr)_minmax(0,1.1fr)]">
              <div className="space-y-3">
                {ideas.map((idea, index) => (
                  <button
                    type="button"
                    key={idea.id}
                    onClick={() => selectIdea(idea.id)}
                    className={`w-full rounded-lg border p-4 text-left transition-colors ${
                      idea.id === selectedIdeaId
                        ? 'border-primary bg-primary/10'
                        : 'border-border bg-background hover:bg-accent'
                    }`}
                  >
                    <span className="flex items-center justify-between gap-2">
                      <span className="text-sm font-semibold">
                        {index + 1}. {idea.title || 'Ý tưởng'}
                      </span>
                      {idea.id === selectedIdeaId && <Check size={16} className="text-primary" />}
                    </span>
                    {idea.hook && (
                      <span className="mt-2 block text-xs leading-5 text-muted-foreground">
                        Hook: {idea.hook}
                      </span>
                    )}
                    {idea.synopsis && (
                      <span className="mt-2 block text-xs leading-5 text-muted-foreground">
                        {idea.synopsis}
                      </span>
                    )}
                  </button>
                ))}
                <Button
                  variant="outline"
                  className="w-full"
                  onClick={() => void requestIdeas()}
                  disabled={Boolean(busy)}
                >
                  {busy === 'ideas' ? <LoaderCircle size={15} className="animate-spin" /> : <Sparkles size={15} />}
                  Đề xuất lại
                </Button>
              </div>
              <div className="space-y-4">
                {selectedIdea && (
                  <>
                    <div className="rounded-md border border-border bg-background p-4">
                      <p className="text-xs font-medium text-muted-foreground">Phong cách hình ảnh</p>
                      <p className="mt-1 text-sm">{selectedIdea.visual_style || 'Chưa có mô tả.'}</p>
                    </div>
                    <label className="block">
                      <span className="field-label">Kịch bản có thể chỉnh sửa</span>
                      <Textarea
                        className="min-h-64"
                        value={script}
                        onChange={(event) => setScript(event.target.value)}
                        placeholder="Chỉnh sửa kịch bản của ý tưởng đã chọn…"
                      />
                    </label>
                  </>
                )}
              </div>
            </div>
          )}
          <div className="mt-5 flex justify-end">
            <Button
              onClick={() => void requestStoryboard()}
              disabled={!canRequestStoryboard || Boolean(busy)}
            >
              {busy === 'storyboard' ? <LoaderCircle size={16} className="animate-spin" /> : <ArrowRight size={16} />}
              {busy === 'storyboard' ? 'Đang lập storyboard…' : 'Lập storyboard'}
            </Button>
          </div>
        </Card>
      )}

      {step === 2 && (
        <Card className="p-5">
          <div className="mb-5 flex flex-wrap items-start justify-between gap-3">
            <div>
              <h2 className="font-semibold">Duyệt storyboard</h2>
              <p className="mt-1 text-sm text-muted-foreground">
                Xem continuity và chỉnh prompt trước khi chuyển sang dự án sản xuất.
              </p>
            </div>
            <Button variant="secondary" size="sm" onClick={() => setStep(1)}>
              <ArrowLeft size={15} />
              Ý tưởng
            </Button>
          </div>
          {!storyboard ? (
            <EmptyAssistant onBack={() => setStep(0)} />
          ) : (
            <div className="space-y-5">
              {(storyboard.continuity_bible?.length || storyboard.assets?.length) ? (
                <div className="grid gap-4 lg:grid-cols-2">
                  <Card className="bg-background p-4">
                    <h3 className="text-sm font-semibold">Continuity bible</h3>
                    <div className="mt-3 space-y-3">
                      {(storyboard.continuity_bible ?? []).map((item, index) => (
                        <div key={`${item.name}-${index}`} className="text-xs leading-5">
                          <p className="font-medium">{item.name} · {item.kind}</p>
                          <p className="text-muted-foreground">{item.description}</p>
                        </div>
                      ))}
                    </div>
                  </Card>
                  <Card className="bg-background p-4">
                    <h3 className="text-sm font-semibold">Đề xuất ảnh tham chiếu</h3>
                    <div className="mt-3 space-y-3">
                      {(storyboard.assets ?? []).map((asset) => (
                        <div key={asset.id} className="text-xs leading-5">
                          <p className="font-medium">{asset.name}</p>
                          <p className="text-muted-foreground">{asset.description}</p>
                          <p className="mt-1 text-muted-foreground">
                            Từ khóa: {(asset.search_queries ?? []).join(' · ') || 'Chưa có'}
                          </p>
                          {asset.image_prompt && (
                            <p className="mt-1 text-muted-foreground">Prompt ảnh: {asset.image_prompt}</p>
                          )}
                        </div>
                      ))}
                    </div>
                    <p className="mt-3 text-[11px] text-muted-foreground">
                      Đây là gợi ý; client không tự tải ảnh từ Internet.
                    </p>
                  </Card>
                </div>
              ) : null}
              <div className="border-b border-border pb-4">
                <h3 className="text-lg font-semibold">{storyboard.title || 'Storyboard'}</h3>
                <p className="mt-1 text-sm text-muted-foreground">{storyboard.logline}</p>
              </div>
              <div className="space-y-4">
                {storyboard.shots.map((shot, index) => (
                  <Card key={index} className="p-4">
                    <div className="flex items-start gap-3">
                      <span className="flex size-8 shrink-0 items-center justify-center rounded-md bg-primary/15 text-xs font-semibold text-primary">
                        {String(index + 1).padStart(2, '0')}
                      </span>
                      <div className="min-w-0 flex-1">
                        <h4 className="text-sm font-semibold">{shot.summary || `Shot ${index + 1}`}</h4>
                        <p className="mt-1 text-xs leading-5 text-muted-foreground">
                          Hành động: {shot.action || '—'} · Camera: {shot.camera || '—'} · Bối cảnh: {shot.location || '—'}
                        </p>
                      </div>
                    </div>
                    <div className="mt-4 grid gap-3 lg:grid-cols-3">
                      {index === 0 && (
                        <PromptEditor
                          label="Prompt khung đầu"
                          value={shot.start_frame_prompt ?? ''}
                          onChange={(value) => updateStoryboardShot(index, 'start_frame_prompt', value)}
                        />
                      )}
                      {index > 0 && (
                        <div className="rounded-md border border-dashed border-border bg-background p-3 text-xs leading-5 text-muted-foreground">
                          Khung đầu nối từ ảnh cuối shot trước.
                        </div>
                      )}
                      <PromptEditor
                        label="Prompt khung cuối"
                        value={shot.end_frame_prompt ?? ''}
                        onChange={(value) => updateStoryboardShot(index, 'end_frame_prompt', value)}
                      />
                      <PromptEditor
                        label="Prompt chuyển động video"
                        value={shot.video_prompt ?? ''}
                        onChange={(value) => updateStoryboardShot(index, 'video_prompt', value)}
                      />
                    </div>
                  </Card>
                ))}
              </div>
              <div className="flex flex-wrap items-center justify-between gap-3 border-t border-border pt-4">
                <p className="text-xs text-muted-foreground">
                  Dự án sản xuất mới sẽ dùng workflow Video chuyển cảnh.
                </p>
                <Button onClick={() => void exportProject()} disabled={Boolean(busy)}>
                  {busy === 'export' ? <LoaderCircle size={16} className="animate-spin" /> : <ArrowRight size={16} />}
                  {busy === 'export' ? 'Đang tạo dự án…' : 'Tạo dự án sản xuất'}
                </Button>
              </div>
            </div>
          )}
        </Card>
      )}

      {status && (
        <p
          role="status"
          className={`rounded-md border px-3 py-2 text-sm ${
            status.toLowerCase().includes('lỗi') || status.toLowerCase().includes('không')
              ? 'border-red-500/30 bg-red-500/10 text-red-300'
              : 'border-border bg-card text-muted-foreground'
          }`}
        >
          {status}
        </p>
      )}
    </motion.div>
  )
}

function Field({
  label,
  children,
}: {
  label: string
  children: ReactNode
}) {
  return (
    <label className="grid gap-1.5">
      <span className="field-label mb-0">{label}</span>
      {children}
    </label>
  )
}

function PromptEditor({
  label,
  value,
  onChange,
}: {
  label: string
  value: string
  onChange: (value: string) => void
}) {
  return (
    <label className="block">
      <span className="field-label">{label}</span>
      <Textarea
        value={value}
        onChange={(event) => onChange(event.target.value)}
        className="min-h-28 text-xs leading-5"
      />
    </label>
  )
}

function EmptyAssistant({ onBack }: { onBack: () => void }) {
  return (
    <div className="flex flex-col items-center rounded-lg border border-dashed border-border p-8 text-center">
      <p className="text-sm font-medium">Chưa có dữ liệu cho bước này</p>
      <p className="mt-1 text-xs text-muted-foreground">Quay lại bước trước để tiếp tục.</p>
      <Button variant="secondary" size="sm" className="mt-4" onClick={onBack}>
        <ArrowLeft size={14} />
        Quay lại
      </Button>
    </div>
  )
}

function editedStoryboard(storyboard: Storyboard): Storyboard {
  return JSON.parse(JSON.stringify(storyboard)) as Storyboard
}
