import { useMemo, useState } from 'react'
import {
  Check,
  ChevronDown,
  ChevronUp,
  Copy,
  Film,
  Plus,
  RotateCcw,
  Sparkles,
  Trash2,
} from 'lucide-react'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import { Input, Textarea } from '@/components/ui/input'
import { callBridge, errorMessage } from '@/lib/bridge'
import type {
  ProductionProjectState,
  ProductionScene,
  ProductionShot,
  Project,
} from '@/lib/types'

type Props = {
  project: Project
  production: ProductionProjectState
  onProductionUpdated: (production: ProductionProjectState) => void
  onToast: (message: string, type?: 'success' | 'error' | 'info') => void
}

export function ProductionShotStage({
  project,
  production,
  onProductionUpdated,
  onToast,
}: Props) {
  const [busy, setBusy] = useState(false)
  const [openShot, setOpenShot] = useState<string | null>(null)
  const m4 = production.m4
  const summary = production.m4_summary
  const status = production.stage_status.scene_shot_planning

  const run = async (fn: () => Promise<ProductionProjectState>, message?: string) => {
    setBusy(true)
    try {
      const updated = await fn()
      onProductionUpdated(updated)
      if (message) onToast(message, 'success')
    } catch (error) {
      onToast(errorMessage(error), 'error')
    } finally {
      setBusy(false)
    }
  }

  const generate = (mode: 'replace' | 'append') => run(
    () => callBridge((api) => api.generate_production_shot_plan(project.folder, mode)),
    mode === 'append' ? 'Đã thêm Scene/Shot mới.' : 'Đã tạo Scene/Shot từ kịch bản.',
  )

  const approve = () => run(
    () => callBridge((api) => api.approve_production_stage(project.folder, 'scene_shot_planning')),
    'Scene & Shot đã được duyệt.',
  )

  const scenes = m4.scenes

  return (
    <div className="space-y-5">
      <Card className="space-y-4 p-5">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <h2 className="font-semibold">Scene &amp; Shot Planning</h2>
            <p className="mt-1 max-w-2xl text-sm leading-6 text-muted-foreground">
              Chuyển kịch bản đã duyệt và Visual Bible thành cấu trúc Scene/Shot.
              Mỗi Shot là một video độc lập. Mọi chỉnh sửa đều được lưu phiên bản.
            </p>
          </div>
          <Badge className={status === 'approved' ? 'border-emerald-500/30 bg-emerald-500/10 text-emerald-300' : 'border-border bg-muted text-muted-foreground'}>
            {status === 'approved' ? 'Đã duyệt' : status === 'processing' ? 'Đang xử lý' : 'Chờ duyệt'}
          </Badge>
        </div>

        <div className="flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
          <span>{summary.scene_count} Scene</span>
          <span>·</span>
          <span>{summary.shot_count} Shot</span>
          <span>·</span>
          <span>{summary.total_duration}s ước tính</span>
        </div>

        <div className="flex flex-wrap gap-2 border-t border-border pt-4">
          <Button onClick={() => void generate('replace')} disabled={busy}>
            <Sparkles size={15} />
            {busy ? 'Đang xử lý…' : scenes.length ? 'Tạo lại toàn bộ bằng AI' : 'Tạo Scene/Shot bằng AI'}
          </Button>
          <Button variant="secondary" onClick={() => void generate('append')} disabled={busy}>
            <Plus size={15} />
            Thêm từ AI
          </Button>
          <Button
            variant="outline"
            onClick={() => void run(() => callBridge((api) => api.add_production_scene(project.folder)))}
            disabled={busy}
          >
            <Plus size={15} />
            Thêm Scene trống
          </Button>
          <Button
            onClick={() => void approve()}
            disabled={busy || status === 'approved' || !summary.shot_count}
          >
            <Check size={15} />
            Duyệt
          </Button>
        </div>
        {m4.last_generation_error && (
          <p className="rounded-md border border-red-500/30 bg-red-500/10 p-3 text-sm text-red-300">
            {m4.last_generation_error}
          </p>
        )}
      </Card>

      {!scenes.length && (
        <Card className="p-6 text-center text-sm text-muted-foreground">
          Chưa có Scene/Shot. Tạo bằng AI hoặc thêm Scene trống để bắt đầu.
        </Card>
      )}

      {scenes.map((scene, sceneIndex) => (
        <SceneCard
          key={scene.id}
          project={project}
          scene={scene}
          sceneIndex={sceneIndex}
          scenes={scenes}
          sections={production.script_sections}
          openShot={openShot}
          setOpenShot={setOpenShot}
          busy={busy}
          run={run}
        />
      ))}
    </div>
  )
}

