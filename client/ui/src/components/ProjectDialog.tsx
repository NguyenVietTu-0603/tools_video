import { useState } from 'react'
import { ArrowRight, Film, Layers3, Sparkles, WandSparkles, X } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import type { CreateProjectInput, VideoMode, Workflow } from '@/lib/types'
import { workflowLabels } from '@/lib/utils'

const workflows: {
  id: Workflow
  description: string
  icon: typeof Film
  available: boolean
}[] = [
  {
    id: 'transition_video',
    description: 'Tạo chuỗi shot liên kết khung hình.',
    icon: Layers3,
    available: true,
  },
  {
    id: 'single_video',
    description: 'Tạo một video với input tùy chọn.',
    icon: Film,
    available: true,
  },
  {
    id: 'batch_video',
    description: 'Tạo từng video độc lập hoặc song song.',
    icon: WandSparkles,
    available: true,
  },
  {
    id: 'ai_video',
    description: 'Lập ý tưởng, kịch bản và storyboard.',
    icon: Sparkles,
    available: true,
  },
  {
    id: 'youtube_production',
    description: 'Quy trình sản xuất YouTube từ nội dung đến gói hậu kỳ.',
    icon: Sparkles,
    available: true,
  },
  {
    id: 'image',
    description: 'Workflow này chưa được hỗ trợ.',
    icon: Film,
    available: false,
  },
]

const modes: { id: VideoMode; label: string }[] = [
  { id: 'text_to_video', label: 'Prompt thành video' },
  { id: 'image_to_video', label: 'Ảnh tham chiếu + prompt' },
  { id: 'start_end_to_video', label: 'Ảnh đầu/cuối + prompt' },
  {
    id: 'edit_start_end_to_video',
    label: 'Chỉnh ảnh đầu/cuối + prompt video',
  },
]

type Props = {
  open: boolean
  onClose: () => void
  onCreate: (input: CreateProjectInput) => Promise<void>
  initialWorkflow?: Workflow
}

