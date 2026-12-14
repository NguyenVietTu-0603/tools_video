import { useEffect, useMemo, useState } from 'react'
import {
  AlertCircle,
  ChevronDown,
  CircleDashed,
  Clock3,
  Copy,
  FileImage,
  Film,
  FolderOpen,
  GripVertical,
  Link2,
  ListVideo,
  Play,
  Plus,
  RotateCcw,
  Save,
  Sparkles,
  Upload,
  X,
} from 'lucide-react'
import { motion } from 'motion/react'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import { Input, Textarea } from '@/components/ui/input'
import { StatusBadge, WorkflowBadge } from '@/components/StatusBadge'
import { callBridge, errorMessage } from '@/lib/bridge'
import type {
  Catalog,
  Job,
  OutputFile,
  Project,
  Shot,
  VideoMode,
} from '@/lib/types'
import { statusLabels } from '@/lib/utils'

type Props = {
  project: Project
  job: Job
  outputs: OutputFile[]
  catalog: Catalog
  activeRuns: (number | null)[]
  saving: 'saved' | 'saving' | 'error'
  onChangeJob: (updater: (job: Job) => Job) => void
  onSave: () => Promise<void>
  onRun: () => Promise<void>
  onResume: () => Promise<void>
  onRunShot: (index: number, resume: boolean) => Promise<void>
  onOpenFolder: () => Promise<void>
  onToast: (message: string, type?: 'success' | 'error' | 'info') => void
}

type Rule = Record<string, unknown> & {
  model?: string
  durationSeconds?: number
  resolution?: string
  aspectRatio?: string
}

const videoModeLabels: Record<VideoMode, string> = {
  text_to_video: 'Prompt thành video',
  image_to_video: 'Ảnh tham chiếu + prompt',
  start_end_to_video: 'Ảnh đầu/cuối + prompt',
  edit_start_end_to_video: 'Chỉnh ảnh đầu/cuối + prompt video',
}

const defaultAspects = ['16:9', '9:16', '1:1']

