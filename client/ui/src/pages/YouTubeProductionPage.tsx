import { useCallback, useEffect, useRef, useState, type ReactNode } from 'react'
import {
  Check,
  CircleDashed,
  FileImage,
  Save,
  Sparkles,
  Upload,
  X,
} from 'lucide-react'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import { Input, Textarea } from '@/components/ui/input'
import { callBridge, errorMessage } from '@/lib/bridge'
import { ProductionConceptStage } from '@/pages/ProductionConceptStage'
import { ProductionReferenceStage } from '@/pages/ProductionReferenceStage'
import { ProductionScriptStage } from '@/pages/ProductionScriptStage'
import { ProductionShotStage } from '@/pages/ProductionShotStage'
import { ProductionStoryboardStage } from '@/pages/ProductionStoryboardStage'
import { ProductionAssetStage } from '@/pages/ProductionAssetStage'
import { ProductionVideoStage } from '@/pages/ProductionVideoStage'
import { ProductionVoiceStage } from '@/pages/ProductionVoiceStage'
import { ProductionTimelineStage } from '@/pages/ProductionTimelineStage'
import { ProductionExportStage } from '@/pages/ProductionExportStage'
import type {
  ProductionInputs,
  ProductionProjectState,
  ProductionStageId,
  ProductionStageStatus,
  Project,
} from '@/lib/types'

const stages: { id: ProductionStageId; label: string }[] = [
  { id: 'setup', label: 'Thiết lập dự án' },
  { id: 'concept', label: 'Phát triển ý tưởng' },
  { id: 'script', label: 'Phát triển kịch bản' },
  { id: 'reference_analysis', label: 'Phân tích tham chiếu' },
  { id: 'visual_bible', label: 'Visual Bible' },
  { id: 'scene_shot_planning', label: 'Lập kế hoạch phân cảnh' },
  { id: 'storyboard', label: 'Tạo storyboard' },
  { id: 'asset_preparation', label: 'Chuẩn bị tài nguyên' },
  { id: 'video_generation', label: 'Tạo video' },
  { id: 'voice_audio', label: 'Lồng tiếng & âm thanh' },
  { id: 'subtitle_timeline', label: 'Phụ đề & timeline' },
  { id: 'export', label: 'Xuất bản' },
]

const stageStatusLabels: Record<ProductionStageStatus, string> = {
  not_started: 'Chưa bắt đầu',
  processing: 'Đang xử lý',
  waiting_approval: 'Chờ duyệt',
  approved: 'Đã duyệt',
  failed: 'Thất bại',
  needs_revision: 'Cần xem lại',
}

const statusClass: Record<ProductionStageStatus, string> = {
  not_started: 'border-border bg-muted text-muted-foreground',
  processing: 'border-blue-500/30 bg-blue-500/10 text-blue-300',
  waiting_approval: 'border-amber-500/30 bg-amber-500/10 text-amber-300',
  approved: 'border-emerald-500/30 bg-emerald-500/10 text-emerald-300',
  failed: 'border-red-500/30 bg-red-500/10 text-red-300',
  needs_revision: 'border-orange-500/30 bg-orange-500/10 text-orange-300',
}

type Props = {
  project: Project
  production: ProductionProjectState
  onProductionUpdated: (production: ProductionProjectState) => void
  onToast: (message: string, type?: 'success' | 'error' | 'info') => void
}

