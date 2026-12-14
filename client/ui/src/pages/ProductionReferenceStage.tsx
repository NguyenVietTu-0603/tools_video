import { useEffect, useMemo, useState } from 'react'
import { Check, FileImage, Plus, RefreshCw, Sparkles, Trash2 } from 'lucide-react'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import { Textarea } from '@/components/ui/input'
import { callBridge, errorMessage } from '@/lib/bridge'
import type {
  ProductionM3Version,
  ProductionProjectState,
  ProductionReferenceAnalysis,
  ProductionReference,
  ProductionStageId,
  ProductionVisualStyle,
  Project,
} from '@/lib/types'

type BibleId = 'characters' | 'environments' | 'visual_style'
type Props = {
  stage: Extract<ProductionStageId, 'reference_analysis' | 'visual_bible'>
  project: Project
  production: ProductionProjectState
  onProductionUpdated: (production: ProductionProjectState) => void
  onStageChange?: (stage: ProductionStageId) => void
  onToast: (message: string, type?: 'success' | 'error' | 'info') => void
}

const bibleNames: Record<BibleId, string> = {
  characters: 'Character Bible',
  environments: 'Environment Bible',
  visual_style: 'Visual Style Bible',
}

const visualFields: { key: keyof ProductionVisualStyle; label: string; multiline?: boolean; list?: boolean }[] = [
  { key: 'overall_art_direction', label: 'Overall Art Direction', multiline: true },
  { key: 'art_style', label: 'Art Style', multiline: true },
  { key: 'color_palette', label: 'Color Palette', list: true },
  { key: 'lighting', label: 'Lighting', multiline: true },
  { key: 'composition', label: 'Composition', multiline: true },
  { key: 'camera_language', label: 'Camera Language', multiline: true },
  { key: 'texture', label: 'Texture', multiline: true },
  { key: 'rendering_style', label: 'Rendering Style', multiline: true },
  { key: 'character_rendering_rules', label: 'Character Rendering Rules', multiline: true },
  { key: 'environment_rendering_rules', label: 'Environment Rendering Rules', multiline: true },
  { key: 'emotional_expression', label: 'Emotional Expression', multiline: true },
  { key: 'visual_storytelling', label: 'Visual Storytelling', multiline: true },
  { key: 'negative_prompt', label: 'Negative Prompt', multiline: true },
  { key: 'consistency_rules', label: 'Consistency Rules', list: true },
  { key: 'master_visual_prompt', label: 'Master Visual Prompt', multiline: true },
]