function SceneCard({
  project,
  scene,
  sceneIndex,
  scenes,
  sections,
  openShot,
  setOpenShot,
  busy,
  run,
}: {
  project: Project
  scene: ProductionScene
  sceneIndex: number
  scenes: ProductionScene[]
  sections: ProductionProjectState['script_sections']
  openShot: string | null
  setOpenShot: (value: string | null) => void
  busy: boolean
  run: (fn: () => Promise<ProductionProjectState>, message?: string) => Promise<void>
}) {
  const [title, setTitle] = useState(scene.title)
  const [summary, setSummary] = useState(scene.summary)
  const [editing, setEditing] = useState(false)
  const sectionOptions = useMemo(
    () => sections.map((section) => ({ id: section.id, title: section.title })),
    [sections],
  )

  const saveScene = () => run(
    () => callBridge((api) => api.update_production_scene(project.folder, scene.id, { title, summary })),
    'Đã lưu Scene.',
  )

  return (
    <Card className="space-y-3 p-4">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="min-w-0 flex-1">
          {editing ? (
            <div className="grid gap-2">
              <Input value={title} onChange={(event) => setTitle(event.target.value)} />
              <Textarea
                className="min-h-16"
                value={summary}
                onChange={(event) => setSummary(event.target.value)}
              />
              <div className="flex gap-2">
                <Button size="sm" onClick={() => { void saveScene(); setEditing(false) }} disabled={busy}>
                  Lưu Scene
                </Button>
                <Button size="sm" variant="ghost" onClick={() => setEditing(false)}>Hủy</Button>
              </div>
            </div>
          ) : (
            <>
              <h3 className="font-semibold">
                {sceneIndex + 1}. {scene.title}
              </h3>
              <p className="mt-1 text-sm text-muted-foreground">{scene.summary || 'Chưa có mô tả Scene.'}</p>
              {scene.script_section_id && (
                <Badge className="mt-2 border-border bg-muted text-muted-foreground">
                  Kịch bản: {sectionOptions.find((item) => item.id === scene.script_section_id)?.title ?? scene.script_section_id}
                </Badge>
              )}
            </>
          )}
        </div>
        <div className="flex flex-wrap gap-1">
          <Button size="sm" variant="ghost" onClick={() => setEditing(true)} disabled={busy || editing}>Sửa</Button>
          <Button
            size="icon" variant="ghost" aria-label="Di chuyển Scene lên"
            disabled={busy || sceneIndex === 0}
            onClick={() => void run(() => callBridge((api) => api.move_production_scene(project.folder, scene.id, sceneIndex - 1)))}
          >
            <ChevronUp size={15} />
          </Button>
          <Button
            size="icon" variant="ghost" aria-label="Di chuyển Scene xuống"
            disabled={busy || sceneIndex === scenes.length - 1}
            onClick={() => void run(() => callBridge((api) => api.move_production_scene(project.folder, scene.id, sceneIndex + 1)))}
          >
            <ChevronDown size={15} />
          </Button>
          <Button
            size="icon" variant="ghost" aria-label="Nhân bản Scene" disabled={busy}
            onClick={() => void run(() => callBridge((api) => api.duplicate_production_scene(project.folder, scene.id)))}
          >
            <Copy size={15} />
          </Button>
          <Button
            size="icon" variant="ghost" aria-label="Xóa Scene" disabled={busy}
            onClick={() => void run(() => callBridge((api) => api.delete_production_scene(project.folder, scene.id)))}
          >
            <Trash2 size={15} />
          </Button>
        </div>
      </div>

      <div className="space-y-2">
        {scene.shots.map((shot, shotIndex) => (
          <ShotRow
            key={shot.id}
            project={project}
            scene={scene}
            shot={shot}
            shotIndex={shotIndex}
            expanded={openShot === shot.id}
            onToggle={() => setOpenShot(openShot === shot.id ? null : shot.id)}
            busy={busy}
            run={run}
          />
        ))}
      </div>
      <Button
        size="sm" variant="secondary" disabled={busy}
        onClick={() => void run(() => callBridge((api) => api.add_production_shot(project.folder, scene.id)))}
      >
        <Plus size={14} />
        Thêm Shot
      </Button>
    </Card>
  )
}