export function WorkspacePage({
  project,
  job,
  outputs,
  catalog,
  activeRuns,
  saving,
  onChangeJob,
  onSave,
  onRun,
  onResume,
  onRunShot,
  onOpenFolder,
  onToast,
}: Props) {
  const [selectedShot, setSelectedShot] = useState(0)
  const [selectedOutput, setSelectedOutput] = useState('')
  const [showLog, setShowLog] = useState(false)
  const [catalogOptions, setCatalogOptions] = useState<{
    models: string[]
    rules: Rule[]
  }>({ models: [], rules: [] })
  const [catalogError, setCatalogError] = useState('')

  const workflow = project.workflow
  const isBatch = workflow === 'batch_video'
  const videoMode = job.video_mode
  const isVideoProject = workflow === 'single_video' || isBatch
  const selected = Math.min(selectedShot, Math.max(0, job.shots.length - 1))
  const currentShot = job.shots[selected]
  const currentOutputs = outputs.filter((item) =>
    item.name.toLowerCase().includes(`shot${selected + 1}`),
  )
  const activeOutput =
    outputs.find((item) => item.path === selectedOutput) ??
    currentOutputs.find((item) => item.kind === 'video') ??
    outputs.find((item) => item.name === 'full.mp4') ??
    null
  const runningAll = activeRuns.includes(null)
  const completedCount = isBatch
    ? job.shots.filter((shot) => shot.status === 'success').length
    : job.status === 'success'
      ? job.shot_count
      : 0

  useEffect(() => {
    let active = true
    callBridge((api) => api.get_catalog_options(workflow, videoMode))
      .then((result) => {
        if (active) {
          setCatalogError('')
          setCatalogOptions(result as { models: string[]; rules: Rule[] })
        }
      })
      .catch((error: unknown) => {
        if (active) setCatalogError(errorMessage(error))
      })
    return () => {
      active = false
    }
  }, [workflow, videoMode, catalog])

  const rulesForModel = useMemo(
    () => catalogOptions.rules.filter((rule) => rule.model === job.model),
    [catalogOptions.rules, job.model],
  )

  useEffect(() => {
    if (!rulesForModel.length) return
    const best = chooseRule(rulesForModel, job)
    if (
      best &&
      (
        `${best.durationSeconds}s` !== job.duration ||
        String(best.resolution ?? '720p') !== job.resolution ||
        !ruleAllowsAspect(best, job.aspect)
      )
    ) {
      onChangeJob((current) => ({
        ...current,
        duration: `${best.durationSeconds ?? 5}s`,
        resolution: String(best.resolution ?? '720p'),
        aspect: best.aspectRatio && best.aspectRatio !== '*'
          ? best.aspectRatio
          : current.aspect,
      }))
    }
  }, [rulesForModel, job.duration, job.resolution, job.aspect, job, onChangeJob])

  const updateShot = (index: number, updater: (shot: Shot) => Shot) => {
    onChangeJob((current) => ({
      ...current,
      shots: current.shots.map((shot, shotIndex) =>
        shotIndex === index ? updater(shot) : shot,
      ),
    }))
  }

  const chooseModel = (label: string) => {
    const model = label.split(' — ', 1)[0].trim()
    const rules = catalogOptions.rules.filter((rule) => rule.model === model)
    const selectedRule = rules.length ? chooseRule(rules, job) : undefined
    onChangeJob((current) => ({
      ...current,
      model,
      duration: selectedRule ? `${selectedRule.durationSeconds ?? 5}s` : current.duration,
      resolution: selectedRule
        ? String(selectedRule.resolution ?? '720p')
        : current.resolution,
      aspect: selectedRule?.aspectRatio && selectedRule.aspectRatio !== '*'
        ? selectedRule.aspectRatio
        : current.aspect,
      shots: current.shots.map((shot) => ({ ...shot, model })),
    }))
  }

  const chooseRuleSetting = (
    field: 'durationSeconds' | 'resolution' | 'aspectRatio',
    value: string,
  ) => {
    const matches = rulesForModel.filter((rule) => {
      if (field === 'durationSeconds') return `${rule.durationSeconds}s` === value
      if (field === 'resolution') return String(rule.resolution ?? '720p') === value
      return rule.aspectRatio === '*' || rule.aspectRatio === value
    })
    const rule = chooseRule(matches, job)
    if (!rule) return
    onChangeJob((current) => ({
      ...current,
      duration: `${rule.durationSeconds ?? 5}s`,
      resolution: String(rule.resolution ?? '720p'),
      aspect: rule.aspectRatio && rule.aspectRatio !== '*'
        ? rule.aspectRatio
        : field === 'aspectRatio' ? value : current.aspect,
    }))
  }

  const pickImages = async (index: number, key: 'start' | 'end') => {
    try {
      const paths = await callBridge((api) => api.select_images())
      if (!paths.length) return
      updateShot(index, (shot) => ({
        ...shot,
        [key]: { ...shot[key], paths },
      }))
    } catch (error) {
      onToast(errorMessage(error), 'error')
    }
  }

  const updateFramePrompt = (
    index: number,
    key: 'start' | 'end',
    prompt: string,
  ) => {
    updateShot(index, (shot) => ({
      ...shot,
      [key]: {
        ...shot[key],
        prompt,
        mode: prompt.trim() ? 'generate' : 'keep',
      },
    }))
  }

  const isShotActive = (index: number) => activeRuns.includes(index)
  const requiresStart = isVideoProject && videoMode !== 'text_to_video'
  const requiresEnd =
    isVideoProject &&
    ['start_end_to_video', 'edit_start_end_to_video'].includes(videoMode)
  const editsFrames = videoMode === 'edit_start_end_to_video'

  const modelOptions = catalogOptions.models.length
    ? catalogOptions.models
    : job.model ? [job.model] : []
  const modelValue =
    modelOptions.find((label) => label === job.model || label.startsWith(`${job.model} —`)) ??
    job.model
  const durationOptions = unique(
    rulesForModel.map((rule) => `${rule.durationSeconds ?? 5}s`),
  )
  const resolutionOptions = unique(
    rulesForModel.map((rule) => String(rule.resolution ?? '720p')),
  )
  const aspectOptions = unique(
    rulesForModel.flatMap((rule) =>
      rule.aspectRatio === '*' || !rule.aspectRatio
        ? defaultAspects
        : [String(rule.aspectRatio)],
    ),
  )
  const progress = job.status === 'success'
    ? 100
    : isBatch && job.shot_count
      ? Math.round((completedCount / job.shot_count) * 100)
      : 0
  const mainRunActive = runningAll || isShotActive(selected)
  const canResume = Boolean(job.run_id) && ['running', 'queued'].includes(job.status)

  return (
    <motion.div
      className="flex min-h-[calc(100vh-7rem)] flex-col gap-4"
      initial={{ opacity: 0, y: 8 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ duration: 0.18 }}
    >
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-2">
            <h1 className="truncate text-lg font-semibold">{project.name}</h1>
            <WorkflowBadge workflow={workflow} />
            <StatusBadge status={job.status} />
          </div>
          <div className="mt-1 flex items-center gap-2 text-xs text-muted-foreground">
            <span>{job.shot_count} {isBatch ? 'video' : 'shot'}</span>
            <span>·</span>
            <span>{saving === 'saving' ? 'Đang lưu…' : saving === 'error' ? 'Lưu chưa thành công' : 'Đã lưu trên thiết bị'}</span>
          </div>
        </div>
        <div className="flex flex-wrap gap-2">
          <Button
            variant="secondary"
            size="sm"
            disabled
            title="Sắp ra mắt"
          >
            <GripVertical size={15} />
            Sắp xếp shot
          </Button>
          <Button
            variant="secondary"
            size="sm"
            disabled
            title="Số lượng shot/video được cố định khi tạo dự án"
          >
            <Plus size={15} />
            Số lượng cố định
          </Button>
          <Button
            variant="outline"
            size="sm"
            onClick={() => void onSave().catch((error: unknown) => onToast(errorMessage(error), 'error'))}
          >
            <Save size={15} />
            Lưu
          </Button>
          <Button variant="ghost" size="sm" onClick={() => void onOpenFolder()}>
            <FolderOpen size={15} />
            Thư mục
          </Button>
        </div>
      </div>

      <div className="grid min-h-0 flex-1 gap-4 xl:grid-cols-[220px_minmax(0,1fr)_290px]">
        <Card className="flex min-h-0 flex-col overflow-hidden">
          <div className="flex items-center justify-between border-b border-border p-4">
            <div>
              <p className="text-sm font-semibold">{isBatch ? 'Danh sách video' : 'Danh sách shot'}</p>
              <p className="mt-1 text-xs text-muted-foreground">
                {completedCount}/{job.shot_count} hoàn thành
              </p>
            </div>
            <ListVideo size={17} className="text-muted-foreground" />
          </div>
          <div className="min-h-0 flex-1 space-y-1 overflow-y-auto p-2">
            {job.shots.map((shot, index) => {
              const status = isShotActive(index) ? 'running' : shot.status
              return (
                <button
                  type="button"
                  key={index}
                  onClick={() => {
                    setSelectedShot(index)
                    setSelectedOutput('')
                  }}
                  className={`relative flex w-full items-center gap-3 rounded-md px-3 py-3 text-left transition-colors ${
                    selected === index
                      ? 'bg-primary/15 text-foreground'
                      : 'text-muted-foreground hover:bg-accent hover:text-foreground'
                  }`}
                >
                  {workflow === 'transition_video' && index > 0 && (
                    <span className="absolute -top-1 left-[23px] h-2 border-l border-dashed border-primary/50" />
                  )}
                  <span className={`flex size-8 shrink-0 items-center justify-center rounded-md text-xs font-semibold ${
                    selected === index ? 'bg-primary text-primary-foreground' : 'bg-muted'
                  }`}>
                    {String(index + 1).padStart(2, '0')}
                  </span>
                  <span className="min-w-0 flex-1">
                    <span className="block truncate text-sm font-medium">
                      {isBatch ? `Video ${index + 1}` : `Shot ${index + 1}`}
                    </span>
                    <span className="mt-0.5 flex items-center gap-1.5 text-[11px]">
                      <StatusDot status={status} />
                      {statusLabels[status] ?? 'Chờ xử lý'}
                    </span>
                  </span>
                  {workflow === 'transition_video' && index > 0 && (
                    <Link2 size={13} className="shrink-0 text-muted-foreground" />
                  )}
                </button>
              )
            })}
          </div>
          <div className="border-t border-border p-3">
            <p className="text-xs leading-5 text-muted-foreground">
              Số lượng được cố định khi tạo dự án.
            </p>
          </div>
        </Card>

        <div className="flex min-w-0 flex-col gap-4">
          {isBatch ? (
            <Card className="space-y-4 p-4">
              <div className="flex items-center justify-between">
                <div>
                  <p className="text-sm font-semibold">Tất cả video</p>
                  <p className="mt-1 text-xs text-muted-foreground">
                    {completedCount}/{job.shot_count} video hoàn thành
                  </p>
                </div>
                <Film size={17} className="text-muted-foreground" />
              </div>
              <div className="grid gap-3 sm:grid-cols-2 2xl:grid-cols-3">
                {job.shots.map((shot, index) => {
                  const videoOutput = outputs.find(
                    (output) =>
                      output.kind === 'video' &&
                      output.name === `shot${index + 1}_video.mp4`,
                  )
                  const status = isShotActive(index) ? 'running' : shot.status
                  return (
                    <div
                      key={videoOutput?.path ?? index}
                      className="overflow-hidden rounded-lg border border-border bg-background"
                    >
                      <div className="flex items-center justify-between gap-2 border-b border-border px-3 py-2">
                        <p className="text-sm font-medium">Video {index + 1}</p>
                        <span className="flex items-center gap-1.5 text-[11px] text-muted-foreground">
                          <StatusDot status={status} />
                          {statusLabels[status] ?? 'Chờ xử lý'}
                        </span>
                      </div>
                      {videoOutput ? (
                        <video
                          className="aspect-video w-full bg-black object-contain"
                          src={videoOutput.url}
                          controls
                          playsInline
                          preload="metadata"
                          aria-label={`Xem video ${index + 1}`}
                        />
                      ) : (
                        <div className="flex aspect-video flex-col items-center justify-center gap-2 bg-black/30 text-center text-muted-foreground">
                          <Film size={22} />
                          <p className="text-xs">
                            {status === 'running' ? 'Đang tạo video…' : 'Chưa có video'}
                          </p>
                        </div>
                      )}
                    </div>
                  )
                })}
              </div>
            </Card>
          ) : (
            <Card className="overflow-hidden">
              <div className="flex items-center justify-between border-b border-border px-4 py-3">
                <div>
                  <p className="text-sm font-medium">Shot {selected + 1}</p>
                  <p className="text-xs text-muted-foreground">
                    {activeOutput?.name ?? 'Preview và ảnh tham chiếu'}
                  </p>
                </div>
                {activeOutput && (
                  <Badge className="border-border bg-muted text-muted-foreground">
                    {activeOutput.kind === 'video' ? 'Video' : 'Ảnh'}
                  </Badge>
                )}
              </div>
              <div className="flex min-h-56 items-center justify-center bg-black/40 p-3 md:min-h-[300px]">
                {activeOutput?.kind === 'video' ? (
                  <video
                    key={activeOutput.url}
                    className="max-h-[440px] w-full rounded-md object-contain"
                    src={activeOutput.url}
                    controls
                    playsInline
                    preload="metadata"
                  />
                ) : activeOutput?.kind === 'image' ? (
                  <img
                    className="max-h-[440px] max-w-full rounded-md object-contain"
                    src={activeOutput.url}
                    alt={activeOutput.name}
                  />
                ) : currentShot?.start.paths[0] ? (
                  <ReferenceImage
                    path={currentShot.start.paths[0]}
                    alt={`Ảnh tham chiếu shot ${selected + 1}`}
                    onError={onToast}
                  />
                ) : (
                  <div className="flex flex-col items-center gap-3 text-center text-muted-foreground">
                    <div className="rounded-full bg-muted p-4">
                      <Film size={26} />
                    </div>
                    <div>
                      <p className="text-sm font-medium text-foreground">Chưa có nội dung xem trước</p>
                      <p className="mt-1 text-xs">Kết quả được hiển thị tại đây sau khi server hoàn tất.</p>
                    </div>
                  </div>
                )}
              </div>
              {outputs.length > 0 && (
                <div className="flex gap-2 overflow-x-auto border-t border-border p-3">
                  {outputs.map((output) => (
                    <button
                      type="button"
                      key={output.path}
                      onClick={() => setSelectedOutput(output.path)}
                      className={`flex shrink-0 items-center gap-2 rounded-md border px-3 py-2 text-xs ${
                        activeOutput?.path === output.path
                          ? 'border-primary bg-primary/10 text-foreground'
                          : 'border-border bg-background text-muted-foreground hover:bg-accent'
                      }`}
                    >
                      {output.kind === 'video' ? <Film size={14} /> : <FileImage size={14} />}
                      <span className="max-w-40 truncate">{output.name}</span>
                    </button>
                  ))}
                </div>
              )}
            </Card>
          )}

          <Card className="space-y-4 p-4">
            <div className="flex items-center justify-between">
              <div>
                <p className="text-sm font-semibold">Prompt và ảnh đầu vào</p>
                <p className="mt-1 text-xs text-muted-foreground">
                  Thay đổi được tự lưu vào project.
                </p>
              </div>
              {workflow === 'transition_video' && selected > 0 && (
                <Badge className="border-blue-500/30 bg-blue-500/10 text-blue-300">
                  <Link2 size={12} />
                  Nối từ shot trước
                </Badge>
              )}
            </div>

            {workflow === 'transition_video' ? (
              <>
                {selected === 0 ? (
                  <FrameEditor
                    title="Ảnh đầu"
                    frame={currentShot.start}
                    canSelect
                    showPrompt
                    onPick={() => void pickImages(selected, 'start')}
                    onRemove={(path) =>
                      updateShot(selected, (shot) => ({
                        ...shot,
                        start: { ...shot.start, paths: shot.start.paths.filter((item) => item !== path) },
                      }))
                    }
                    onPrompt={(value) => updateFramePrompt(selected, 'start', value)}
                    onToast={onToast}
                  />
                ) : (
                  <div className="rounded-md border border-dashed border-border bg-background p-3 text-sm text-muted-foreground">
                    Ảnh đầu được lấy tự động từ ảnh cuối Shot {selected}.
                  </div>
                )}
                <FrameEditor
                  title="Ảnh cuối"
                  frame={currentShot.end}
                  canSelect
                  showPrompt
                  onPick={() => void pickImages(selected, 'end')}
                  onRemove={(path) =>
                    updateShot(selected, (shot) => ({
                      ...shot,
                      end: { ...shot.end, paths: shot.end.paths.filter((item) => item !== path) },
                    }))
                  }
                  onPrompt={(value) => updateFramePrompt(selected, 'end', value)}
                  onToast={onToast}
                />
              </>
            ) : (
              <>
                {requiresStart && (
                  <FrameEditor
                    title="Ảnh tham chiếu đầu"
                    frame={currentShot.start}
                    canSelect
                    showPrompt={editsFrames}
                    onPick={() => void pickImages(selected, 'start')}
                    onRemove={(path) =>
                      updateShot(selected, (shot) => ({
                        ...shot,
                        start: { ...shot.start, paths: shot.start.paths.filter((item) => item !== path) },
                      }))
                    }
                    onPrompt={(value) => updateFramePrompt(selected, 'start', value)}
                    onToast={onToast}
                  />
                )}
                {requiresEnd && (
                  <FrameEditor
                    title="Ảnh tham chiếu cuối"
                    frame={currentShot.end}
                    canSelect
                    showPrompt={editsFrames}
                    onPick={() => void pickImages(selected, 'end')}
                    onRemove={(path) =>
                      updateShot(selected, (shot) => ({
                        ...shot,
                        end: { ...shot.end, paths: shot.end.paths.filter((item) => item !== path) },
                      }))
                    }
                    onPrompt={(value) => updateFramePrompt(selected, 'end', value)}
                    onToast={onToast}
                  />
                )}
              </>
            )}

            {currentShot.reference_suggestions.length > 0 && (
              <details className="rounded-md border border-border bg-background p-3">
                <summary className="cursor-pointer text-xs font-medium text-muted-foreground">
                  Gợi ý ảnh tham chiếu từ storyboard
                </summary>
                <div className="mt-3 space-y-3">
                  {currentShot.reference_suggestions.map((suggestion, index) => (
                    <div key={`${suggestion.name}-${index}`} className="text-xs">
                      <p className="font-medium text-foreground">{suggestion.name}</p>
                      <p className="mt-1 text-muted-foreground">{suggestion.description}</p>
                      <p className="mt-1 text-muted-foreground">
                        Từ khóa: {suggestion.search_queries.join(' · ') || 'Chưa có'}
                      </p>
                    </div>
                  ))}
                  <p className="text-[11px] text-muted-foreground">
                    Gợi ý chỉ cung cấp từ khóa; client chưa tự tìm hoặc tải ảnh.
                  </p>
                </div>
              </details>
            )}

            <label className="block">
              <span className="field-label">Prompt video</span>
              <Textarea
                value={currentShot.video_prompt}
                onChange={(event) =>
                  updateShot(selected, (shot) => ({
                    ...shot,
                    video_prompt: event.target.value,
                  }))
                }
                placeholder="Mô tả chuyển động, hành động và nội dung video…"
                className="min-h-28"
              />
            </label>

            {isBatch && (
              <div className="flex flex-wrap items-center gap-2 border-t border-border pt-3">
                <Button
                  onClick={() => void onRunShot(selected, false)}
                  disabled={isShotActive(selected)}
                >
                  <Play size={15} />
                  {['success', 'needs_edit'].includes(currentShot.status)
                    ? 'Tạo lại video'
                    : 'Tạo video'}
                </Button>
                {['running', 'queued'].includes(currentShot.status) && currentShot.run_id && (
                  <Button
                    variant="secondary"
                    onClick={() => void onRunShot(selected, true)}
                    disabled={isShotActive(selected)}
                  >
                    <RotateCcw size={15} />
                    Tiếp tục
                  </Button>
                )}
                <Button
                  variant="outline"
                  disabled
                  title="Tạm dừng tác vụ chưa được hỗ trợ bởi server."
                >
                  <CircleDashed size={15} />
                  Tạm dừng · Sắp ra mắt
                </Button>
              </div>
            )}
          </Card>

          <Card className="overflow-hidden">
            <button
              type="button"
              className="flex w-full items-center justify-between px-4 py-3 text-left"
              onClick={() => setShowLog((value) => !value)}
              aria-expanded={showLog}
            >
              <span className="flex items-center gap-2">
                <Clock3 size={15} className="text-muted-foreground" />
                <span className="text-sm font-medium">Nhật ký tác vụ</span>
                <span className="text-xs text-muted-foreground">{job.log.length}</span>
              </span>
              <ChevronDown size={16} className={`transition-transform ${showLog ? 'rotate-180' : ''}`} />
            </button>
            {showLog && (
              <div className="max-h-52 overflow-y-auto border-t border-border bg-background p-3 font-mono text-xs">
                {job.log.length ? (
                  <div className="space-y-2">
                    {job.log.map((line, index) => (
                      <p key={`${index}-${line}`} className="break-words text-muted-foreground">
                        {line}
                      </p>
                    ))}
                  </div>
                ) : (
                  <p className="text-muted-foreground">Chưa có nhật ký.</p>
                )}
              </div>
            )}
            {showLog && job.log.length > 0 && (
              <div className="flex justify-end border-t border-border px-3 py-2">
                <Button
                  variant="ghost"
                  size="sm"
                  onClick={() => {
                    void navigator.clipboard.writeText(job.log.join('\n'))
                      .then(() => onToast('Đã sao chép nhật ký.', 'success'))
                      .catch(() => onToast('Không sao chép được nhật ký.', 'error'))
                  }}
                >
                  <Copy size={14} />
                  Sao chép
                </Button>
              </div>
            )}
          </Card>
        </div>

        <aside className="flex min-h-0 flex-col gap-4">
          <Card className="p-4">
            <div className="mb-4 flex items-center justify-between">
              <div>
                <h2 className="text-sm font-semibold">Cấu hình video</h2>
                <p className="mt-1 text-xs text-muted-foreground">Tùy chọn lấy từ catalog server.</p>
              </div>
              <Sparkles size={16} className="text-primary" />
            </div>

            <div className="space-y-4">
              <label className="block">
                <span className="field-label">Model</span>
                <select
                  className="h-10 w-full rounded-md border border-input bg-background px-3 text-sm text-foreground outline-none focus-visible:ring-2 focus-visible:ring-ring disabled:opacity-50"
                  value={modelValue}
                  disabled={!catalogOptions.models.length}
                  onChange={(event) => chooseModel(event.target.value)}
                >
                  {modelOptions.length === 0 && <option value="">Kết nối để tải catalog</option>}
                  {modelOptions.map((model) => <option key={model} value={model}>{model}</option>)}
                </select>
              </label>

              {isVideoProject && (
                <div className="rounded-md border border-border bg-background p-3">
                  <p className="text-xs font-medium">Chế độ dự án</p>
                  <p className="mt-1 text-xs text-muted-foreground">
                    {videoModeLabels[videoMode]}
                  </p>
                  <p className="mt-1 text-[11px] text-muted-foreground">
                    Cố định khi tạo dự án.
                  </p>
                </div>
              )}

              <SelectSetting
                label="Thời lượng"
                value={job.duration}
                options={durationOptions}
                disabled={!durationOptions.length}
                onChange={(value) => chooseRuleSetting('durationSeconds', value)}
              />
              <SelectSetting
                label="Tỉ lệ khung hình"
                value={job.aspect}
                options={aspectOptions}
                disabled={!aspectOptions.length}
                onChange={(value) => chooseRuleSetting('aspectRatio', value)}
              />
              <SelectSetting
                label="Độ phân giải"
                value={job.resolution}
                options={resolutionOptions}
                disabled={!resolutionOptions.length}
                onChange={(value) => chooseRuleSetting('resolution', value)}
              />
            </div>

            {catalogError && (
              <p className="mt-3 flex items-start gap-2 text-xs text-amber-300">
                <AlertCircle size={14} className="mt-0.5 shrink-0" />
                {catalogError}
              </p>
            )}
            {!catalogOptions.models.length && (
              <p className="mt-3 text-xs text-muted-foreground">
                Kết nối server để tải danh sách model và cấu hình được hỗ trợ.
              </p>
            )}
          </Card>

          <Card className="p-4">
            <div className="flex items-center justify-between">
              <h2 className="text-sm font-semibold">Tiến trình</h2>
              <StatusBadge status={job.status} />
            </div>
            <div className="mt-4 flex items-end justify-between">
              <span className="text-2xl font-semibold">{progress}%</span>
              <span className="text-xs text-muted-foreground">
                {completedCount}/{job.shot_count} hoàn thành
              </span>
            </div>
            <div className="mt-2 h-1.5 overflow-hidden rounded-full bg-muted">
              <div
                className={`h-full rounded-full bg-primary transition-all duration-500 ${job.status === 'running' && !isBatch ? 'animate-pulse' : ''}`}
                style={{ width: `${progress}%` }}
              />
            </div>
            <p className="mt-3 min-h-5 text-xs text-muted-foreground">
              {job.current_step || (job.status === 'running' ? 'Server đang xử lý tác vụ.' : 'Sẵn sàng chạy khi input hợp lệ.')}
            </p>
          </Card>

          {!isBatch && (
            <Card className="mt-auto space-y-2 p-4">
              <Button
                className="w-full"
                disabled={mainRunActive || !job.shots.length}
                onClick={() => void (canResume ? onResume() : onRun())}
              >
                {mainRunActive ? (
                  <CircleDashed size={16} className="animate-spin" />
                ) : canResume ? (
                  <RotateCcw size={16} />
                ) : job.status === 'success' || job.status === 'failed' ? (
                  <RotateCcw size={16} />
                ) : (
                  <Play size={16} />
                )}
                {mainRunActive
                  ? 'Đang xử lý…'
                  : canResume
                    ? 'Tiếp tục lượt'
                    : job.status === 'success' || job.status === 'failed'
                      ? 'Tạo lại'
                      : workflow === 'single_video' ? 'Tạo video' : 'Chạy chuỗi'}
              </Button>
              <Button
                variant="outline"
                className="w-full"
                disabled
                title="Server hiện chưa hỗ trợ tạm dừng tác vụ."
              >
                <CircleDashed size={15} />
                Tạm dừng · Sắp ra mắt
              </Button>
              <p className="text-center text-[11px] leading-5 text-muted-foreground">
                Ảnh đầu vào và cấu hình sẽ được rà soát trước khi gửi.
              </p>
            </Card>
          )}

          {isBatch && (
            <Card className="mt-auto p-4">
              <div className="flex items-start gap-2">
                <AlertCircle size={15} className="mt-0.5 shrink-0 text-muted-foreground" />
                <p className="text-xs leading-5 text-muted-foreground">
                  Mỗi video có lượt chạy riêng. Có thể chạy nhiều video đồng thời; thao tác hàng loạt hiện chưa hỗ trợ.
                </p>
              </div>
              <Button className="mt-3 w-full" variant="outline" disabled title="Sắp ra mắt">
                Chạy hàng loạt · Sắp ra mắt
              </Button>
            </Card>
          )}
        </aside>
      </div>
    </motion.div>
  )
}

