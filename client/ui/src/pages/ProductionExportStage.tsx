import { useState } from 'react'
import { Check, Download, FolderCheck, Package } from 'lucide-react'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { callBridge, errorMessage } from '@/lib/bridge'
import type { ProductionProjectState, Project } from '@/lib/types'

type Props = {
  project: Project
  production: ProductionProjectState
  onProductionUpdated: (production: ProductionProjectState) => void
  onToast: (message: string, type?: 'success' | 'error' | 'info') => void
}

export function ProductionExportStage({
  project,
  production,
  onProductionUpdated,
  onToast,
}: Props) {
  const [busy, setBusy] = useState<string | null>(null)
  const [name, setName] = useState('')
  const m10 = production.m10
  const status = production.stage_status.export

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

  const verify = async () => {
    if (!m10.last_export) return
    setBusy('verify')
    try {
      const result = await callBridge((api) =>
        api.verify_production_export(project.folder, m10.last_export!.destination),
      ) as { ok: boolean; missing_files?: string[] }
      onToast(
        result.ok ? 'Bundle hợp lệ.' : `Bundle thiếu: ${(result.missing_files ?? []).join(', ')}`,
        result.ok ? 'success' : 'error',
      )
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
            <h2 className="font-semibold">Xuất bản</h2>
            <p className="mt-1 max-w-2xl text-sm leading-6 text-muted-foreground">
              Xuất bundle gồm timeline, phụ đề SRT, manifest và media để import vào
              CapCut hoặc lưu trữ.
            </p>
          </div>
          <Badge className={status === 'approved' ? 'border-emerald-500/30 bg-emerald-500/10 text-emerald-300' : 'border-border bg-muted text-muted-foreground'}>
            {status === 'approved' ? 'Đã duyệt' : status === 'processing' ? 'Đang xử lý' : 'Chờ duyệt'}
          </Badge>
        </div>

        <div className="flex flex-wrap items-end gap-2 border-t border-border pt-4">
          <label className="grid flex-1 gap-1.5" style={{ minWidth: 180 }}>
            <span className="field-label mb-0">Tên bundle (tuỳ chọn)</span>
            <Input value={name} onChange={(event) => setName(event.target.value)} placeholder="Tên gói, ví dụ: final" />
          </label>
          <Button
            disabled={Boolean(busy)}
            onClick={() => void run(
              'export',
              () => callBridge((api) => api.export_production_bundle(project.folder, name)),
              'Đã xuất bundle.',
            )}
          >
            <Package size={15} />
            {busy === 'export' ? 'Đang xuất…' : 'Xuất bundle'}
          </Button>
          <Button
            variant="secondary"
            disabled={Boolean(busy) || !m10.last_export}
            onClick={() => void verify()}
          >
            <FolderCheck size={15} />
            Kiểm tra
          </Button>
          <Button
            disabled={Boolean(busy) || status === 'approved' || !m10.last_export}
            onClick={() => void run(
              'approve',
              () => callBridge((api) => api.approve_production_stage(project.folder, 'export')),
              'Giai đoạn xuất bản đã được duyệt.',
            )}
          >
            <Check size={15} />
            Duyệt xuất bản
          </Button>
        </div>
      </Card>

      {m10.last_export && (
        <Card className="space-y-2 p-4">
          <h3 className="flex items-center gap-2 text-sm font-semibold">
            <Download size={15} />
            Bundle gần nhất
          </h3>
          <p className="rounded-md border border-border bg-background px-3 py-2 text-xs text-muted-foreground">
            {m10.last_export.destination}
          </p>
          <ul className="grid gap-1 text-xs text-muted-foreground sm:grid-cols-2">
            {(m10.last_export.manifest.files ?? []).map((file) => (
              <li key={file}>· {file}</li>
            ))}
          </ul>
        </Card>
      )}

      {m10.exports.length > 1 && (
        <Card className="space-y-2 p-4">
          <h3 className="text-sm font-semibold">Lịch sử xuất ({m10.exports.length})</h3>
          {m10.exports.slice(0, -1).reverse().map((entry) => (
            <div key={entry.id} className="rounded-md border border-border bg-background px-3 py-2 text-xs text-muted-foreground">
              {entry.created_at} · {entry.destination}
            </div>
          ))}
        </Card>
      )}
    </div>
  )
}
