import { useEffect, useState } from 'react'
import { Check, Mic, Music, Play, Plus, Trash2 } from 'lucide-react'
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

type VoiceOption = { voice_id: string; name: string }

export function ProductionVoiceStage({
  project,
  production,
  onProductionUpdated,
  onToast,
}: Props) {
  const [busy, setBusy] = useState<string | null>(null)
  const [voices, setVoices] = useState<VoiceOption[]>([])
  const m8 = production.m8
  const status = production.stage_status.voice_audio
  const readySegments = m8.segments.filter((segment) => segment.status === 'ready').length

  useEffect(() => {
    let cancelled = false
    callBridge((api) => api.list_voice_options())
      .then((result) => {
        if (cancelled) return
        const list = (result as { voices?: VoiceOption[] }).voices ?? []
        setVoices(list)
      })
      .catch(() => setVoices([]))
    return () => { cancelled = true }
  }, [])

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
            <h2 className="font-semibold">Lồng tiếng &amp; âm thanh</h2>
            <p className="mt-1 max-w-2xl text-sm leading-6 text-muted-foreground">
              Tạo voice-over từ kịch bản bằng ElevenLabs, thêm nhạc nền và hiệu ứng âm thanh.
            </p>
          </div>
          <Badge className={status === 'approved' ? 'border-emerald-500/30 bg-emerald-500/10 text-emerald-300' : 'border-border bg-muted text-muted-foreground'}>
            {status === 'approved' ? 'Đã duyệt' : status === 'processing' ? 'Đang xử lý' : 'Chờ duyệt'}
          </Badge>
        </div>
        <div className="flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
          <span>{readySegments}/{m8.segments.length} đoạn voice có audio</span>
        </div>
        <div className="flex flex-wrap gap-2 border-t border-border pt-4">
          <Button
            disabled={Boolean(busy)}
            onClick={() => void run(
              'prepare',
              () => callBridge((api) => api.prepare_voice_segments(project.folder)),
              'Đã tạo danh sách đoạn voice từ kịch bản.',
            )}
          >
            <Mic size={15} />
            Tạo đoạn voice từ kịch bản
          </Button>
          <Button
            variant="secondary"
            disabled={Boolean(busy) || status === 'approved' || !m8.segments.length || readySegments !== m8.segments.length}
            onClick={() => void run(
              'approve',
              () => callBridge((api) => api.approve_production_stage(project.folder, 'voice_audio')),
              'Lồng tiếng & âm thanh đã được duyệt.',
            )}
          >
            <Check size={15} />
            Duyệt
          </Button>
        </div>
      </Card>

      <Card className="space-y-3 p-4">
        <h3 className="text-sm font-semibold">Giọng đọc</h3>
        <div className="grid gap-3 md:grid-cols-2">
          <label className="grid gap-1.5">
            <span className="field-label mb-0">Voice</span>
            {voices.length ? (
              <select
                className="h-10 rounded-md border border-input bg-background px-3 text-sm"
                value={m8.voice_id}
                disabled={Boolean(busy)}
                onChange={(event) => void run(
                  'voice',
                  () => callBridge((api) => api.save_voice_settings(project.folder, {
                    voice_id: event.target.value,
                  })),
                )}
              >
                <option value="">Chọn giọng…</option>
                {voices.map((voice) => (
                  <option key={voice.voice_id} value={voice.voice_id}>{voice.name}</option>
                ))}
              </select>
            ) : (
              <Input
                value={m8.voice_id}
                placeholder="Mã giọng đọc"
                disabled={Boolean(busy)}
                onBlur={(event) => void run(
                  'voice',
                  () => callBridge((api) => api.save_voice_settings(project.folder, {
                    voice_id: event.target.value,
                  })),
                )}
              />
            )}
          </label>
          {(['stability', 'similarity_boost', 'speed'] as const).map((key) => (
            <label key={key} className="grid gap-1.5">
              <span className="field-label mb-0">{key}</span>
              <Input
                type="number"
                step="0.05"
                min={0}
                max={2}
                defaultValue={m8.settings[key] ?? 0.5}
                disabled={Boolean(busy)}
                onBlur={(event) => void run(
                  `setting-${key}`,
                  () => callBridge((api) => api.save_voice_settings(project.folder, {
                    settings: { ...m8.settings, [key]: Number(event.target.value) },
                  })),
                )}
              />
            </label>
          ))}
        </div>
      </Card>

      <Card className="space-y-2 p-4">
        <h3 className="text-sm font-semibold">Đoạn voice</h3>
        {!m8.segments.length && (
          <p className="py-4 text-center text-xs text-muted-foreground">
            Chưa có đoạn voice. Bấm “Tạo đoạn voice từ kịch bản”.
          </p>
        )}
        {m8.segments.map((segment, index) => (
          <div
            key={segment.id}
            className="flex flex-wrap items-center justify-between gap-2 rounded-md border border-border bg-background px-3 py-2"
          >
            <div className="min-w-0 flex-1">
              <p className="text-xs font-medium">{index + 1}. {segment.label}</p>
              <p className="truncate text-xs text-muted-foreground">{segment.text}</p>
            </div>
            <Badge className="border-border bg-muted text-muted-foreground">
              {segment.status === 'ready' ? 'Có audio' : segment.status === 'failed' ? 'Thất bại' : segment.status === 'processing' ? 'Đang tạo…' : 'Chưa tạo'}
            </Badge>
            <Button
              size="sm"
              variant="secondary"
              disabled={Boolean(busy) || !m8.voice_id}
              onClick={() => void run(
                `gen-${segment.id}`,
                () => callBridge((api) => api.generate_voice_segment(project.folder, segment.id)),
                'Đã tạo audio cho đoạn voice.',
              )}
            >
              <Play size={13} />
              {segment.current_version_id ? 'Tạo lại' : 'Tạo audio'}
            </Button>
            {segment.error && <p className="w-full text-xs text-red-300">{segment.error}</p>}
          </div>
        ))}
      </Card>

      {(['music', 'sfx'] as const).map((kind) => (
        <Card key={kind} className="space-y-2 p-4">
          <div className="flex items-center justify-between">
            <h3 className="flex items-center gap-2 text-sm font-semibold">
              {kind === 'music' ? <Music size={15} /> : <Plus size={15} />}
              {kind === 'music' ? 'Nhạc nền' : 'Hiệu ứng âm thanh'}
            </h3>
            <Button
              size="sm"
              variant="secondary"
              disabled={Boolean(busy)}
              onClick={() => void run(
                `import-${kind}`,
                () => callBridge((api) => api.import_audio_asset(project.folder, kind)),
                'Đã thêm audio.',
              )}
            >
              <Plus size={14} />
              Thêm
            </Button>
          </div>
          {(kind === 'music' ? m8.music : m8.sfx).length ? (
            (kind === 'music' ? m8.music : m8.sfx).map((asset) => (
              <div
                key={asset.id}
                className="flex items-center justify-between gap-2 rounded-md border border-border bg-background px-3 py-2"
              >
                <span className="min-w-0 truncate text-xs">{asset.name}</span>
                <Button
                  size="icon"
                  variant="ghost"
                  aria-label={`Xóa ${asset.name}`}
                  disabled={Boolean(busy)}
                  onClick={() => void run(
                    `remove-${kind}-${asset.id}`,
                    () => callBridge((api) => api.remove_audio_asset(project.folder, kind, asset.id)),
                  )}
                >
                  <Trash2 size={14} />
                </Button>
              </div>
            ))
          ) : (
            <p className="py-2 text-center text-xs text-muted-foreground">Chưa có audio.</p>
          )}
        </Card>
      ))}
    </div>
  )
}