function FrameEditor({
  title,
  frame,
  canSelect,
  showPrompt,
  onPick,
  onRemove,
  onPrompt,
  onToast,
}: {
  title: string
  frame: Shot['start']
  canSelect: boolean
  showPrompt: boolean
  onPick: () => void
  onRemove: (path: string) => void
  onPrompt: (prompt: string) => void
  onToast: (message: string, type?: 'success' | 'error' | 'info') => void
}) {
  return (
    <div className="rounded-md border border-border bg-background p-3">
      <div className="flex items-center justify-between gap-3">
        <span className="text-xs font-medium">{title}</span>
        {canSelect && (
          <Button variant="outline" size="sm" onClick={onPick}>
            <Upload size={14} />
            Thêm ảnh
          </Button>
        )}
      </div>
      {frame.paths.length > 0 ? (
        <div className="mt-3 flex flex-wrap gap-2">
          {frame.paths.map((path) => (
            <div key={path} className="group relative size-16 overflow-hidden rounded border border-border bg-muted">
              <ReferenceImage
                path={path}
                alt={path.split(/[\\/]/).pop() ?? title}
                onError={onToast}
              />
              <button
                type="button"
                className="absolute right-0.5 top-0.5 rounded bg-black/75 p-1 text-white opacity-0 transition-opacity group-hover:opacity-100 focus:opacity-100"
                onClick={() => onRemove(path)}
                aria-label={`Xóa ${path.split(/[\\/]/).pop()}`}
              >
                <X size={12} />
              </button>
            </div>
          ))}
        </div>
      ) : (
        <p className="mt-2 text-xs text-muted-foreground">
          {canSelect ? 'Chưa chọn ảnh tham chiếu.' : 'Ảnh được liên kết tự động.'}
        </p>
      )}
      {showPrompt && (
        <label className="mt-3 block">
          <span className="field-label">Prompt chỉnh/tạo ảnh</span>
          <Input
            value={frame.prompt}
            onChange={(event) => onPrompt(event.target.value)}
            placeholder="Nhập prompt cho khung hình…"
          />
        </label>
      )}
    </div>
  )
}