export function YouTubeProductionPage({
  project,
  production,
  onProductionUpdated,
  onToast,
}: Props) {
  const [inputs, setInputs] = useState(production.inputs)
  const [saveState, setSaveState] = useState<'saved' | 'saving' | 'error'>('saved')
  const [busy, setBusy] = useState(false)
  const [dirty, setDirty] = useState(false)
  const [selectedStage, setSelectedStage] = useState(production.current_stage)
  const latestInputs = useRef(inputs)
  const editRevision = useRef(0)
  const saveTimer = useRef<ReturnType<typeof setTimeout> | null>(null)

  const persistInputs = useCallback(async (
    nextInputs: ProductionInputs,
    revision: number,
  ) => {
    setSaveState('saving')
    try {
      const saved = await callBridge((api) =>
        api.save_production_inputs(project.folder, nextInputs),
      )
      if (revision === editRevision.current) {
        setDirty(false)
        setSaveState('saved')
        onProductionUpdated(saved)
      }
      return saved
    } catch (error) {
      if (revision === editRevision.current) setSaveState('error')
      onToast(errorMessage(error), 'error')
      return null
    }
  }, [onProductionUpdated, onToast, project.folder])

  useEffect(() => {
    latestInputs.current = inputs
  }, [inputs])

  useEffect(() => () => {
    if (!saveTimer.current) return
    clearTimeout(saveTimer.current)
    saveTimer.current = null
    void persistInputs(latestInputs.current, editRevision.current)
  }, [persistInputs])

  useEffect(() => {
    if (!dirty) return
    if (saveTimer.current) clearTimeout(saveTimer.current)
    const revision = editRevision.current
    saveTimer.current = setTimeout(() => {
      saveTimer.current = null
      void persistInputs(latestInputs.current, revision)
    }, 500)
    return () => {
      if (saveTimer.current) clearTimeout(saveTimer.current)
      saveTimer.current = null
    }
  }, [dirty, inputs, persistInputs])

  const updateInputs = (patch: Partial<ProductionInputs>) => {
    setInputs((current) => {
      const next = { ...current, ...patch }
      latestInputs.current = next
      editRevision.current += 1
      return next
    })
    setDirty(true)
  }

  const saveNow = async () => {
    if (saveTimer.current) {
      clearTimeout(saveTimer.current)
      saveTimer.current = null
    }
    return persistInputs(latestInputs.current, editRevision.current)
  }

  const importReferences = async () => {
    try {
      const imported = await callBridge((api) =>
        api.import_production_references(project.folder),
      )
      if (imported.length) {
        updateInputs({
          reference_images: [...latestInputs.current.reference_images, ...imported],
        })
      }
    } catch (error) {
      onToast(errorMessage(error), 'error')
    }
  }

  const approveSetup = async () => {
    setBusy(true)
    try {
      const saved = await saveNow()
      if (!saved) return
      const approved = await callBridge((api) =>
        api.approve_production_stage(project.folder, 'setup'),
      )
      setSelectedStage(approved.current_stage)
      setInputs(approved.inputs)
      latestInputs.current = approved.inputs
      setSaveState('saved')
      onProductionUpdated(approved)
      onToast('Thiết lập dự án đã được duyệt.', 'success')
    } catch (error) {
      onToast(errorMessage(error), 'error')
    } finally {
      setBusy(false)
    }
  }

  const activeStageIndex = stages.findIndex((stage) => stage.id === production.current_stage)
  const setupStatus = production.stage_status.setup
  const setupIsCurrent = selectedStage === 'setup'

  return (
    <div className="mx-auto max-w-6xl space-y-5">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <div className="flex items-center gap-2">
            <h1 className="text-xl font-semibold">{project.name}</h1>
            <Badge className="border-pink-500/30 bg-pink-500/10 text-pink-300">
              Sản xuất YouTube bằng AI
            </Badge>
          </div>
          <p className="mt-1 text-sm text-muted-foreground">
            Quy trình sản xuất được lưu trong project và có thể tiếp tục khi mở lại.
          </p>
        </div>
        <span className="flex items-center gap-1.5 text-xs text-muted-foreground">
          {saveState === 'saving' ? <CircleDashed size={14} className="animate-spin" /> : <Save size={14} />}
          {saveState === 'error' ? 'Lưu chưa thành công' : saveState === 'saving' ? 'Đang lưu…' : dirty ? 'Có thay đổi chưa lưu' : 'Đã lưu'}
        </span>
      </div>

      <Card className="p-4">
        <div className="mb-4 flex items-center justify-between">
          <div>
            <h2 className="text-sm font-semibold">Các giai đoạn sản xuất</h2>
            <p className="mt-1 text-xs text-muted-foreground">
              Chỉ giai đoạn đã được duyệt mới mở khóa bước tiếp theo.
            </p>
          </div>
          <Sparkles size={17} className="text-pink-300" />
        </div>
        <div className="grid gap-2 sm:grid-cols-2 xl:grid-cols-4">
          {stages.map((stage, index) => {
            const status = production.stage_status[stage.id]
            const isCurrent = stage.id === production.current_stage
            const isAvailable = index <= activeStageIndex
            const priorApproved = stages
              .slice(0, index)
              .every((item) => production.stage_status[item.id] === 'approved')
            const canOpenStage = stage.id === 'setup'
              || index <= activeStageIndex
              || (priorApproved && (stage.id !== 'script' || Boolean(production.selected_concept_id)))
            return (
              <button
                key={stage.id}
                type="button"
                disabled={!canOpenStage}
                onClick={() => setSelectedStage(stage.id)}
                aria-current={isCurrent ? 'step' : undefined}
                className={`rounded-lg border p-3 text-left transition-colors disabled:cursor-not-allowed ${
                  isCurrent ? 'border-primary bg-primary/10' : 'border-border bg-background'
                } ${!isAvailable ? 'opacity-55' : ''}`}
              >
                <div className="flex items-center justify-between gap-2">
                  <span className="flex size-6 items-center justify-center rounded-full bg-muted text-[11px] font-semibold">
                    {status === 'approved' ? <Check size={13} /> : index + 1}
                  </span>
                  <Badge className={statusClass[status]}>
                    {stageStatusLabels[status]}
                  </Badge>
                </div>
                <p className="mt-2 text-xs font-medium">{stage.label}</p>
              </button>
            )
          })}
        </div>
      </Card>

      {setupIsCurrent ? (
        <Card className="space-y-5 p-5">
          <div>
            <h2 className="font-semibold">Thiết lập dự án</h2>
            <p className="mt-1 text-sm text-muted-foreground">
              Nhập định hướng video và tải hình ảnh tham khảo lên project.
            </p>
          </div>

          <div className="grid gap-4 md:grid-cols-2">
            <Field label="Chủ đề video">
              <Input
                value={inputs.topic}
                onChange={(event) => updateInputs({ topic: event.target.value })}
                placeholder="Ví dụ: The History of the Samurai"
              />
            </Field>
            <Field label="Ngôn ngữ video">
              <Input
                value={inputs.language}
                onChange={(event) => updateInputs({ language: event.target.value })}
                placeholder="Ví dụ: English"
              />
            </Field>
            <Field label="Mô tả sơ bộ nội dung">
              <Textarea
                className="min-h-24"
                value={inputs.script_description}
                onChange={(event) => updateInputs({ script_description: event.target.value })}
                placeholder="Mô tả ý tưởng, thông điệp hoặc những nội dung quan trọng…"
              />
            </Field>
            <Field label="Yêu cầu bổ sung">
              <Textarea
                className="min-h-24"
                value={inputs.additional_requirements}
                onChange={(event) => updateInputs({ additional_requirements: event.target.value })}
                placeholder="Yêu cầu riêng cho nội dung hoặc kênh…"
              />
            </Field>
            <Field label="Đối tượng khán giả">
              <Input
                value={inputs.target_audience}
                onChange={(event) => updateInputs({ target_audience: event.target.value })}
                placeholder="Ví dụ: Người xem phổ thông"
              />
            </Field>
            <Field label="Nền tảng xuất bản">
              <Input
                value={inputs.platform}
                onChange={(event) => updateInputs({ platform: event.target.value })}
                placeholder="YouTube"
              />
            </Field>
            <Field label="Thời lượng mục tiêu">
              <Input
                value={inputs.target_duration}
                onChange={(event) => updateInputs({ target_duration: event.target.value })}
                placeholder="Ví dụ: 8 phút"
              />
            </Field>
            <Field label="Tỷ lệ khung hình">
              <select
                className="h-10 rounded-md border border-input bg-background px-3 text-sm"
                value={inputs.aspect_ratio}
                onChange={(event) => updateInputs({ aspect_ratio: event.target.value })}
              >
                <option value="16:9">16:9</option>
                <option value="9:16">9:16</option>
                <option value="1:1">1:1</option>
              </select>
            </Field>
            <Field label="Phong cách kể chuyện">
              <Input
                value={inputs.storytelling_style}
                onChange={(event) => updateInputs({ storytelling_style: event.target.value })}
                placeholder="Ví dụ: documentary, narrative"
              />
            </Field>
            <Field label="Giọng điệu">
              <Input
                value={inputs.tone}
                onChange={(event) => updateInputs({ tone: event.target.value })}
                placeholder="Ví dụ: gần gũi, bí ẩn, giàu thông tin"
              />
            </Field>
          </div>

          <section className="space-y-3 border-t border-border pt-4">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div>
                <h3 className="text-sm font-semibold">Hình ảnh tham khảo</h3>
                <p className="mt-1 text-xs text-muted-foreground">
                  Ảnh được sao chép vào project để không phụ thuộc file gốc.
                </p>
              </div>
              <Button variant="outline" size="sm" onClick={() => void importReferences()}>
                <Upload size={15} />
                Thêm ảnh
              </Button>
            </div>
            {inputs.reference_images.length ? (
              <div className="space-y-2">
                {inputs.reference_images.map((reference) => (
                  <div
                    key={reference.id}
                    className="flex items-center gap-2 rounded-md border border-border bg-background px-3 py-2"
                  >
                    <FileImage size={15} className="shrink-0 text-muted-foreground" />
                    <span className="min-w-0 flex-1 truncate text-sm">{reference.name}</span>
                    <Button
                      variant="ghost"
                      size="icon"
                      aria-label={`Bỏ ảnh ${reference.name} khỏi danh sách tham khảo`}
                      onClick={() => updateInputs({
                        reference_images: latestInputs.current.reference_images.filter(
                          (item) => item.id !== reference.id,
                        ),
                      })}
                    >
                      <X size={14} />
                    </Button>
                  </div>
                ))}
              </div>
            ) : (
              <p className="rounded-md border border-dashed border-border p-4 text-center text-xs text-muted-foreground">
                Chưa có ảnh tham khảo.
              </p>
            )}
          </section>

          <div className="flex flex-wrap justify-end gap-2 border-t border-border pt-4">
            <Button
              variant="secondary"
              onClick={() => void saveNow()}
              disabled={!dirty || saveState === 'saving'}
            >
              <Save size={15} />
              Lưu thông tin
            </Button>
            {production.current_stage === 'setup' ? (
              <Button
                onClick={() => void approveSetup()}
                disabled={busy || saveState === 'saving' || inputs.topic.trim().length < 3}
              >
                <Check size={15} />
                Duyệt thiết lập dự án
              </Button>
            ) : (
              <Badge className={statusClass.approved}>
                <Check size={13} />
                Thiết lập dự án đã duyệt
              </Badge>
            )}
          </div>
        </Card>
      ) : selectedStage === 'concept' ? (
        <ProductionConceptStage
          project={project}
          production={production}
          onProductionUpdated={onProductionUpdated}
          onStageChange={setSelectedStage}
          onToast={onToast}
        />
      ) : selectedStage === 'script' ? (
        <ProductionScriptStage
          key={project.id}
          project={project}
          production={production}
          onProductionUpdated={onProductionUpdated}
          onToast={onToast}
        />
      ) : selectedStage === 'reference_analysis' || selectedStage === 'visual_bible' ? (
        <ProductionReferenceStage
          key={`${project.id}-${selectedStage}`}
          stage={selectedStage}
          project={project}
          production={production}
          onProductionUpdated={onProductionUpdated}
          onStageChange={setSelectedStage}
          onToast={onToast}
        />
      ) : selectedStage === 'scene_shot_planning' ? (
        <ProductionShotStage
          key={`${project.id}-shots`}
          project={project}
          production={production}
          onProductionUpdated={onProductionUpdated}
          onToast={onToast}
        />
      ) : selectedStage === 'storyboard' ? (
        <ProductionStoryboardStage
          key={`${project.id}-storyboard`}
          project={project}
          production={production}
          onProductionUpdated={onProductionUpdated}
          onToast={onToast}
        />
      ) : selectedStage === 'asset_preparation' ? (
        <ProductionAssetStage
          key={`${project.id}-assets`}
          project={project}
          production={production}
          onProductionUpdated={onProductionUpdated}
          onToast={onToast}
        />
      ) : selectedStage === 'video_generation' ? (
        <ProductionVideoStage
          key={`${project.id}-video`}
          project={project}
          production={production}
          onProductionUpdated={onProductionUpdated}
          onToast={onToast}
        />
      ) : selectedStage === 'voice_audio' ? (
        <ProductionVoiceStage
          key={`${project.id}-voice`}
          project={project}
          production={production}
          onProductionUpdated={onProductionUpdated}
          onToast={onToast}
        />
      ) : selectedStage === 'subtitle_timeline' ? (
        <ProductionTimelineStage
          key={`${project.id}-timeline`}
          project={project}
          production={production}
          onProductionUpdated={onProductionUpdated}
          onToast={onToast}
        />
      ) : selectedStage === 'export' ? (
        <ProductionExportStage
          key={`${project.id}-export`}
          project={project}
          production={production}
          onProductionUpdated={onProductionUpdated}
          onToast={onToast}
        />
      ) : (
        <Card className="space-y-3 p-5">
          <h2 className="font-semibold">
            {stages.find((stage) => stage.id === selectedStage)?.label ?? 'Sản xuất'}
          </h2>
          <p className="text-sm leading-6 text-muted-foreground">
            Giai đoạn này chưa có giao diện chi tiết. Dữ liệu thiết lập, concept và
            kịch bản vẫn được lưu trong project.
          </p>
          <div className="flex flex-wrap gap-2">
            {setupStatus === 'approved' && (
              <Badge className={statusClass.approved}>Thiết lập dự án đã duyệt</Badge>
            )}
            <Button variant="secondary" onClick={() => setSelectedStage('setup')}>
              Quay lại thiết lập dự án
            </Button>
          </div>
        </Card>
      )}
    </div>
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
