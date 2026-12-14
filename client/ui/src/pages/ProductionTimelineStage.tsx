import { useState } from 'react'
import { Check, Captions, Clock, FileText, Plus } from 'lucide-react'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import { Input, Textarea } from '@/components/ui/input'
import { callBridge, errorMessage } from '@/lib/bridge'
import type { ProductionProjectState, Project } from '@/lib/types'

type Props = {
  project: Project
  production: ProductionProjectState
  onProductionUpdated: (production: ProductionProjectState) => void
  onToast: (message: string, type?: 'success' | 'error' | 'info') => void
}

export function ProductionTimelineStage({
  project,
  production,
  onProductionUpdated,
  onToast,
}: Props) {
  const [busy, setBusy] = useState<string | null>(null)
  const [srtDraft, setSrtDraft] = useState('')
  const m9 = production.m9
  const status = production.stage_status.subtitle_timeline

  const run = async (
    key: string,
    fn: () => Promise<ProductionProjectState>,
    message?: string,
  ) => {
    setBusy(key)
    try {
      const updated = await fn()
      onProductionUpdated(updated)
      if (message) onToast(message, 'success')
    } catch (error) {
      onToast(errorMessage(error), 'error')
    } finally {
      setBusy(null)
    }
  }

  const updateSubtitle = (index: number, patch: Partial<{ start_seconds: number; end_seconds: number; text: string }>) => {
    const next = m9.subtitles.map((item, itemIndex) => (
      itemIndex === index ? { ...item, ...patch } : item
    ))
    void run(
      `sub-${index}`,
      () => callBridge((api) => api.update_production_subtitles(project.folder, next)),
      'Đã lưu phụ đề.',
    )
  }

  return (
    <div className="space-y-5">
      <Card className="space-y-4 p-5">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <h2 className="font-semibold">Phụ đề &amp; timeline</h2>
            <p className="mt-1 max-w-2xl text-sm leading-6 text-muted-foreground">
              Kết hợp video, voice-over và phụ đề thành timeline theo thứ tự Scene/Shot
              thực tế. Có thể chỉnh sửa phụ đề hoặc import SRT.
            </p>
          </div>
          <Badge className={status === 'approved' ? 'border-emerald-500/30 bg-emerald-500/10 text-emerald-300' : 'border-border bg-muted text-muted-foreground'}>
            {status === 'approved' ? 'Đã duyệt' : status === 'processing' ? 'Đang xử lý' : 'Chờ duyệt'}
          </Badge>
        </div>
        <div className="flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
          <Clock size={13} />
          <span>{Math.round(m9.timeline.duration_seconds)}s</span>
          <span>·</span>
          <span>{m9.timeline.tracks.length} track</span>
          <span>·</span>
          <span>{m9.subtitles.length} phụ đề</span>
        </div>
        <div className="flex flex-wrap gap-2 border-t border-border pt-4">
          <Button
            disabled={Boolean(busy)}
            onClick={() => void run(
              'timeline',
              () => callBridge((api) => api.build_production_timeline(project.folder)),
              'Đã tạo timeline.',
            )}
          >
            <Clock size={15} />
            Tạo timeline
          </Button>
          <Button
            variant="secondary"
            disabled={Boolean(busy)}
            onClick={() => void run(
              'subtitles',
              () => callBridge((api) => api.generate_production_subtitles(project.folder)),
              'Đã tạo phụ đề.',
            )}
          >
            <Captions size={15} />
            Tạo phụ đề từ kịch bản
          </Button>
          <Button
            disabled={Boolean(busy) || status === 'approved' || !m9.timeline.tracks.length}
            onClick={() => void run(
              'approve',
              () => callBridge((api) => api.approve_production_stage(project.folder, 'subtitle_timeline')),
              'Phụ đề & timeline đã được duyệt.',
            )}
          >
            <Check size={15} />
            Duyệt
          </Button>
        </div>
      </Card>

      <Card className="space-y-2 p-4">
        <h3 className="text-sm font-semibold">Timeline</h3>
        {!m9.timeline.tracks.length && (
          <p className="py-4 text-center text-xs text-muted-foreground">
            Chưa có timeline. Bấm “Tạo timeline”.
          </p>
        )}
        {m9.timeline.tracks.map((track) => (
          <div key={track.id} className="space-y-1 rounded-md border border-border bg-background p-2">
            <p className="text-xs font-medium">{track.name} · {track.kind}</p>
            {track.items.map((item) => (
              <div key={item.id} className="flex items-center justify-between text-xs text-muted-foreground">
                <span className="truncate">{item.title ?? item.label ?? item.path ?? item.id}</span>
                <span className="shrink-0">{item.start_seconds.toFixed(1)}s → {item.end_seconds.toFixed(1)}s</span>
              </div>
            ))}
          </div>
        ))}
      </Card>

      <Card className="space-y-2 p-4">
        <h3 className="flex items-center gap-2 text-sm font-semibold">
          <FileText size={15} />
          Phụ đề
        </h3>
        {m9.subtitles.map((subtitle, index) => (
          <SubtitleRow
            key={index}
            index={index}
            start={subtitle.start_seconds}
            end={subtitle.end_seconds}
            text={subtitle.text}
            busy={Boolean(busy)}
            onSave={(patch) => updateSubtitle(index, patch)}
          />
        ))}
        <div className="mt-3 space-y-2 border-t border-border pt-3">
          <p className="text-xs font-medium">Import SRT</p>
          <Textarea
            className="min-h-24 font-mono text-xs"
            value={srtDraft}
            placeholder={'1\n00:00:00,000 --> 00:00:02,000\nXin chào'}
            onChange={(event) => setSrtDraft(event.target.value)}
          />
          <Button
            size="sm"
            variant="secondary"
            disabled={Boolean(busy) || !srtDraft.trim()}
            onClick={() => void run(
              'import-srt',
              () => callBridge((api) => api.update_production_subtitles(project.folder, null, srtDraft)),
              'Đã import SRT.',
            )}
          >
            <Plus size={14} />
            Import SRT
          </Button>
        </div>
      </Card>
    </div>
  )
}

function SubtitleRow({
  index,
  start,
  end,
  text,
  busy,
  onSave,
}: {
  index: number
  start: number
  end: number
  text: string
  busy: boolean
  onSave: (patch: { start_seconds?: number; end_seconds?: number; text?: string }) => void
}) {
  const [draft, setDraft] = useState(text)
  return (
    <div className="grid gap-2 rounded-md border border-border bg-background p-2 sm:grid-cols-[80px_80px_1fr_auto] sm:items-center">
      <Input
        className="h-8"
        type="number"
        step="0.1"
        defaultValue={start}
        disabled={busy}
        onBlur={(event) => onSave({ start_seconds: Number(event.target.value) })}
      />
      <Input
        className="h-8"
        type="number"
        step="0.1"
        defaultValue={end}
        disabled={busy}
        onBlur={(event) => onSave({ end_seconds: Number(event.target.value) })}
      />
      <Input
        className="h-8"
        value={draft}
        disabled={busy}
        onChange={(event) => setDraft(event.target.value)}
        onBlur={() => { if (draft !== text) onSave({ text: draft }) }}
        aria-label={`Nội dung phụ đề ${index + 1}`}
      />
      <span className="text-xs text-muted-foreground">#{index + 1}</span>
    </div>
  )
}