function ReferenceImage({
  path,
  alt,
  onError,
}: {
  path: string
  alt: string
  onError: (message: string, type?: 'success' | 'error' | 'info') => void
}) {
  const [src, setSrc] = useState('')
  useEffect(() => {
    let active = true
    callBridge((api) => api.media_url(path))
      .then((url) => {
        if (active) setSrc(url)
      })
      .catch((error: unknown) => onError(errorMessage(error), 'error'))
    return () => {
      active = false
    }
  }, [path, onError])
  return src ? (
    <img src={src} alt={alt} loading="lazy" className="h-full w-full object-cover" />
  ) : (
    <div className="flex h-full w-full items-center justify-center text-muted-foreground">
      <FileImage size={18} />
    </div>
  )
}

function SelectSetting({
  label,
  value,
  options,
  disabled,
  onChange,
}: {
  label: string
  value: string
  options: string[]
  disabled: boolean
  onChange: (value: string) => void
}) {
  return (
    <label className="block">
      <span className="field-label">{label}</span>
      <select
        className="h-10 w-full rounded-md border border-input bg-background px-3 text-sm text-foreground outline-none focus-visible:ring-2 focus-visible:ring-ring disabled:opacity-50"
        value={value}
        disabled={disabled}
        onChange={(event) => onChange(event.target.value)}
      >
        {options.length === 0 && <option value={value}>{value || 'Chưa có dữ liệu'}</option>}
        {!options.includes(value) && options.length > 0 && (
          <option value={value}>{value} · không còn khả dụng</option>
        )}
        {options.map((option) => <option key={option} value={option}>{option}</option>)}
      </select>
    </label>
  )
}

function StatusDot({ status }: { status: string }) {
  const color =
    status === 'success' ? 'bg-emerald-400'
      : status === 'running' || status === 'queued' ? 'bg-blue-400'
        : status === 'failed' ? 'bg-red-400'
          : status === 'needs_edit' ? 'bg-amber-400'
            : 'bg-muted-foreground'
  return <span className={`size-1.5 rounded-full ${color}`} />
}

function unique(values: string[]) {
  return [...new Set(values)]
}

function chooseRule(rules: Rule[], job: Job) {
  return [...rules].sort((a, b) => scoreRule(b, job) - scoreRule(a, job))[0]
}

function scoreRule(rule: Rule, job: Job) {
  let score = 0
  if (`${rule.durationSeconds}s` === job.duration) score += 20
  if (String(rule.resolution ?? '720p') === job.resolution) score += 20
  if (ruleAllowsAspect(rule, job.aspect)) score += 20
  return score
}

function ruleAllowsAspect(rule: Rule, aspect: string) {
  return !rule.aspectRatio || rule.aspectRatio === '*' || rule.aspectRatio === aspect
}