export function ProductionReferenceStage({
  stage,
  project,
  production,
  onProductionUpdated,
  onStageChange,
  onToast,
}: Props) {
  const [busy, setBusy] = useState(false)
  const [selectedImageId, setSelectedImageId] = useState<string | null>(null)
  const [selectedBible, setSelectedBible] = useState<BibleId>('characters')
  const [previewUrls, setPreviewUrls] = useState<Record<string, string>>({})
  const [manualPrompt, setManualPrompt] = useState('')
  const [manualOutput, setManualOutput] = useState('')

  const references = production.inputs.reference_images
  const referenceSignature = JSON.stringify(references.map(({ id, path }) => ({ id, path })))
  const activeImages = useMemo(
    () => Object.values(production.m3.images).filter((image) => image.active),
    [production.m3.images],
  )
  const selectedImage = activeImages.find((image) => image.id === selectedImageId)
    ?? activeImages[0]
  const currentBible = production.m3.bibles[selectedBible]
  const currentContent = (currentBible.current?.content ?? {}) as Record<string, unknown>
  const draftKey = `${selectedBible}:${currentBible.current_version_id ?? 'empty'}`
  const [draftState, setDraftState] = useState({
    key: '',
    content: {} as Record<string, unknown>,
    dirty: false,
    compareVersionId: '',
  })
  const activeDraft = draftState.key === draftKey
    ? draftState
    : { key: draftKey, content: currentContent, dirty: false, compareVersionId: '' }
  const contentDraft = activeDraft.content
  const draftDirty = activeDraft.dirty
  const compareVersionId = activeDraft.compareVersionId
  const synthesis = production.m3.synthesis_versions.find(
    (version) => version.id === production.m3.current_synthesis_id,
  )

  useEffect(() => {
    let active = true
    void callBridge((api) => api.sync_production_references(project.folder))
      .then((updated) => {
        if (active) onProductionUpdated(updated)
      })
      .catch((error: unknown) => {
        if (active) onToast(errorMessage(error), 'error')
      })
    return () => {
      active = false
    }
  }, [onProductionUpdated, onToast, project.folder])

  useEffect(() => {
    let active = true
    const entries = JSON.parse(referenceSignature) as ProductionReference[]
    const resolveUrls = async () => {
      const urls = await Promise.all(entries.map(async (reference) => {
        const path = `${project.folder}\\${reference.path.replace(/[\\/]/g, '\\')}`
        const url = await callBridge((api) => api.media_url(path))
        return [reference.id, url] as const
      }))
      if (active) setPreviewUrls(Object.fromEntries(urls))
    }
    void resolveUrls().catch((error: unknown) => onToast(errorMessage(error), 'error'))
    return () => {
      active = false
    }
  }, [onToast, project.folder, referenceSignature])

  const applyUpdated = (updated: ProductionProjectState) => {
    onProductionUpdated(updated)
  }

  const run = async (action: () => Promise<ProductionProjectState>, success?: string) => {
    setBusy(true)
    try {
      applyUpdated(await action())
      if (success) onToast(success, 'success')
      return true
    } catch (error) {
      onToast(errorMessage(error), 'error')
      return false
    } finally {
      setBusy(false)
    }
  }

  const updateDraft = (
    update: (content: Record<string, unknown>) => Record<string, unknown>,
  ) => {
    setDraftState((current) => {
      const base = current.key === draftKey
        ? current
        : { key: draftKey, content: currentContent, dirty: false, compareVersionId: '' }
      return {
        ...base,
        content: update(base.content),
        dirty: true,
      }
    })
  }

  const importReferences = async () => {
    setBusy(true)
    try {
      const imported = await callBridge((api) => api.import_production_references(project.folder))
      if (!imported.length) return
      await callBridge((api) => api.save_production_inputs(project.folder, {
        ...production.inputs,
        reference_images: [...references, ...imported],
      }))
      applyUpdated(await callBridge((api) => api.sync_production_references(project.folder)))
      onToast(`Đã thêm ${imported.length} ảnh tham khảo.`, 'success')
    } catch (error) {
      onToast(errorMessage(error), 'error')
    } finally {
      setBusy(false)
    }
  }

  const removeReference = async (reference: ProductionReference) => {
    await run(
      () => callBridge((api) => api.remove_production_reference(project.folder, reference.id)),
      'Đã xóa ảnh tham khảo.',
    )
  }

  const setPriority = (group: 'character' | 'environment' | 'visual_style', id: string, enabled: boolean) => {
    const current = production.m3.priorities[group]
    const priorities = {
      ...production.m3.priorities,
      [group]: enabled ? [...current, id] : current.filter((value) => value !== id),
    }
    void run(
      () => callBridge((api) =>
        api.set_production_reference_priorities(project.folder, priorities),
      ),
    )
  }

  const generateBible = (documentId: BibleId) => run(
    () => callBridge((api) => api.generate_production_bible(project.folder, documentId)),
    `${bibleNames[documentId]} đã được tạo thành phiên bản mới.`,
  )

  const buildManualPrompt = async () => {
    setBusy(true)
    try {
      const result = await callBridge((api) => api.build_manual_reference_prompt(project.folder))
      setManualPrompt(result.prompt)
      onToast('Đã tạo master prompt. Copy rồi gửi kèm ảnh cho ChatGPT.', 'success')
    } catch (error) {
      onToast(errorMessage(error), 'error')
    } finally {
      setBusy(false)
    }
  }

  const importManualAnalysis = async () => {
    const ok = await run(
      () => callBridge((api) => api.import_manual_reference_analysis(project.folder, manualOutput)),
      'Đã nhập kết quả phân tích.',
    )
    if (ok) {
      setManualOutput('')
      onStageChange?.('visual_bible')
    }
  }

  const saveBible = async (
    content: Record<string, unknown>,
    note = 'Chỉnh sửa thủ công',
  ) => {
    const saved = await run(
      () => callBridge((api) =>
        api.save_production_bible(project.folder, selectedBible, content, note),
      ),
      'Đã lưu phiên bản Visual Bible.',
    )
    if (saved) {
      setDraftState((current) => (
        current.key === draftKey ? { ...current, dirty: false } : current
      ))
    }
  }

  const updateContent = (patch: Record<string, unknown>) => {
    updateDraft((current) => ({ ...current, ...patch }))
  }

  const updateEntity = (index: number, patch: Record<string, unknown>) => {
    updateDraft((current) => {
      const items = Array.isArray(current.items)
        ? [...current.items] as Record<string, unknown>[]
        : []
      items[index] = { ...items[index], ...patch }
      return { ...current, items }
    })
  }

  const addEntity = () => {
    const id = crypto.randomUUID()
    updateDraft((current) => {
      const items = Array.isArray(current.items)
        ? [...current.items] as Record<string, unknown>[]
        : []
      items.push(selectedBible === 'characters'
        ? {
            id, name: '', role: '', appearance: '', body_proportions: '', face: '',
            wardrobe: '', colors: [], recognition_features: '', expressions: '',
            art_style: '', image_prompt: '', negative_prompt: '', reference_image_ids: [],
            approved: false,
          }
        : {
            id, name: '', description: '', environment_type: '', space: '',
            architecture: '', terrain: '', objects: [], lighting: '', colors: [],
            time_of_day: '', visual_style: '', environment_prompt: '',
            reference_image_ids: [], approved: false,
          })
      return { ...current, items }
    })
  }

  const removeEntity = (index: number) => {
    updateDraft((current) => {
      const items = Array.isArray(current.items)
        ? [...current.items] as Record<string, unknown>[]
        : []
      items.splice(index, 1)
      return { ...current, items }
    })
  }

  const approveEntity = async (index: number) => {
    const items = Array.isArray(contentDraft.items)
      ? [...contentDraft.items] as Record<string, unknown>[]
      : []
    items[index] = { ...items[index], approved: !items[index].approved }
    const content = { ...contentDraft, items }
    updateDraft(() => content)
    await saveBible(content, 'Duyệt mục Character/Environment')
  }

  const regenerateEntity = async (index: number) => {
    if (selectedBible === 'visual_style') return
    const items = Array.isArray(contentDraft.items)
      ? [...contentDraft.items] as Record<string, unknown>[]
      : []
    const item = items[index]
    if (!item) return
    setBusy(true)
    try {
      const response = await callBridge((api) =>
        api.regenerate_production_bible_item(
          project.folder,
          selectedBible,
          String(item.id),
        ),
      )
      items[index] = response.item
      updateDraft((current) => ({ ...current, items }))
      onToast('Đã tạo bản xem trước. Lưu chỉnh sửa để áp dụng.', 'info')
    } catch (error) {
      onToast(errorMessage(error), 'error')
    } finally {
      setBusy(false)
    }
  }

  const restoreBibleVersion = (version: ProductionM3Version<Record<string, unknown>>) => run(
    () => callBridge((api) =>
      api.restore_production_bible_version(project.folder, selectedBible, version.id),
    ),
    'Đã khôi phục thành một phiên bản mới; cần duyệt lại.',
  )

  const submitBibles = () => run(
    () => callBridge((api) => api.submit_production_bibles_for_approval(project.folder)),
    'Đã gửi ba tài liệu đi duyệt.',
  )

  const approveBible = (documentId: BibleId) => run(
    () => callBridge((api) => api.approve_production_bible(project.folder, documentId)),
    `${bibleNames[documentId]} đã được duyệt.`,
  )

  return stage === 'reference_analysis' ? (
    <div className="space-y-5">
      <Card className="space-y-4 p-5">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <h2 className="font-semibold">Reference Image Analysis</h2>
            <p className="mt-1 text-sm text-muted-foreground">
              Ảnh được gửi riêng từng ảnh tới Gemini; kết quả đã lưu có thể tiếp tục sau khi mở lại project.
            </p>
          </div>
          <Button variant="outline" onClick={() => void importReferences()} disabled={busy}>
            <Plus size={15} /> Thêm ảnh
          </Button>
        </div>

        {references.length ? (
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
            {references.map((reference) => {
              const image = production.m3.images[reference.id]
              return (
                <button
                  type="button"
                  key={reference.id}
                  onClick={() => setSelectedImageId(reference.id)}
                  className={`overflow-hidden rounded-lg border text-left ${
                    selectedImage?.id === reference.id ? 'border-primary' : 'border-border'
                  }`}
                >
                  {previewUrls[reference.id] ? (
                    <img
                      src={previewUrls[reference.id]}
                      alt={reference.name}
                      className="h-36 w-full bg-muted object-contain"
                    />
                  ) : (
                    <div className="flex h-36 items-center justify-center bg-muted">
                      <FileImage size={24} className="text-muted-foreground" />
                    </div>
                  )}
                  <div className="flex items-center justify-between gap-2 p-2.5">
                    <span className="min-w-0 truncate text-xs">{reference.name}</span>
                    <Badge className="shrink-0">
                      {image?.stale ? 'Cần phân tích lại' : image?.status ?? 'Chưa phân tích'}
                    </Badge>
                  </div>
                </button>
              )
            })}
          </div>
        ) : (
          <p className="rounded-md border border-dashed border-border p-6 text-center text-sm text-muted-foreground">
            Chưa có ảnh tham khảo. Thêm ảnh để bắt đầu phân tích.
          </p>
        )}

        {selectedImage && (
          <div className="grid gap-4 border-t border-border pt-4 lg:grid-cols-[minmax(0,1.3fr)_minmax(260px,1fr)]">
            <div className="space-y-3">
              {previewUrls[selectedImage.id] && (
                <img
                  src={previewUrls[selectedImage.id]}
                  alt={selectedImage.metadata.name ?? 'Reference'}
                  className="max-h-[440px] w-full rounded-md bg-muted object-contain"
                />
              )}
              <div className="flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
                <span>{selectedImage.metadata.width} × {selectedImage.metadata.height}</span>
                <span>{formatBytes(selectedImage.metadata.size_bytes)}</span>
                <span>{selectedImage.metadata.mime_type}</span>
                <Button
                  variant="ghost"
                  size="sm"
                  className="ml-auto text-destructive"
                  onClick={() => {
                    const reference = references.find((item) => item.id === selectedImage.id)
                    if (reference) void removeReference(reference)
                  }}
                  disabled={busy}
                >
                  <Trash2 size={14} /> Xóa ảnh
                </Button>
              </div>
              {selectedImage.error && (
                <p className="text-sm text-destructive">{selectedImage.error}</p>
              )}
            </div>
            <AnalysisResult
              result={selectedImage.analysis_versions.find(
                (version) => version.id === selectedImage.current_analysis_id,
              )?.result}
            />
          </div>
        )}

      </Card>

      <Card className="space-y-4 p-5">
        <div>
          <h3 className="font-semibold">Phân tích thủ công (ChatGPT)</h3>
          <p className="mt-1 text-xs text-muted-foreground">
            Tạo master prompt kèm danh sách ảnh, gửi cho ChatGPT cùng ảnh, rồi dán JSON trả về. Sau khi nhập thành công, tools tự tổng hợp và chuyển sang Visual Bible.
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <Button
            variant="secondary"
            onClick={() => void buildManualPrompt()}
            disabled={busy || !references.length}
          >
            Tạo master prompt
          </Button>
          <Button
            variant="outline"
            onClick={() => {
              void navigator.clipboard.writeText(manualPrompt).then(
                () => onToast('Đã copy master prompt.', 'success'),
                () => onToast('Không copy được, hãy chọn và copy thủ công.', 'error'),
              )
            }}
            disabled={!manualPrompt}
          >
            Copy prompt
          </Button>
        </div>
        {manualPrompt && (
          <label className="grid gap-1.5">
            <span className="text-xs font-medium">Master prompt</span>
            <Textarea
              className="min-h-48 font-mono text-xs"
              value={manualPrompt}
              onChange={(event) => setManualPrompt(event.target.value)}
            />
          </label>
        )}
        <label className="grid gap-1.5">
          <span className="text-xs font-medium">Kết quả JSON từ ChatGPT</span>
          <Textarea
            className="min-h-32 font-mono text-xs"
            value={manualOutput}
            placeholder={'{\n  "analyses": [\n    { "reference_id": "...", "analysis": { ... } }\n  ]\n}'}
            onChange={(event) => setManualOutput(event.target.value)}
          />
        </label>
        <Button
          onClick={() => void importManualAnalysis()}
          disabled={busy || !manualOutput.trim()}
        >
          Nhập kết quả phân tích
        </Button>
      </Card>

      <Card className="space-y-4 p-5">
        <div>
          <h3 className="font-semibold">Tổng hợp phong cách và ưu tiên ảnh</h3>
          <p className="mt-1 text-xs text-muted-foreground">
            Chọn ảnh tham chiếu ưu tiên theo nhóm trước khi tổng hợp. Khác biệt giữa ảnh được giữ riêng, không ép thành một phong cách.
          </p>
        </div>
        <div className="grid gap-4 md:grid-cols-3">
          {([
            ['character', 'Character'],
            ['environment', 'Environment'],
            ['visual_style', 'Visual Style'],
          ] as const).map(([group, label]) => (
            <fieldset key={group} className="space-y-2 rounded-md border border-border p-3">
              <legend className="px-1 text-sm font-medium">{label}</legend>
              {references.map((reference) => (
                <label key={reference.id} className="flex items-center gap-2 text-xs">
                  <input
                    type="checkbox"
                    checked={production.m3.priorities[group].includes(reference.id)}
                    onChange={(event) => setPriority(group, reference.id, event.target.checked)}
                    disabled={busy}
                  />
                  <span className="truncate">{reference.name}</span>
                </label>
              ))}
            </fieldset>
          ))}
        </div>
        {synthesis?.result && (
          <pre className="max-h-72 overflow-auto rounded-md bg-muted p-3 text-xs leading-5">
            {JSON.stringify(synthesis.result, null, 2)}
          </pre>
        )}
      </Card>
    </div>
  ) : (
    <div className="space-y-5">
      <Card className="space-y-4 p-5">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <h2 className="font-semibold">Visual Bible</h2>
            <p className="mt-1 text-sm text-muted-foreground">
              Tạo, chỉnh sửa và duyệt riêng từng tài liệu. Mọi lần tạo, lưu hoặc khôi phục được lưu thành phiên bản mới.
            </p>
          </div>
          <Badge className={production.stage_status.reference_analysis === 'approved'
            ? 'border-emerald-500/30 bg-emerald-500/10 text-emerald-300'
            : 'border-amber-500/30 bg-amber-500/10 text-amber-300'}
          >
            {production.stage_status.reference_analysis === 'approved'
              ? 'Phân tích đã duyệt'
              : 'Cần duyệt phân tích'}
          </Badge>
        </div>
        <div className="flex flex-wrap gap-2">
          {(Object.keys(bibleNames) as BibleId[]).map((id) => (
            <Button
              key={id}
              variant={selectedBible === id ? 'default' : 'outline'}
              size="sm"
              onClick={() => setSelectedBible(id)}
            >
              {bibleNames[id]}
              <Badge className="ml-1">
                {production.m3.bibles[id].status}
              </Badge>
            </Button>
          ))}
        </div>

        <div className="flex flex-wrap gap-2">
          <Button
            onClick={() => void generateBible(selectedBible)}
            disabled={busy || !production.m3.approved_synthesis_id}
          >
            <Sparkles size={15} /> {currentBible.current ? 'Tạo lại bằng AI' : 'Tạo bằng AI'}
          </Button>
          <Button
            variant="secondary"
            onClick={() => void saveBible(contentDraft)}
            disabled={busy || !draftDirty}
          >
            Lưu chỉnh sửa
          </Button>
          {selectedBible !== 'visual_style' && (
            <Button variant="outline" onClick={addEntity} disabled={busy}>
              <Plus size={15} /> Thêm {selectedBible === 'characters' ? 'nhân vật' : 'bối cảnh'}
            </Button>
          )}
        </div>

        <div className="space-y-4 border-t border-border pt-4">
          {selectedBible === 'visual_style' ? (
            <div className="grid gap-4 md:grid-cols-2">
              {visualFields.map((field) => (
                <label key={field.key} className="grid gap-1.5">
                  <span className="text-xs font-medium">{field.label}</span>
                  <Textarea
                    className={field.key === 'master_visual_prompt' ? 'min-h-36' : 'min-h-20'}
                    value={field.list
                      ? asStringList(contentDraft[field.key]).join('\n')
                      : String(contentDraft[field.key] ?? '')}
                    onChange={(event) => updateContent({
                      [field.key]: field.list
                        ? event.target.value.split('\n').map((item) => item.trim()).filter(Boolean)
                        : event.target.value,
                    })}
                    placeholder={field.list ? 'Mỗi mục một dòng' : ''}
                  />
                </label>
              ))}
            </div>
          ) : (
            <EntityEditor
              documentId={selectedBible}
              content={contentDraft}
              references={references}
              busy={busy}
              onUpdate={updateEntity}
              onRemove={removeEntity}
              onApprove={(index) => void approveEntity(index)}
              onRegenerate={(index) => void regenerateEntity(index)}
            />
          )}
        </div>

        <div className="flex flex-wrap items-center gap-2 border-t border-border pt-4">
          <select
            className="h-9 rounded-md border border-input bg-background px-2 text-xs"
            value={compareVersionId}
            onChange={(event) => setDraftState((current) => {
              const base = current.key === draftKey
                ? current
                : { key: draftKey, content: currentContent, dirty: false, compareVersionId: '' }
              return { ...base, compareVersionId: event.target.value }
            })}
          >
            <option value="">Lịch sử phiên bản</option>
            {currentBible.versions.map((version) => (
              <option key={version.id} value={version.id}>
                v{version.number} · {version.source ?? 'AI'} · {version.created_at}
              </option>
            ))}
          </select>
          {compareVersionId && compareVersionId !== currentBible.current_version_id && (
            <Button
              variant="outline"
              size="sm"
              onClick={() => {
                const version = currentBible.versions.find((item) => item.id === compareVersionId)
                if (version) restoreBibleVersion(version)
              }}
              disabled={busy}
            >
              Khôi phục phiên bản này
            </Button>
          )}
          {currentBible.status === 'waiting_approval' && (
            <Button
              variant="secondary"
              size="sm"
              onClick={() => approveBible(selectedBible)}
              disabled={busy}
            >
              <Check size={14} /> Duyệt {bibleNames[selectedBible]}
            </Button>
          )}
          {currentBible.status === 'approved' && (
            <Badge className="border-emerald-500/30 bg-emerald-500/10 text-emerald-300">
              Đã duyệt phiên bản hiện tại
            </Badge>
          )}
          {currentBible.error && <span className="text-xs text-destructive">{currentBible.error}</span>}
        </div>
        <div className="flex flex-wrap gap-2 border-t border-border pt-4">
          <Button
            variant="outline"
            onClick={submitBibles}
            disabled={busy || production.m3.status === 'approved'}
          >
            Gửi ba tài liệu đi duyệt
          </Button>
          {production.m3.status === 'approved' && (
            <Badge className="border-emerald-500/30 bg-emerald-500/10 text-emerald-300">
              M3 đã duyệt; M4 chưa được mở tự động
            </Badge>
          )}
        </div>
      </Card>
    </div>
  )
}