function ShotRow({
  project,
  scene,
  shot,
  shotIndex,
  expanded,
  onToggle,
  busy,
  run,
}: {
  project: Project
  scene: ProductionScene
  shot: ProductionShot
  shotIndex: number
  expanded: boolean
  onToggle: () => void
  busy: boolean
  run: (fn: () => Promise<ProductionProjectState>, message?: string) => Promise<void>
}) {
  const [draft, setDraft] = useState<ProductionShot>(shot)

  const update = (patch: Partial<ProductionShot>) => setDraft((current) => ({ ...current, ...patch }))

  const save = () => run(
    () => callBridge((api) => api.update_production_shot(project.folder, shot.id, {
      title: draft.title,
      description: draft.description,
      action: draft.action,
      environment: draft.environment,
      camera_angle: draft.camera_angle,
      camera_movement: draft.camera_movement,
      composition: draft.composition,
      emotion: draft.emotion,
      duration_seconds: draft.duration_seconds,
      image_prompt: draft.image_prompt,
      video_prompt: draft.video_prompt,
    })),
    'Đã lưu Shot.',
  )

  return (
    <div className="rounded-md border border-border bg-background">
      <div className="flex flex-wrap items-center gap-2 px-3 py-2">
        <button type="button" className="flex min-w-0 flex-1 items-center gap-2 text-left" onClick={onToggle}>
          {expanded ? <ChevronUp size={15} /> : <ChevronDown size={15} />}
          <Film size={15} className="shrink-0 text-muted-foreground" />
          <span className="truncate text-sm font-medium">{shotIndex + 1}. {shot.title}</span>
          <Badge className="shrink-0 border-border bg-muted text-muted-foreground">{shot.duration_seconds}s</Badge>
        </button>
        <Button
          size="icon" variant="ghost" aria-label="Nhân bản Shot" disabled={busy}
          onClick={() => void run(() => callBridge((api) => api.duplicate_production_shot(project.folder, shot.id)))}
        >
          <Copy size={14} />
        </Button>
        <Button
          size="icon" variant="ghost" aria-label="Xóa Shot" disabled={busy}
          onClick={() => void run(() => callBridge((api) => api.delete_production_shot(project.folder, shot.id)))}
        >
          <Trash2 size={14} />
        </Button>
      </div>

      {expanded && (
        <div className="grid gap-3 border-t border-border p-3 md:grid-cols-2">
          <Field label="Tiêu đề">
            <Input value={draft.title} onChange={(event) => update({ title: event.target.value })} />
          </Field>
          <Field label="Thời lượng (giây)">
            <Input
              type="number" min={1} max={60}
              value={draft.duration_seconds}
              onChange={(event) => update({ duration_seconds: Number(event.target.value) })}
            />
          </Field>
          <Field label="Mô tả nội dung hình ảnh" className="md:col-span-2">
            <Textarea className="min-h-16" value={draft.description} onChange={(event) => update({ description: event.target.value })} />
          </Field>
          <Field label="Hành động">
            <Textarea className="min-h-16" value={draft.action} onChange={(event) => update({ action: event.target.value })} />
          </Field>
          <Field label="Bối cảnh">
            <Textarea className="min-h-16" value={draft.environment} onChange={(event) => update({ environment: event.target.value })} />
          </Field>
          <Field label="Góc máy">
            <Input value={draft.camera_angle} onChange={(event) => update({ camera_angle: event.target.value })} />
          </Field>
          <Field label="Chuyển động camera">
            <Input value={draft.camera_movement} onChange={(event) => update({ camera_movement: event.target.value })} />
          </Field>
          <Field label="Bố cục">
            <Input value={draft.composition} onChange={(event) => update({ composition: event.target.value })} />
          </Field>
          <Field label="Cảm xúc">
            <Input value={draft.emotion} onChange={(event) => update({ emotion: event.target.value })} />
          </Field>
          <Field label="Prompt tạo ảnh" className="md:col-span-2">
            <Textarea className="min-h-16" value={draft.image_prompt} onChange={(event) => update({ image_prompt: event.target.value })} />
          </Field>
          <Field label="Prompt tạo video" className="md:col-span-2">
            <Textarea className="min-h-16" value={draft.video_prompt} onChange={(event) => update({ video_prompt: event.target.value })} />
          </Field>
          <div className="flex flex-wrap gap-2 md:col-span-2">
            <Button size="sm" onClick={() => void save()} disabled={busy}>Lưu Shot</Button>
            <Button
              size="sm" variant="secondary" disabled={busy}
              onClick={() => void run(
                () => callBridge((api) => api.regenerate_production_shot(project.folder, scene.id, shot.id)),
                'AI đã tạo lại Shot.',
              )}
            >
              <Sparkles size={14} />
              Tạo lại bằng AI
            </Button>
            {shot.versions.length > 0 && (
              <Button
                size="sm" variant="ghost" disabled={busy}
                onClick={() => void run(
                  () => callBridge((api) => api.restore_production_shot_version(
                    project.folder, shot.id, shot.versions[shot.versions.length - 1].id,
                  )),
                  'Đã khôi phục phiên bản trước.',
                )}
              >
                <RotateCcw size={14} />
                Khôi phục bản trước
              </Button>
            )}
            <span className="self-center text-xs text-muted-foreground">
              {shot.versions.length} phiên bản
            </span>
          </div>
        </div>
      )}
    </div>
  )
}

function Field({
  label,
  className,
  children,
}: {
  label: string
  className?: string
  children: React.ReactNode
}) {
  return (
    <label className={`grid gap-1.5 ${className ?? ''}`}>
      <span className="field-label mb-0">{label}</span>
      {children}
    </label>
  )
}