export function ProjectDialog({
  open,
  onClose,
  onCreate,
  initialWorkflow = 'transition_video',
}: Props) {
  const [name, setName] = useState('')
  const [workflow, setWorkflow] = useState<Workflow>(initialWorkflow)
  const [shotCount, setShotCount] = useState(5)
  const [videoMode, setVideoMode] = useState<VideoMode>('text_to_video')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  if (!open) return null

  const submit = async () => {
    const trimmed = name.trim()
    if (!trimmed) {
      setError('Nhập tên dự án.')
      return
    }
    if (
      workflow !== 'ai_video' &&
      workflow !== 'youtube_production' &&
      (!Number.isInteger(shotCount) || shotCount < 1 || shotCount > 10)
    ) {
      setError('Số shot/video phải từ 1 đến 10.')
      return
    }
    setError('')
    setBusy(true)
    try {
      await onCreate({
        name: trimmed,
        workflow,
        shot_count: workflow === 'single_video'
          ? 1
          : workflow === 'youtube_production' ? 0
            : workflow === 'ai_video' ? 5 : shotCount,
        video_mode: videoMode,
      })
      setName('')
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'Không tạo được dự án.')
    } finally {
      setBusy(false)
    }
  }

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 p-5 backdrop-blur-sm"
      onMouseDown={(event) => {
        if (event.target === event.currentTarget) onClose()
      }}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-labelledby="create-project-title"
        className="max-h-[92vh] w-full max-w-3xl overflow-y-auto rounded-xl border border-border bg-card shadow-2xl"
      >
        <div className="flex items-start justify-between border-b border-border p-6">
          <div>
            <h2 id="create-project-title" className="text-xl font-semibold">
              Tạo dự án mới
            </h2>
            <p className="mt-1 text-sm text-muted-foreground">
              {workflow === 'ai_video'
                ? 'Nhập tên dự án. Kịch bản và số shot được thiết lập trong project.'
                : workflow === 'youtube_production'
                  ? 'Nhập tên project; thông tin sản xuất sẽ được nhập sau khi tạo.'
                : 'Chọn workflow và cấu hình trước khi bắt đầu.'}
            </p>
          </div>
          <Button variant="ghost" size="icon" aria-label="Đóng" onClick={onClose}>
            <X size={18} />
          </Button>
        </div>
        <div className="space-y-6 p-6">
          <label className="block">
            <span className="field-label">Tên dự án</span>
            <Input
              autoFocus
              maxLength={100}
              placeholder="Ví dụ: Video giới thiệu sản phẩm"
              value={name}
              onChange={(event) => setName(event.target.value)}
              onKeyDown={(event) => {
                if (event.key === 'Enter') void submit()
              }}
            />
          </label>

          <fieldset>
            <legend className="field-label">Chọn workflow</legend>
            <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
              {workflows.map(({ id, description, icon: Icon, available }) => {
                const selected = workflow === id
                return (
                  <button
                    key={id}
                    type="button"
                    disabled={!available}
                    onClick={() => {
                      setWorkflow(id)
                      setError('')
                    }}
                    className={`relative rounded-lg border p-4 text-left transition-colors ${
                      selected
                        ? 'border-primary bg-primary/10'
                        : 'border-border bg-background hover:bg-accent'
                    } disabled:cursor-not-allowed disabled:opacity-50`}
                  >
                    <span className="flex items-center justify-between">
                      <Icon size={18} className={selected ? 'text-primary' : 'text-muted-foreground'} />
                      {!available && (
                        <span className="text-[10px] font-semibold uppercase tracking-wide text-muted-foreground">
                          Sắp ra mắt
                        </span>
                      )}
                    </span>
                    <span className="mt-3 block text-sm font-medium">
                      {workflowLabels[id]}
                    </span>
                    <span className="mt-1 block text-xs leading-5 text-muted-foreground">
                      {description}
                    </span>
                  </button>
                )
              })}
            </div>
          </fieldset>

          {workflow === 'single_video' ? (
            <div className="rounded-lg border border-border bg-background p-4">
              <span className="text-sm font-medium">Số lượng video: 1</span>
              <p className="mt-1 text-xs text-muted-foreground">
                Video đơn chỉ gồm một video.
              </p>
            </div>
          ) : workflow !== 'ai_video' && workflow !== 'youtube_production' ? (
            <label className="block max-w-xs">
              <span className="field-label">
                {workflow === 'batch_video' ? 'Số video' : 'Số shot'}
              </span>
              <Input
                type="number"
                min={1}
                max={10}
                value={shotCount}
                onChange={(event) => setShotCount(Number(event.target.value))}
              />
              <span className="mt-1 block text-xs text-muted-foreground">
                Từ 1 đến 10. Số lượng được cố định sau khi tạo.
              </span>
            </label>
          ) : null}

          {(workflow === 'single_video' || workflow === 'batch_video') && (
            <label className="block">
              <span className="field-label">Chế độ tạo video</span>
              <select
                className="h-10 w-full rounded-md border border-input bg-background px-3 text-sm text-foreground outline-none focus-visible:ring-2 focus-visible:ring-ring"
                value={videoMode}
                onChange={(event) => setVideoMode(event.target.value as VideoMode)}
              >
                {modes.map((mode) => (
                  <option key={mode.id} value={mode.id}>
                    {mode.label}
                  </option>
                ))}
              </select>
              <span className="mt-1 block text-xs text-muted-foreground">
                Chế độ này không đổi được sau khi tạo dự án.
              </span>
            </label>
          )}

          {workflow === 'ai_video' && (
            <div className="rounded-lg border border-border bg-background p-4 text-sm text-muted-foreground">
              Sau khi tạo project, bạn sẽ nhập thông tin video và số shot, tạo ý tưởng rồi chỉnh sửa kịch bản trước khi lập storyboard.
            </div>
          )}
          {workflow === 'youtube_production' && (
            <div className="rounded-lg border border-border bg-background p-4 text-sm text-muted-foreground">
              Project mới bắt đầu ở bước thiết lập. Các giai đoạn tiếp theo chỉ mở sau khi bạn duyệt giai đoạn hiện tại.
            </div>
          )}

          {error && (
            <p role="alert" className="rounded-md border border-destructive/40 bg-destructive/10 px-3 py-2 text-sm text-red-300">
              {error}
            </p>
          )}
        </div>
        <div className="flex justify-end gap-2 border-t border-border p-5">
          <Button variant="secondary" onClick={onClose} disabled={busy}>
            Hủy
          </Button>
          <Button onClick={() => void submit()} disabled={busy}>
            {busy ? 'Đang tạo…' : 'Tạo dự án'}
            {!busy && <ArrowRight size={16} />}
          </Button>
        </div>
      </div>
    </div>
  )
}