function EntityEditor({
  documentId,
  content,
  references,
  busy,
  onUpdate,
  onRemove,
  onApprove,
  onRegenerate,
}: {
  documentId: Exclude<BibleId, 'visual_style'>
  content: Record<string, unknown>
  references: ProductionReference[]
  busy: boolean
  onUpdate: (index: number, patch: Record<string, unknown>) => void
  onRemove: (index: number) => void
  onApprove: (index: number) => void
  onRegenerate: (index: number) => void
}) {
  const items = Array.isArray(content.items) ? content.items as Record<string, unknown>[] : []
  return items.length ? (
    <div className="space-y-3">
      {items.map((item, index) => {
        const complete = documentId === 'characters'
          ? Boolean(String(item.appearance ?? '').trim() && String(item.image_prompt ?? '').trim())
          : Boolean(String(item.description ?? '').trim() && String(item.environment_prompt ?? '').trim())
        return (
          <Card key={String(item.id ?? index)} className="space-y-4 p-4">
            <div className="flex items-center justify-between gap-2">
              <h3 className="font-medium">{String(item.name || `Mục ${index + 1}`)}</h3>
              <div className="flex gap-2">
                <Button
                  size="sm"
                  variant="outline"
                  onClick={() => onRegenerate(index)}
                  disabled={busy || !String(item.name ?? '').trim()}
                >
                  <RefreshCw size={14} /> Tạo lại
                </Button>
                <Button
                  size="sm"
                  variant={item.approved ? 'secondary' : 'outline'}
                  onClick={() => onApprove(index)}
                  disabled={busy || !String(item.name ?? '').trim() || !complete}
                >
                  <Check size={14} /> {item.approved ? 'Bỏ duyệt' : 'Duyệt mục'}
                </Button>
                <Button
                  size="icon"
                  variant="ghost"
                  aria-label={`Xóa ${String(item.name || 'mục')}`}
                  onClick={() => onRemove(index)}
                  disabled={busy}
                >
                  <Trash2 size={14} />
                </Button>
              </div>
            </div>
            <div className="grid gap-3 md:grid-cols-2">
              {Object.entries(item)
                .filter(([key]) => key !== 'id' && key !== 'approved')
                .map(([key, value]) => {
                  const list = Array.isArray(value)
                  if (key === 'reference_image_ids') {
                    const selectedIds = asStringList(value)
                    return (
                      <fieldset key={key} className="space-y-2 rounded-md border border-border p-3">
                        <legend className="px-1 text-xs font-medium">Ảnh tham chiếu</legend>
                        {references.map((reference) => (
                          <label key={reference.id} className="flex items-center gap-2 text-xs">
                            <input
                              type="checkbox"
                              checked={selectedIds.includes(reference.id)}
                              disabled={busy}
                              onChange={(event) => {
                                const next = event.target.checked
                                  ? [...selectedIds, reference.id]
                                  : selectedIds.filter((id) => id !== reference.id)
                                onUpdate(index, { reference_image_ids: next })
                              }}
                            />
                            <span className="truncate">{reference.name}</span>
                          </label>
                        ))}
                        {!references.length && (
                          <p className="text-xs text-muted-foreground">Chưa có ảnh tham khảo.</p>
                        )}
                      </fieldset>
                    )
                  }
                  return (
                    <label key={key} className="grid gap-1.5">
                      <span className="text-xs font-medium">{fieldLabel(key)}</span>
                      <Textarea
                        className="min-h-20"
                        value={list ? asStringList(value).join('\n') : String(value ?? '')}
                        onChange={(event) => onUpdate(index, {
                          [key]: list
                            ? event.target.value.split('\n').map((entry) => entry.trim()).filter(Boolean)
                            : event.target.value,
                        })}
                        placeholder={list ? 'Mỗi mục một dòng' : ''}
                      />
                    </label>
                  )
                })}
            </div>
            <p className="text-[11px] text-muted-foreground">
              ID: {String(item.id ?? '')} · Nguồn tham chiếu: {asStringList(item.reference_image_ids).join(', ') || 'chưa chọn'}
            </p>
          </Card>
        )
      })}
    </div>
  ) : (
    <p className="rounded-md border border-dashed border-border p-5 text-sm text-muted-foreground">
      Chưa có {documentId === 'characters' ? 'nhân vật' : 'bối cảnh'} nào. Tạo bằng AI hoặc thêm mục mới.
    </p>
  )
}

