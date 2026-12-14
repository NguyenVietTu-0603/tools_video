import { useState } from 'react'
import { Check, FileImage, ImagePlus, Sparkles, Upload } from 'lucide-react'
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

function flatShots(production: ProductionProjectState): ProductionShot[] {
  return production.m4.scenes.flatMap((scene) => scene.shots)
}

export function ProductionStoryboardStage({
  project,
  production,
  onProductionUpdated,
  onToast,
}: Props) {
  const [busy, setBusy] = useState<string | null>(null)
  const m5 = production.m5
  const status = production.stage_status.storyboard
  const shots = flatShots(production)
  const approvedCount = shots.filter(
    (shot) => m5.shots[shot.id]?.approved_version_id,
  ).length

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

  const approve = () => run(
    'approve',
    () => callBridge((api) => api.approve_production_stage(project.folder, 'storyboard')),
    'Storyboard đã được duyệt.',
  )

  return (
    <div className="space-y-5">
      <Card className="space-y-4 p-5">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <h2 className="font-semibold">Tạo Storyboard</h2>
            <p className="mt-1 max-w-2xl text-sm leading-6 text-muted-foreground">
              Tạo ảnh storyboard cho từng Shot bằng Kling Image. Ảnh storyboard là
              tư liệu tham chiếu, không đồng nhất với Start Frame.
            </p>
          </div>
          <Badge className={status === 'approved' ? 'border-emerald-500/30 bg-emerald-500/10 text-emerald-300' : 'border-border bg-muted text-muted-foreground'}>
            {status === 'approved' ? 'Đã duyệt' : status === 'processing' ? 'Đang xử lý' : 'Chờ duyệt'}
          </Badge>
        </div>

        <div className="flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
          <span>{shots.length} Shot</span>
          <span>·</span>
          <span>{approvedCount} ảnh đã duyệt</span>
        </div>

        <div className="flex flex-wrap gap-2 border-t border-border pt-4">
          <Button
            onClick={() => void approve()}
            disabled={Boolean(busy) || status === 'approved' || !shots.length || approvedCount !== shots.length}
          >
            <Check size={15} />
            Duyệt storyboard
          </Button>
          {approvedCount !== shots.length && shots.length > 0 && (
            <span className="self-center text-xs text-muted-foreground">
              Cần có ảnh storyboard cho tất cả Shot trước khi duyệt.
            </span>
          )}
        </div>
        {m5.error && (
          <p className="rounded-md border border-red-500/30 bg-red-500/10 p-3 text-sm text-red-300">
            {m5.error}
          </p>
        )}
      </Card>

      {!shots.length && (
        <Card className="p-6 text-center text-sm text-muted-foreground">
          Chưa có Shot. Hãy hoàn thành Scene &amp; Shot Planning trước.
        </Card>
      )}

      {shots.map((shot, index) => {
        const media = m5.shots[shot.id]
        const current = media?.versions.find((version) => version.id === media.current_version_id)
          ?? media?.versions[media.versions.length - 1]
        const key = shot.id
        return (
          <Card key={shot.id} className="space-y-3 p-4">
            <div className="flex flex-wrap items-start justify-between gap-2">
              <div className="min-w-0">
                <h3 className="truncate text-sm font-semibold">
                  {index + 1}. {shot.title}
                </h3>
                <p className="mt-1 line-clamp-2 text-xs text-muted-foreground">
                  {shot.image_prompt || shot.description || 'Chưa có prompt.'}
                </p>
              </div>
              <Badge className="shrink-0 border-border bg-muted text-muted-foreground">
                {media?.approved_version_id ? 'Đã duyệt' : current ? 'Có ảnh' : 'Chưa có ảnh'}
              </Badge>
            </div>

            <div className="flex flex-wrap items-center gap-2">
              {current ? (
                <div className="flex items-center gap-2 rounded-md border border-border bg-background px-3 py-2 text-xs">
                  <FileImage size={14} className="text-muted-foreground" />
                  <span className="max-w-64 truncate">{current.path}</span>
                  <span className="text-muted-foreground">#{current.number}</span>
                </div>
              ) : null}
              <Button
                size="sm"
                disabled={Boolean(busy)}
                onClick={() => void run(
                  `gen-${key}`,
                  () => callBridge((api) => api.generate_storyboard_image(project.folder, shot.id)),
                  'Đã tạo ảnh storyboard.',
                )}
              >
                <Sparkles size={14} />
                {busy === `gen-${key}` ? 'Đang tạo…' : 'Tạo ảnh Kling'}
              </Button>
              <Button
                size="sm"
                variant="secondary"
                disabled={Boolean(busy)}
                onClick={() => void run(
                  `import-${key}`,
                  () => callBridge((api) => api.import_storyboard_image(project.folder, shot.id)),
                  'Đã thêm ảnh storyboard.',
                )}
              >
                <Upload size={14} />
                Thêm ảnh
              </Button>
              {media && media.versions.length > 0 && (
                <select
                  className="h-8 rounded-md border border-input bg-background px-2 text-xs"
                  value={media.current_version_id ?? ''}
                  disabled={Boolean(busy)}
                  onChange={(event) => void run(
                    `select-${key}`,
                    () => callBridge((api) => api.select_storyboard_version(project.folder, shot.id, event.target.value)),
                  )}
                >
                  {media.versions.map((version) => (
                    <option key={version.id} value={version.id}>
                      Phiên bản #{version.number} ({version.source})
                    </option>
                  ))}
                </select>
              )}
              {current && (
                <Button
                  size="sm"
                  variant="ghost"
                  disabled={Boolean(busy)}
                  onClick={() => void run(
                    `start-${key}`,
                    () => callBridge((api) => api.use_storyboard_as_start(project.folder, shot.id, current.id)),
                    'Đã dùng ảnh storyboard làm Start Frame.',
                  )}
                >
                  <ImagePlus size={14} />
                  Dùng làm Start Frame
                </Button>
              )}
            </div>
            {media?.error && (
              <p className="text-xs text-red-300">{media.error}</p>
            )}
          </Card>
        )
      })}

      <Card className="space-y-3 p-4">
        <h3 className="text-sm font-semibold">Cấu hình model ảnh</h3>
        <div className="grid gap-3 md:grid-cols-2">
          <label className="grid gap-1.5">
            <span className="field-label mb-0">Model ảnh</span>
            <Input
              value={m5.image_model}
              placeholder="kolors-4.0"
              onChange={(event) => void run(
                'settings',
                () => callBridge((api) => api.set_storyboard_image_settings(project.folder, {
                  ...m5.image_settings,
                  model: event.target.value,
                })),
              )}
            />
          </label>
          <label className="grid gap-1.5">
            <span className="field-label mb-0">Độ phân giải</span>
            <Input
              value={String(m5.image_settings.resolution ?? '')}
              placeholder="2k"
              onChange={(event) => void run(
                'settings',
                () => callBridge((api) => api.set_storyboard_image_settings(project.folder, {
                  ...m5.image_settings,
                  resolution: event.target.value,
                })),
              )}
            />
          </label>
        </div>
      </Card>
    </div>
  )
}
