import { useState } from 'react'
import { Check, FileImage, Film, Upload } from 'lucide-react'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import { Input, Textarea } from '@/components/ui/input'
import { callBridge, errorMessage } from '@/lib/bridge'
import type { ProductionProjectState, ProductionShot, Project } from '@/lib/types'

type Props = {
  project: Project
  production: ProductionProjectState
  onProductionUpdated: (production: ProductionProjectState) => void
  onToast: (message: string, type?: 'success' | 'error' | 'info') => void
}

type ImageKind = 'start_frame' | 'end_frame' | 'character_refs' | 'environment_refs'

export function ProductionAssetStage({
  project,
  production,
  onProductionUpdated,
  onToast,
}: Props) {
  const [busy, setBusy] = useState<string | null>(null)
  const m6 = production.m6
  const status = production.stage_status.asset_preparation
  const shots = production.m4.scenes.flatMap((scene) => scene.shots)
  const readyCount = shots.filter((shot) => {
    const asset = m6.shots[shot.id]
    return asset?.start_frame?.path && asset?.final_prompt?.trim()
  }).length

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
            <h2 className="font-semibold">Chuẩn bị tài nguyên</h2>
            <p className="mt-1 max-w-2xl text-sm leading-6 text-muted-foreground">
              Chuẩn bị Start Frame, End Frame, ảnh tham chiếu nhân vật/bối cảnh và
              prompt cuối cùng cho từng Shot trước khi tạo video.
            </p>
          </div>
          <Badge className={status === 'approved' ? 'border-emerald-500/30 bg-emerald-500/10 text-emerald-300' : 'border-border bg-muted text-muted-foreground'}>
            {status === 'approved' ? 'Đã duyệt' : status === 'processing' ? 'Đang xử lý' : 'Chờ duyệt'}
          </Badge>
        </div>
        <div className="flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
          <span>{readyCount}/{shots.length} Shot sẵn sàng</span>
        </div>
        <div className="flex flex-wrap gap-2 border-t border-border pt-4">
          <Button
            disabled={Boolean(busy) || status === 'approved' || readyCount !== shots.length || !shots.length}
            onClick={() => void run(
              'approve',
              () => callBridge((api) => api.approve_production_stage(project.folder, 'asset_preparation')),
              'Chuẩn bị tài nguyên đã được duyệt.',
            )}
          >
            <Check size={15} />
            Duyệt chuẩn bị tài nguyên
          </Button>
        </div>
      </Card>

      {!shots.length && (
        <Card className="p-6 text-center text-sm text-muted-foreground">
          Chưa có Shot. Hãy hoàn thành Scene &amp; Shot Planning trước.
        </Card>
      )}

      {shots.map((shot, index) => (
        <AssetCard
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

function AssetCard({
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
  const asset = production.m6.shots[shot.id]
  const [prompt, setPrompt] = useState(asset?.final_prompt ?? shot.video_prompt ?? '')
  const [duration, setDuration] = useState(String(asset?.duration_seconds ?? shot.duration_seconds ?? ''))

  const importImage = (kind: ImageKind) => run(
    `import-${shot.id}-${kind}`,
    () => callBridge((api) => api.import_production_asset_image(project.folder, shot.id, kind)),
    'Đã thêm ảnh.',
  )

  return (
    <Card className="space-y-3 p-4">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <h3 className="truncate text-sm font-semibold">{index + 1}. {shot.title}</h3>
        <Badge className="shrink-0 border-border bg-muted text-muted-foreground">
          {asset?.start_frame?.path ? 'Có Start Frame' : 'Thiếu Start Frame'}
        </Badge>
      </div>

      <div className="grid gap-2 sm:grid-cols-2">
        {([
          ['start_frame', 'Start Frame'],
          ['end_frame', 'End Frame'],
          ['character_refs', 'Tham chiếu nhân vật'],
          ['environment_refs', 'Tham chiếu bối cảnh'],
        ] as [ImageKind, string][]).map(([kind, label]) => {
          const value = asset?.[kind]
          const has = kind === 'character_refs' || kind === 'environment_refs'
            ? Boolean((value as { id: string }[] | undefined)?.length)
            : Boolean((value as { path: string } | null)?.path)
          return (
            <div
              key={kind}
              className="flex items-center justify-between gap-2 rounded-md border border-border bg-background px-3 py-2"
            >
              <span className="flex min-w-0 items-center gap-2 text-xs">
                <FileImage size={13} className="shrink-0 text-muted-foreground" />
                <span className="truncate">{label}: {has ? 'Đã có' : 'Chưa có'}</span>
              </span>
              <Button
                size="sm"
                variant="ghost"
                disabled={Boolean(busy)}
                onClick={() => void importImage(kind)}
              >
                <Upload size={13} />
                Thêm
              </Button>
            </div>
          )
        })}
      </div>

      <div className="grid gap-3 md:grid-cols-2">
        <label className="grid gap-1.5 md:col-span-2">
          <span className="field-label mb-0">Prompt cuối cùng</span>
          <Textarea
            className="min-h-16"
            value={prompt}
            onChange={(event) => setPrompt(event.target.value)}
          />
        </label>
        <label className="grid gap-1.5">
          <span className="field-label mb-0">Thời lượng (giây)</span>
          <Input
            type="number"
            min={1}
            max={60}
            value={duration}
            onChange={(event) => setDuration(event.target.value)}
          />
        </label>
        <label className="grid gap-1.5">
          <span className="field-label mb-0">Model video</span>
          <Input
            value={asset?.model ?? ''}
            placeholder="Ví dụ: 2.6"
            onChange={(event) => void run(
              `model-${shot.id}`,
              () => callBridge((api) => api.update_production_asset(project.folder, shot.id, {
                model: event.target.value,
              })),
            )}
          />
        </label>
      </div>

      <div className="flex flex-wrap items-center gap-2">
        <Button
          size="sm"
          disabled={Boolean(busy)}
          onClick={() => void run(
            `save-${shot.id}`,
            () => callBridge((api) => api.update_production_asset(project.folder, shot.id, {
              final_prompt: prompt,
              duration_seconds: duration ? Number(duration) : null,
            })),
            'Đã lưu Asset.',
          )}
        >
          Lưu Asset
        </Button>
        {asset?.checks?.length ? (
          <span className="flex items-center gap-1 text-xs text-muted-foreground">
            <Film size={13} />
            {asset.checks.join(' · ')}
          </span>
        ) : null}
      </div>
    </Card>
  )
}