function AnalysisResult({
  result,
}: {
  result: ProductionReferenceAnalysis | undefined
}) {
  if (!result) {
    return (
      <p className="flex items-center gap-2 text-sm text-muted-foreground">
        <FileImage size={16} /> Chưa có kết quả phân tích cho ảnh này.
      </p>
    )
  }
  return (
    <div className="space-y-3">
      <p className="text-sm leading-6">{String(result.summary ?? '')}</p>
      {([
        ['character', 'Character'],
        ['environment', 'Environment'],
        ['visual_style', 'Visual Style'],
        ['narrative_illustration', 'Narrative Illustration'],
      ] as const).map(([key, label]) => {
        const category = result[key]
        if (!category) return null
        return (
          <div key={key} className="rounded-md border border-border p-3">
            <h3 className="mb-2 text-xs font-semibold">{label}</h3>
            {([
              ['observable', 'Quan sát được'],
              ['inferred', 'Suy luận'],
              ['recommendations', 'Đề xuất'],
            ] as const).map(([field, title]) => {
              const values = asStringList(category[field])
              return values.length ? (
                <div key={field} className="mb-2 last:mb-0">
                  <p className="text-[11px] font-medium text-muted-foreground">{title}</p>
                  <ul className="list-disc pl-4 text-xs leading-5">
                    {values.map((value, index) => <li key={`${field}-${index}`}>{value}</li>)}
                  </ul>
                </div>
              ) : null
            })}
          </div>
        )
      })}
    </div>
  )
}

function fieldLabel(value: string) {
  return value.replace(/_/g, ' ').replace(/\b\w/g, (letter) => letter.toUpperCase())
}

function asStringList(value: unknown): string[] {
  return Array.isArray(value) ? value.filter((item): item is string => typeof item === 'string') : []
}

function formatBytes(value?: number) {
  if (!value) return '—'
  return value >= 1024 * 1024
    ? `${(value / (1024 * 1024)).toFixed(1)} MiB`
    : `${Math.round(value / 1024)} KiB`
}
