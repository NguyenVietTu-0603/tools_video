import { useState } from 'react'
import { Check, Clapperboard, Film, Play, RotateCcw, Square } from 'lucide-react'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { callBridge, errorMessage } from '@/lib/bridge'
import type { ProductionProjectState, ProductionShot, Project } from '@/lib/types'

type Props = {
  project: Project
  production: ProductionProjectState
  onProductionUpdated: (production: ProductionProjectState) => void
  onToast: (message: string, type?: 'success' | 'error' | 'info') => void
}

const statusLabel: Record<string, string> = {
  pending: 'Chưa tạo',
  queued: 'Trong hàng đợi',
  processing: 'Đang tạo',
  success: 'Hoàn tất',
  failed: 'Thất bại',
  canceled: 'Đã hủy',
  interrupted: 'Bị gián đoạn',
}

export function ProductionVideoStage({
  project,
  production,
  onProductionUpdated,
  onToast,
}: Props) {
  const [busy, setBusy] = useState<string | null>(null)
  const m7 = production.m7
  const status = production.stage_status.video_generation
  const shots = production.m4.scenes.flatMap((scene) => scene.shots)
  const successCount = shots.filter((shot) => m7.shots[shot.id]?.status === 'success').length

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

  return (
    <div className="space-y-5">
      <Card className="space-y-4 p-5">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <h2 className="font-semibold">Tạo video</h2>
            <p className="mt-1 max-w-2xl text-sm leading-6 text-muted-foreground">
              Tạo video cho từng Shot qua hàng đợi. Có thể resume sau khi gián đoạn,
              mỗi Shot được chống tạo trùng bằng idempotency key.
            </p>
          </div>
          <Badge className={status === 'approved' ? 'border-emerald-500/30 bg-emerald-500/10 text-emerald-300' : 'border-border bg-muted text-muted-foreground'}>
            {status === 'approved' ? 'Đã duyệt' : status === 'processing' ? 'Đang xử lý' : 'Chờ duyệt'}
          </Badge>
        </div>
        <div className="flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
          <span>{successCount}/{shots.length} video hoàn tất</span>
          <span>·</span>
          <span>Song song: {m7.concurrency}</span>
        </div>
        <div className="flex flex-wrap gap-2 border-t border-border pt-4">
          <Button
            disabled={Boolean(busy) || !shots.length}
            onClick={() => void run(
              'generate-all',
              () => callBridge((api) => api.generate_production_videos(project.folder)),
              'Đã bắt đầu tạo video.',
            )}
          >
            <Play size={15} />
            Tạo tất cả
          </Button>
          <Button
            variant="outline"
            disabled={Boolean(busy) || !shots.length}
            onClick={() => void (async () => {
              setBusy('sync')
              try {
                const result = await callBridge((api) => api.sync_production_videos(project.folder))
                onProductionUpdated(result.production)
                const parts = [`Đã khôi phục ${result.synced} video`]
                if (result.still_running.length) {
                  parts.push(`${result.still_running.length} còn đang chạy`)
                }
                if (result.failed.length) {
                  parts.push(`${result.failed.length} thất bại`)
                }
                onToast(parts.join(' · '), result.failed.length ? 'info' : 'success')
              } catch (error) {
                onToast(errorMessage(error), 'error')
              } finally {
                setBusy(null)
              }
            })()}
          >
            <RotateCcw size={15} />
            Đồng bộ kết quả
          </Button>
          <Button
            variant="secondary"
            disabled={Boolean(busy) || status === 'approved' || successCount !== shots.length || !shots.length}
            onClick={() => void run(
              'approve',
              () => callBridge((api) => api.approve_production_stage(project.folder, 'video_generation')),
              'Giai đoạn tạo video đã được duyệt.',
            )}
          >
            <Check size={15} />
            Duyệt
          </Button>
          <label className="flex items-center gap-2 text-xs text-muted-foreground">
            Song song
            <Input
              className="h-8 w-16"
              type="number"
              min={1}
              max={4}
              defaultValue={m7.concurrency}
              onBlur={(event) => void run(
                'concurrency',
                () => callBridge((api) => api.set_video_generation_settings(
                  project.folder, Number(event.target.value),
                )),
              )}
            />
          </label>
        </div>
      </Card>

      {!shots.length && (
        <Card className="p-6 text-center text-sm text-muted-foreground">
          Chưa có Shot. Hãy hoàn thành các bước trước.
        </Card>
      )}

      {shots.map((shot, index) => (
        <VideoCard
          key={shot.id}
          project={project}
          shot={shot}
          index={index}
          production={production}
          busy={busy}
          run={run}
        />
      ))}
    </div>
  )
}

function VideoCard({
  project,
  shot,
  index,
  production,
  busy,
  run,
}: {
  project: Project
  shot: ProductionShot
  index: number
  production: ProductionProjectState
  busy: string | null
  run: (key: string, fn: () => Promise<ProductionProjectState>, message?: string) => Promise<void>
}) {
  const block = production.m7.shots[shot.id]
  const state = block?.status ?? 'pending'
  const running = state === 'processing' || state === 'queued'
  return (
    <Card className="space-y-2 p-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="min-w-0">
          <h3 className="truncate text-sm font-semibold">{index + 1}. {shot.title}</h3>
          <div className="mt-1 flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
            <Clapperboard size={13} />
            <span>{block?.model || 'model mặc định'}</span>
            {block?.duration_seconds ? <span>· {block.duration_seconds}s</span> : null}
            {block?.attempts ? <span>· {block.attempts} lần thử</span> : null}
            {block?.cost != null ? <span>· {block.cost}</span> : null}
          </div>
        </div>
        <div className="flex items-center gap-2">
          <Badge className="border-border bg-muted text-muted-foreground">
            {statusLabel[state] ?? state}
          </Badge>
          {running ? (
            <Button
              size="sm"
              variant="ghost"
              disabled={Boolean(busy)}
              onClick={() => void run(
                `cancel-${shot.id}`,
                () => callBridge((api) => api.cancel_production_video(project.folder, shot.id)),
                'Đã hủy.',
              )}
            >
              <Square size={13} />
              Hủy
            </Button>
          ) : (
            <Button
              size="sm"
              variant="secondary"
              disabled={Boolean(busy)}
              onClick={() => void run(
                `gen-${shot.id}`,
                () => callBridge((api) => api.generate_production_videos(project.folder, [shot.id])),
                'Đã bắt đầu tạo video.',
              )}
            >
              {state === 'failed' ? <RotateCcw size={13} /> : <Film size={13} />}
              {state === 'success' ? 'Tạo lại' : state === 'failed' ? 'Thử lại' : 'Tạo video'}
            </Button>
          )}
        </div>
      </div>
      {block?.output_path && (
        <p className="truncate rounded-md border border-border bg-background px-3 py-2 text-xs text-muted-foreground">
          {block.output_path}
        </p>
      )}
      {block?.error && <p className="text-xs text-red-300">{block.error}</p>}
    </Card>
  )
}
