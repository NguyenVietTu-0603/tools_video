import { useCallback, useEffect, useMemo, useRef, useState, type SyntheticEvent } from 'react'
import {
  ArrowDown,
  ArrowUp,
  Check,
  Clock3,
  Eye,
  History,
  Plus,
  RotateCcw,
  Save,
  Send,
  Sparkles,
  Trash2,
  X,
} from 'lucide-react'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import { Input, Textarea } from '@/components/ui/input'
import { callBridge, errorMessage } from '@/lib/bridge'
import type {
  ProductionProjectState,
  ProductionScriptEditOperation,
  ProductionScriptSection,
  ProductionScriptVersion,
  Project,
} from '@/lib/types'

type Props = {
  project: Project
  production: ProductionProjectState
  onProductionUpdated: (production: ProductionProjectState) => void
  onToast: (message: string, type?: 'success' | 'error' | 'info') => void
}

type Selection = {
  sectionId: string
  start: number
  end: number
  selectedText: string
  baseContent: string
}

type EditPreview = Selection & {
  replacement: string
  operation: ProductionScriptEditOperation
}

type VersionView = {
  version: ProductionScriptVersion
  sections: ProductionScriptSection[]
}

const editOperations: { value: ProductionScriptEditOperation; label: string }[] = [
  { value: 'rewrite', label: 'Viết lại' },
  { value: 'expand', label: 'Mở rộng' },
  { value: 'shorten', label: 'Rút ngắn' },
  { value: 'tone', label: 'Thay đổi giọng văn' },
  { value: 'engage', label: 'Tăng tính hấp dẫn' },
  { value: 'natural', label: 'Viết tự nhiên hơn' },
  { value: 'audience', label: 'Điều chỉnh theo khán giả' },
  { value: 'add_information', label: 'Bổ sung thông tin' },
  { value: 'remove_unnecessary', label: 'Loại bỏ nội dung thừa' },
  { value: 'custom', label: 'Yêu cầu tùy chỉnh' },
]

export function ProductionScriptStage({
  project,
  production,
  onProductionUpdated,
  onToast,
}: Props) {
  const [sections, setSections] = useState(production.script_sections)
  const sectionsRef = useRef(sections)
  const dirtyRef = useRef(false)
  const saveTimer = useRef<ReturnType<typeof setTimeout> | null>(null)
  const [selectedSectionId, setSelectedSectionId] = useState(sections[0]?.id ?? '')
  const [dirty, setDirty] = useState(false)
  const [saveState, setSaveState] = useState<'saved' | 'saving' | 'error'>('saved')
  const [generating, setGenerating] = useState(false)
  const [targetDuration, setTargetDuration] = useState(
    production.script.target_duration || production.inputs.target_duration,
  )
  const [durationSaving, setDurationSaving] = useState(false)
  const [operation, setOperation] = useState<ProductionScriptEditOperation>('rewrite')
  const [customInstruction, setCustomInstruction] = useState('')
  const [selection, setSelection] = useState<Selection | null>(null)
  const [editPreview, setEditPreview] = useState<EditPreview | null>(null)
  const [editingWithAi, setEditingWithAi] = useState(false)
  const [optimizingDuration, setOptimizingDuration] = useState(false)
  const [optimizationPreview, setOptimizationPreview] = useState<ProductionScriptSection[] | null>(null)
  const [previewVersion, setPreviewVersion] = useState<VersionView | null>(null)
  const [leftVersionId, setLeftVersionId] = useState('')
  const [rightVersionId, setRightVersionId] = useState('')
  const [comparison, setComparison] = useState<{
    left: VersionView
    right: VersionView
  } | null>(null)
  const [busyAction, setBusyAction] = useState(false)

  const selectedSection = sections.find((section) => section.id === selectedSectionId) ?? null
  const versions = production.script_versions
  const sectionVersions = useMemo(
    () => versions.filter((version) =>
      !selectedSectionId || version.section_ids.includes(selectedSectionId),
    ).slice().reverse(),
    [selectedSectionId, versions],
  )
  const effectiveLeftVersionId = leftVersionId
    || versions[Math.max(0, versions.length - 2)]?.id
    || ''
  const effectiveRightVersionId = rightVersionId
    || versions[versions.length - 1]?.id
    || ''
  const totals = estimateLocally(
    sections,
    production.inputs.language,
    production.inputs.storytelling_style,
    targetDuration,
  )

  const persistSections = useCallback(async (
    next: ProductionScriptSection[],
    source: 'ai' | 'manual' = 'manual',
    note = '',
  ) => {
    if (saveTimer.current) {
      clearTimeout(saveTimer.current)
      saveTimer.current = null
    }
    setSaveState('saving')
    try {
      const updated = await callBridge((api) =>
        api.save_production_script(project.folder, next, source, note),
      )
      sectionsRef.current = updated.script_sections
      setSections(updated.script_sections)
      dirtyRef.current = false
      setDirty(false)
      setSaveState('saved')
      onProductionUpdated(updated)
      return updated
    } catch (error) {
      setSaveState('error')
      onToast(errorMessage(error), 'error')
      return null
    }
  }, [onProductionUpdated, onToast, project.folder])

  useEffect(() => {
    if (!dirty) return
    if (saveTimer.current) clearTimeout(saveTimer.current)
    saveTimer.current = setTimeout(() => {
      saveTimer.current = null
      void persistSections(sectionsRef.current, 'manual', 'Tự động lưu chỉnh sửa')
    }, 750)
    return () => {
      if (saveTimer.current) clearTimeout(saveTimer.current)
      saveTimer.current = null
    }
  }, [dirty, persistSections, sections])

  useEffect(() => () => {
    if (saveTimer.current) clearTimeout(saveTimer.current)
    if (dirtyRef.current) {
      void persistSections(sectionsRef.current, 'manual', 'Tự động lưu khi rời trình soạn thảo')
    }
  }, [persistSections])

  const updateSections = (next: ProductionScriptSection[]) => {
    const ordered = next.map((section, order) => ({ ...section, order }))
    sectionsRef.current = ordered
    dirtyRef.current = true
    setSections(ordered)
    setDirty(true)
  }

  const updateSection = (sectionId: string, patch: Partial<ProductionScriptSection>) => {
    updateSections(sectionsRef.current.map((section) =>
      section.id === sectionId ? { ...section, ...patch } : section,
    ))
    setSelection(null)
  }

  const saveNow = () => persistSections(sectionsRef.current, 'manual', 'Lưu chỉnh sửa thủ công')

  const generateScript = async () => {
    if (dirtyRef.current) {
      const saved = await persistSections(
        sectionsRef.current,
        'manual',
        'Lưu trước khi tạo lại kịch bản',
      )
      if (!saved) return
    }
    setGenerating(true)
    try {
      const updated = await callBridge((api) =>
        api.generate_production_script(project.folder),
      )
      sectionsRef.current = updated.script_sections
      setSections(updated.script_sections)
      setSelectedSectionId(updated.script_sections[0]?.id ?? '')
      setDirty(false)
      dirtyRef.current = false
      setSaveState('saved')
      setEditPreview(null)
      onProductionUpdated(updated)
      onToast('Kịch bản mới đã được lưu thành phiên bản AI.', 'success')
    } catch (error) {
      onToast(errorMessage(error), 'error')
    } finally {
      setGenerating(false)
    }
  }

  const saveTargetDuration = async () => {
    setDurationSaving(true)
    try {
      const updated = await callBridge((api) =>
        api.set_production_script_target_duration(project.folder, targetDuration),
      )
      onProductionUpdated(updated)
    } catch (error) {
      onToast(errorMessage(error), 'error')
    } finally {
      setDurationSaving(false)
    }
  }

  const addSection = () => {
    const section: ProductionScriptSection = {
      id: newId(),
      title: 'Section mới',
      kind: 'supporting',
      narration: '',
      objective: '',
      word_count: 0,
      estimated_reading_seconds: 0,
      content_notes: '',
      order: sectionsRef.current.length,
    }
    updateSections([...sectionsRef.current, section])
    setSelectedSectionId(section.id)
  }

  const removeSection = (sectionId: string) => {
    const next = sectionsRef.current.filter((section) => section.id !== sectionId)
    updateSections(next)
    if (selectedSectionId === sectionId) setSelectedSectionId(next[0]?.id ?? '')
  }

  const moveSection = (sectionId: string, offset: -1 | 1) => {
    const current = sectionsRef.current
    const index = current.findIndex((section) => section.id === sectionId)
    const target = index + offset
    if (index < 0 || target < 0 || target >= current.length) return
    const reordered = current.slice()
    ;[reordered[index], reordered[target]] = [reordered[target], reordered[index]]
    updateSections(reordered)
  }

  const captureSelection = (event: SyntheticEvent<HTMLTextAreaElement>) => {
    const element = event.currentTarget
    const start = element.selectionStart
    const end = element.selectionEnd
    setSelection({
      sectionId: selectedSectionId,
      start,
      end,
      selectedText: element.value.slice(start, end),
      baseContent: element.value,
    })
  }

  const requestAiEdit = async () => {
    if (!selectedSection) return
    if (operation === 'custom' && !customInstruction.trim()) {
      onToast('Nhập yêu cầu tùy chỉnh trước khi gọi AI.', 'info')
      return
    }
    const targetSelection = selection?.sectionId === selectedSection.id
      && selection.baseContent === selectedSection.narration
      && selection.end > selection.start
      ? selection
      : {
          sectionId: selectedSection.id,
          start: 0,
          end: selectedSection.narration.length,
          selectedText: '',
          baseContent: selectedSection.narration,
        }
    setEditingWithAi(true)
    try {
      const result = await callBridge((api) =>
        api.edit_production_script_section({
          folder: project.folder,
          sections: sectionsRef.current,
          target_section_id: selectedSection.id,
          operation,
          custom_instruction: customInstruction,
          selected_text: targetSelection.selectedText,
        }),
      )
      setEditPreview({
        ...targetSelection,
        replacement: result.replacement,
        operation,
      })
    } catch (error) {
      onToast(errorMessage(error), 'error')
    } finally {
      setEditingWithAi(false)
    }
  }

  const applyAiEdit = async () => {
    if (!editPreview) return
    const current = sectionsRef.current.find(
      (section) => section.id === editPreview.sectionId,
    )
    if (!current || current.narration !== editPreview.baseContent) {
      onToast('Section đã thay đổi. Hãy tạo lại bản xem trước AI.', 'error')
      setEditPreview(null)
      return
    }
    const narration = editPreview.selectedText
      ? editPreview.baseContent.slice(0, editPreview.start)
        + editPreview.replacement
        + editPreview.baseContent.slice(editPreview.end)
      : editPreview.replacement
    const next = sectionsRef.current.map((section) =>
      section.id === editPreview.sectionId ? { ...section, narration } : section,
    )
    const saved = await persistSections(
      next,
      'ai',
      `AI: ${editOperations.find((item) => item.value === editPreview.operation)?.label ?? 'chỉnh sửa'} — ${current.title}`,
    )
    if (saved) {
      setEditPreview(null)
      setSelection(null)
      onToast('Đã áp dụng kết quả AI và lưu phiên bản mới.', 'success')
    }
  }

  const requestDurationOptimization = async () => {
    if (!targetDuration.trim()) {
      onToast('Nhập thời lượng mục tiêu trước khi tối ưu.', 'info')
      return
    }
    if (dirtyRef.current) {
      const saved = await persistSections(
        sectionsRef.current,
        'manual',
        'Lưu trước khi đề xuất tối ưu thời lượng',
      )
      if (!saved) return
    }
    setOptimizingDuration(true)
    try {
      const result = await callBridge((api) =>
        api.optimize_production_script(project.folder),
      )
      setOptimizationPreview(result.sections)
    } catch (error) {
      onToast(errorMessage(error), 'error')
    } finally {
      setOptimizingDuration(false)
    }
  }

  const applyDurationOptimization = async () => {
    if (!optimizationPreview) return
    const saved = await persistSections(
      optimizationPreview,
      'ai',
      `AI: Tối ưu thời lượng mục tiêu ${targetDuration}`,
    )
    if (saved) {
      setOptimizationPreview(null)
      onToast('Đã áp dụng đề xuất tối ưu và lưu phiên bản AI mới.', 'success')
    }
  }

  const approveAction = async (action: 'submit' | 'approve') => {
    setBusyAction(true)
    try {
      if (dirtyRef.current) {
        const saved = await persistSections(sectionsRef.current, 'manual', 'Lưu trước khi duyệt')
        if (!saved) return
      }
      const updated = await callBridge((api) =>
        action === 'submit'
          ? api.submit_production_script_for_approval(project.folder)
          : api.approve_production_script(project.folder),
      )
      onProductionUpdated(updated)
      onToast(
        action === 'submit'
          ? 'Kịch bản đã được gửi chờ duyệt.'
          : 'Kịch bản đã được duyệt. M3 chưa được mở tự động.',
        'success',
      )
    } catch (error) {
      onToast(errorMessage(error), 'error')
    } finally {
      setBusyAction(false)
    }
  }

  const openVersion = async (versionId: string) => {
    try {
      const result = await callBridge((api) =>
        api.get_production_script_version(project.folder, versionId),
      )
      setPreviewVersion(result)
    } catch (error) {
      onToast(errorMessage(error), 'error')
    }
  }

  const compareVersions = async () => {
    if (
      !effectiveLeftVersionId
      || !effectiveRightVersionId
      || effectiveLeftVersionId === effectiveRightVersionId
    ) return
    try {
      const result = await callBridge((api) =>
        api.compare_production_script_versions(
          project.folder,
          effectiveLeftVersionId,
          effectiveRightVersionId,
        ),
      )
      setComparison(result)
    } catch (error) {
      onToast(errorMessage(error), 'error')
    }
  }

  const restoreVersion = async (versionId: string) => {
    setBusyAction(true)
    try {
      if (dirtyRef.current) {
        const saved = await persistSections(
          sectionsRef.current,
          'manual',
          'Lưu trước khi khôi phục phiên bản',
        )
        if (!saved) return
      }
      const updated = await callBridge((api) =>
        api.restore_production_script_version(project.folder, versionId),
      )
      sectionsRef.current = updated.script_sections
      setSections(updated.script_sections)
      setSelectedSectionId(updated.script_sections[0]?.id ?? '')
      setDirty(false)
      dirtyRef.current = false
      setSaveState('saved')
      setPreviewVersion(null)
      onProductionUpdated(updated)
      onToast('Đã khôi phục nội dung và lưu thành phiên bản mới.', 'success')
    } catch (error) {
      onToast(errorMessage(error), 'error')
    } finally {
      setBusyAction(false)
    }
  }

  const scriptApproved = production.m2_status === 'approved'
  const awaitingApproval = production.m2_status === 'waiting_script_approval'
  const approvalDisabled = dirty || saveState === 'saving' || busyAction || !sections.length

  return (
    <div className="space-y-5">
      <Card className="space-y-4 p-5">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <h2 className="font-semibold">Script Editor</h2>
            <p className="mt-1 max-w-3xl text-sm leading-6 text-muted-foreground">
              Kịch bản được chia thành section có thể sắp xếp và chỉnh sửa riêng.
              Thay đổi thời lượng mục tiêu chỉ cập nhật ước tính, không tự sửa nội dung.
            </p>
          </div>
          <span className="flex items-center gap-1.5 text-xs text-muted-foreground">
            {saveState === 'saving' ? 'Đang lưu…' : saveState === 'error' ? 'Lưu chưa thành công' : dirty ? 'Có thay đổi chưa lưu' : 'Đã lưu'}
          </span>
        </div>

        <div className="grid gap-3 md:grid-cols-[minmax(0,1fr)_auto] md:items-end">
          <label className="grid max-w-xs gap-1.5">
            <span className="field-label mb-0">Thời lượng mục tiêu</span>
            <Input
              value={targetDuration}
              disabled={durationSaving}
              onChange={(event) => setTargetDuration(event.target.value)}
              onBlur={() => void saveTargetDuration()}
              placeholder="Ví dụ: 8 phút"
            />
          </label>
          <div className="flex flex-wrap gap-2">
            <Button
              variant="outline"
              onClick={() => void saveNow()}
              disabled={!dirty || saveState === 'saving'}
            >
              <Save size={15} />
              Lưu thủ công
            </Button>
            <Button onClick={() => void generateScript()} disabled={generating || busyAction}>
              <Sparkles size={15} />
              {generating ? 'Đang tạo…' : sections.length ? 'Tạo lại bằng AI' : 'Tạo kịch bản bằng AI'}
            </Button>
            <Button
              variant="outline"
              onClick={() => void requestDurationOptimization()}
              disabled={!sections.length || optimizingDuration || !targetDuration.trim()}
            >
              <Clock3 size={15} />
              {optimizingDuration ? 'Đang đề xuất…' : 'Đề xuất tối ưu thời lượng'}
            </Button>
          </div>
        </div>

        <div className="grid gap-3 sm:grid-cols-3">
          <Metric label="Tổng số từ" value={totals.words.toLocaleString()} />
          <Metric label="Thời lượng ước tính" value={formatDuration(totals.seconds)} />
          <Metric
            label="So với mục tiêu"
            value={totals.recommendation}
            detail="Ước tính; không phải thời lượng audio thực tế."
          />
        </div>

        {production.selected_concept && (
          <div className="rounded-md border border-border bg-muted/40 p-3 text-sm">
            <p className="text-xs font-medium text-muted-foreground">Concept đang phát triển</p>
            <p className="mt-1 font-medium">{production.selected_concept.title}</p>
          </div>
        )}
      </Card>

      {optimizationPreview && (
        <Card className="space-y-4 border-primary/40 bg-primary/5 p-4 sm:p-5">
          <div className="flex flex-wrap items-start justify-between gap-2">
            <div>
              <h3 className="font-semibold">Xem trước tối ưu thời lượng</h3>
              <p className="mt-1 text-sm text-muted-foreground">
                So sánh toàn bộ kịch bản với mục tiêu {targetDuration}. Chưa có thay đổi nào được áp dụng.
              </p>
            </div>
            <Button variant="ghost" size="icon" aria-label="Hủy đề xuất" onClick={() => setOptimizationPreview(null)}>
              <X size={15} />
            </Button>
          </div>
          <div className="max-h-[32rem] space-y-3 overflow-auto">
            {optimizationPreview.map((proposed) => {
              const original = sections.find((section) => section.id === proposed.id)
              return (
                <div key={proposed.id} className="grid gap-3 border-t border-border pt-3 md:grid-cols-2">
                  <div>
                    <p className="text-xs font-semibold text-muted-foreground">{original?.title ?? proposed.title} · Hiện tại</p>
                    <p className="mt-1 whitespace-pre-wrap text-sm leading-6">{original?.narration ?? ''}</p>
                  </div>
                  <div>
                    <p className="text-xs font-semibold text-primary">{proposed.title} · Đề xuất AI</p>
                    <p className="mt-1 whitespace-pre-wrap text-sm leading-6">{proposed.narration}</p>
                  </div>
                </div>
              )
            })}
          </div>
          <div className="flex justify-end gap-2 border-t border-border pt-3">
            <Button variant="outline" onClick={() => setOptimizationPreview(null)}>Không áp dụng</Button>
            <Button onClick={() => void applyDurationOptimization()} disabled={saveState === 'saving'}>
              <Check size={15} />
              Áp dụng toàn bộ đề xuất
            </Button>
          </div>
        </Card>
      )}

      <div className="grid gap-4 xl:grid-cols-[minmax(220px,0.7fr)_minmax(0,2fr)]">
        <Card className="h-fit space-y-3 p-4">
          <div className="flex items-center justify-between gap-2">
            <div>
              <h3 className="text-sm font-semibold">Sections</h3>
              <p className="text-xs text-muted-foreground">{sections.length} mục theo thứ tự</p>
            </div>
            <Button variant="outline" size="icon" aria-label="Thêm section" onClick={addSection}>
              <Plus size={16} />
            </Button>
          </div>
          <div className="space-y-2">
            {sections.map((section, index) => (
              <button
                key={section.id}
                type="button"
                onClick={() => {
                  setSelectedSectionId(section.id)
                  setEditPreview(null)
                  setSelection(null)
                }}
                className={`w-full rounded-md border p-3 text-left transition-colors ${
                  section.id === selectedSectionId
                    ? 'border-primary bg-primary/10'
                    : 'border-border bg-background hover:bg-accent'
                }`}
              >
                <span className="flex items-center justify-between gap-2">
                  <span className="min-w-0 truncate text-sm font-medium">
                    {index + 1}. {section.title || 'Chưa đặt tiêu đề'}
                  </span>
                  <span className="shrink-0 text-[11px] text-muted-foreground">
                    {wordCount(section.narration)} từ
                  </span>
                </span>
              </button>
            ))}
            {!sections.length && (
              <p className="rounded-md border border-dashed border-border p-3 text-xs text-muted-foreground">
                Chưa có section. Tạo kịch bản hoặc thêm section mới.
              </p>
            )}
          </div>
        </Card>

        <Card className="space-y-4 p-4 sm:p-5">
          {selectedSection ? (
            <>
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div className="grid min-w-0 flex-1 gap-2 sm:grid-cols-2">
                  <label className="grid gap-1">
                    <span className="field-label mb-0">Tiêu đề section</span>
                    <Input
                      value={selectedSection.title}
                      onChange={(event) => updateSection(selectedSection.id, { title: event.target.value })}
                    />
                  </label>
                  <label className="grid gap-1">
                    <span className="field-label mb-0">Loại section</span>
                    <select
                      className="h-10 rounded-md border border-input bg-background px-3 text-sm"
                      value={selectedSection.kind}
                      onChange={(event) => updateSection(selectedSection.id, { kind: event.target.value })}
                    >
                      {[
                        ['hook', 'Hook / Opening'],
                        ['introduction', 'Introduction'],
                        ['main_content', 'Main Content'],
                        ['supporting', 'Supporting Section'],
                        ['climax', 'Climax / Key Point'],
                        ['conclusion', 'Conclusion'],
                        ['cta', 'CTA'],
                      ].map(([value, label]) => <option key={value} value={value}>{label}</option>)}
                    </select>
                  </label>
                </div>
                <div className="flex shrink-0 gap-1">
                  <Button
                    variant="ghost"
                    size="icon"
                    aria-label="Di chuyển section lên"
                    disabled={selectedSection.order === 0}
                    onClick={() => moveSection(selectedSection.id, -1)}
                  >
                    <ArrowUp size={15} />
                  </Button>
                  <Button
                    variant="ghost"
                    size="icon"
                    aria-label="Di chuyển section xuống"
                    disabled={selectedSection.order >= sections.length - 1}
                    onClick={() => moveSection(selectedSection.id, 1)}
                  >
                    <ArrowDown size={15} />
                  </Button>
                  <Button
                    variant="ghost"
                    size="icon"
                    aria-label="Xóa section"
                    onClick={() => removeSection(selectedSection.id)}
                  >
                    <Trash2 size={15} />
                  </Button>
                </div>
              </div>

              <div className="grid gap-3 sm:grid-cols-2">
                <label className="grid gap-1">
                  <span className="field-label mb-0">Mục tiêu nội dung</span>
                  <Textarea
                    className="min-h-20"
                    value={selectedSection.objective}
                    onChange={(event) => updateSection(selectedSection.id, { objective: event.target.value })}
                  />
                </label>
                <label className="grid gap-1">
                  <span className="field-label mb-0">Ghi chú nội dung</span>
                  <Textarea
                    className="min-h-20"
                    value={selectedSection.content_notes}
                    onChange={(event) => updateSection(selectedSection.id, { content_notes: event.target.value })}
                  />
                </label>
              </div>

              <label className="grid gap-1.5">
                <span className="field-label mb-0">Lời dẫn / nội dung section</span>
                <Textarea
                  className="min-h-72 leading-7"
                  value={selectedSection.narration}
                  disabled={editPreview?.sectionId === selectedSection.id}
                  onChange={(event) => updateSection(selectedSection.id, { narration: event.target.value })}
                  onSelect={captureSelection}
                  onMouseUp={captureSelection}
                  onKeyUp={captureSelection}
                />
              </label>
              <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-muted-foreground">
                <span>{wordCount(selectedSection.narration)} từ</span>
                <span>
                  Ước tính đọc: {formatDuration(estimateSeconds(
                    selectedSection.narration,
                    production.inputs.language,
                    production.inputs.storytelling_style,
                  ))}
                </span>
              </div>

              <section className="space-y-3 border-t border-border pt-4">
                <div>
                  <h3 className="text-sm font-semibold">AI Editing</h3>
                  <p className="mt-1 text-xs leading-5 text-muted-foreground">
                    Nếu chọn một đoạn trong lời dẫn, AI chỉ thay đoạn đó. Nếu không chọn,
                    AI chỉ trả lời cho section hiện tại; các section khác được gửi làm ngữ cảnh.
                  </p>
                </div>
                <div className="grid gap-2 sm:grid-cols-[minmax(0,1fr)_minmax(0,2fr)_auto]">
                  <select
                    className="h-10 rounded-md border border-input bg-background px-3 text-sm"
                    value={operation}
                    onChange={(event) => setOperation(event.target.value as ProductionScriptEditOperation)}
                  >
                    {editOperations.map((item) => <option key={item.value} value={item.value}>{item.label}</option>)}
                  </select>
                  <Input
                    value={customInstruction}
                    onChange={(event) => setCustomInstruction(event.target.value)}
                    placeholder="Yêu cầu bổ sung (không bắt buộc)"
                  />
                  <Button onClick={() => void requestAiEdit()} disabled={editingWithAi}>
                    <Sparkles size={15} />
                    {editingWithAi ? 'Đang xử lý…' : 'Tạo bản xem trước'}
                  </Button>
                </div>
              </section>

              {editPreview && (
                <Card className="space-y-3 border-primary/40 bg-primary/5 p-4">
                  <div className="flex items-center justify-between gap-2">
                    <h4 className="text-sm font-semibold">Xem trước kết quả AI</h4>
                    <Button variant="ghost" size="icon" aria-label="Đóng xem trước" onClick={() => setEditPreview(null)}>
                      <X size={15} />
                    </Button>
                  </div>
                  {editPreview.selectedText && (
                    <div className="rounded-md border border-border bg-background p-3 text-sm">
                      <p className="mb-1 text-xs font-medium text-muted-foreground">Đoạn được chọn</p>
                      <p className="whitespace-pre-wrap">{editPreview.selectedText}</p>
                    </div>
                  )}
                  <label className="grid gap-1">
                    <span className="field-label mb-0">Nội dung đề xuất (có thể chỉnh sửa trước khi áp dụng)</span>
                    <Textarea
                      className="min-h-40"
                      value={editPreview.replacement}
                      onChange={(event) => setEditPreview({ ...editPreview, replacement: event.target.value })}
                    />
                  </label>
                  <div className="flex justify-end gap-2">
                    <Button variant="outline" onClick={() => setEditPreview(null)}>Hủy</Button>
                    <Button onClick={() => void applyAiEdit()} disabled={saveState === 'saving'}>
                      <Check size={15} />
                      Áp dụng và lưu phiên bản
                    </Button>
                  </div>
                </Card>
              )}
            </>
          ) : (
            <div className="grid min-h-64 place-items-center text-center text-sm text-muted-foreground">
              Tạo kịch bản hoặc thêm một section để bắt đầu chỉnh sửa.
            </div>
          )}
        </Card>
      </div>

      <Card className="space-y-4 p-4 sm:p-5">
        <div className="flex items-center gap-2">
          <History size={17} className="text-primary" />
          <h3 className="font-semibold">Version History</h3>
          <Badge>{versions.length} phiên bản</Badge>
        </div>
        <div className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]">
          <div className="space-y-2">
            <label className="grid max-w-xs gap-1">
              <span className="field-label mb-0">Lịch sử của section</span>
              <select
                className="h-10 rounded-md border border-input bg-background px-3 text-sm"
                value={selectedSectionId}
                onChange={(event) => setSelectedSectionId(event.target.value)}
              >
                <option value="">Toàn bộ kịch bản</option>
                {sections.map((section) => <option key={section.id} value={section.id}>{section.title}</option>)}
              </select>
            </label>
            <div className="max-h-72 space-y-2 overflow-auto">
              {sectionVersions.map((version) => (
                <div key={version.id} className="flex flex-wrap items-center gap-2 rounded-md border border-border p-2.5">
                  <div className="min-w-0 flex-1">
                    <p className="text-sm font-medium">
                      v{version.number} · {version.source === 'ai' ? 'AI' : 'Manual'}
                    </p>
                    <p className="truncate text-xs text-muted-foreground">
                      {version.note} · {new Date(version.created_at).toLocaleString()}
                    </p>
                  </div>
                  <Button variant="ghost" size="sm" onClick={() => void openVersion(version.id)}>
                    <Eye size={14} /> Xem
                  </Button>
                  <Button
                    variant="outline"
                    size="sm"
                    disabled={busyAction || version.id === production.script.current_version_id}
                    onClick={() => void restoreVersion(version.id)}
                  >
                    <RotateCcw size={14} /> Khôi phục
                  </Button>
                </div>
              ))}
              {!sectionVersions.length && (
                <p className="text-xs text-muted-foreground">Chưa có phiên bản cho lựa chọn này.</p>
              )}
            </div>
          </div>
          <div className="space-y-2">
            <p className="field-label mb-0">So sánh hai phiên bản</p>
            <div className="grid gap-2 sm:grid-cols-[1fr_1fr_auto]">
              <VersionSelect versions={versions}               value={effectiveLeftVersionId} onChange={setLeftVersionId} />
              <VersionSelect versions={versions}               value={effectiveRightVersionId} onChange={setRightVersionId} />
              <Button
                variant="outline"
                onClick={() => void compareVersions()}
                disabled={!effectiveLeftVersionId
                  || !effectiveRightVersionId
                  || effectiveLeftVersionId === effectiveRightVersionId}
              >
                So sánh
              </Button>
            </div>
            {comparison && <VersionComparison comparison={comparison} />}
          </div>
        </div>
        {previewVersion && (
          <Card className="space-y-3 bg-muted/30 p-4">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div>
                <h4 className="text-sm font-semibold">
                  Xem v{previewVersion.version.number} · {previewVersion.version.source === 'ai' ? 'AI' : 'Manual'}
                </h4>
                <p className="text-xs text-muted-foreground">{previewVersion.version.note}</p>
              </div>
              <Button variant="ghost" size="icon" aria-label="Đóng phiên bản" onClick={() => setPreviewVersion(null)}>
                <X size={15} />
              </Button>
            </div>
            <div className="max-h-72 space-y-3 overflow-auto">
              {previewVersion.sections.map((section) => (
                <div key={section.id} className="border-t border-border pt-2">
                  <p className="text-sm font-medium">{section.title}</p>
                  <p className="mt-1 whitespace-pre-wrap text-sm leading-6 text-muted-foreground">{section.narration}</p>
                </div>
              ))}
            </div>
          </Card>
        )}
      </Card>

      <Card className="flex flex-wrap items-center justify-between gap-3 p-4">
        <div className="flex items-center gap-2">
          <Clock3 size={16} className="text-muted-foreground" />
          {scriptApproved ? (
            <Badge className="border-emerald-500/30 bg-emerald-500/10 text-emerald-300">
              <Check size={13} /> Kịch bản đã duyệt
            </Badge>
          ) : awaitingApproval ? (
            <Badge className="border-amber-500/30 bg-amber-500/10 text-amber-300">Chờ duyệt kịch bản</Badge>
          ) : (
            <span className="text-sm text-muted-foreground">Chỉnh sửa · chưa duyệt</span>
          )}
        </div>
        <div className="flex flex-wrap justify-end gap-2">
          {awaitingApproval ? (
            <Button onClick={() => void approveAction('approve')} disabled={approvalDisabled}>
              <Check size={15} /> Duyệt kịch bản
            </Button>
          ) : (
            <Button
              variant="outline"
              onClick={() => void approveAction('submit')}
              disabled={approvalDisabled || scriptApproved}
            >
              <Send size={15} /> Gửi duyệt kịch bản
            </Button>
          )}
        </div>
      </Card>
    </div>
  )
}

function VersionSelect({
  versions,
  value,
  onChange,
}: {
  versions: ProductionScriptVersion[]
  value: string
  onChange: (value: string) => void
}) {
  return (
    <select
      className="h-10 min-w-0 rounded-md border border-input bg-background px-3 text-sm"
      value={value}
      onChange={(event) => onChange(event.target.value)}
    >
      <option value="">Chọn phiên bản</option>
      {versions.map((version) => (
        <option key={version.id} value={version.id}>
          v{version.number} · {version.source === 'ai' ? 'AI' : 'Manual'}
        </option>
      ))}
    </select>
  )
}

function VersionComparison({
  comparison,
}: {
  comparison: { left: VersionView; right: VersionView }
}) {
  return (
    <div className="grid gap-2 sm:grid-cols-2">
      {[comparison.left, comparison.right].map((item) => (
        <div key={item.version.id} className="max-h-80 space-y-3 overflow-auto rounded-md border border-border p-3">
          <p className="sticky top-0 bg-background py-1 text-xs font-semibold">
            v{item.version.number} · {item.version.note}
          </p>
          {item.sections.map((section) => (
            <div key={section.id} className="border-t border-border pt-2">
              <p className="text-xs font-medium">{section.title}</p>
              <p className="mt-1 whitespace-pre-wrap text-xs leading-5 text-muted-foreground">{section.narration}</p>
            </div>
          ))}
        </div>
      ))}
    </div>
  )
}

function Metric({ label, value, detail }: { label: string; value: string; detail?: string }) {
  return (
    <div className="rounded-md border border-border bg-background p-3">
      <p className="text-xs text-muted-foreground">{label}</p>
      <p className="mt-1 flex items-center gap-1.5 text-sm font-semibold">{value}</p>
      {detail && <p className="mt-1 text-[11px] leading-4 text-muted-foreground">{detail}</p>}
    </div>
  )
}

function estimateLocally(
  sections: ProductionScriptSection[],
  language: string,
  storytellingStyle: string,
  targetDuration: string,
) {
  const words = sections.reduce((total, section) => total + wordCount(section.narration), 0)
  const seconds = sections.reduce(
    (total, section) => total + estimateSeconds(section.narration, language, storytellingStyle),
    0,
  )
  const target = parseTargetSeconds(targetDuration)
  const ratio = target ? seconds / target : null
  return {
    words,
    seconds,
    recommendation: ratio === null
      ? 'Chưa xác định'
      : ratio > 1.15
        ? 'Dài hơn mục tiêu'
        : ratio < 0.85
          ? 'Ngắn hơn mục tiêu'
          : 'Gần mục tiêu',
  }
}

function wordCount(value: string) {
  return value.trim() ? value.trim().split(/\s+/).length : 0
}

function estimateSeconds(value: string, language: string, storytellingStyle = '') {
  const count = wordCount(value)
  if (!count) return 0
  if (/chinese|中文|japanese|日本|korean|한국/i.test(language)) {
    const characters = value.replace(/\s/g, '').length
    return Math.ceil(characters / 300 * 60 + 1.5)
  }
  let wordsPerMinute = /vi|vietnamese|tiếng việt/i.test(language) ? 130 : 145
  if (/slow|dramatic|chậm|suy ngẫm/i.test(storytellingStyle)) wordsPerMinute *= 0.85
  else if (/fast|quick|nhanh/i.test(storytellingStyle)) wordsPerMinute *= 1.12
  return Math.ceil(count / wordsPerMinute * 60 + 1.5)
}

function parseTargetSeconds(value: string) {
  const match = value.match(/(\d+(?:[.,]\d+)?)/)
  if (!match) return null
  const amount = Number(match[1].replace(',', '.'))
  if (/second|sec|giây|\d\s*s$/i.test(value)) return Math.round(amount)
  if (/hour|giờ|\d\s*h$/i.test(value)) return Math.round(amount * 3600)
  return Math.round(amount * 60)
}

function formatDuration(seconds: number) {
  if (!seconds) return '0 giây'
  const minutes = Math.floor(seconds / 60)
  const remainingSeconds = seconds % 60
  return minutes ? `${minutes} phút ${remainingSeconds} giây` : `${remainingSeconds} giây`
}

function newId() {
  return globalThis.crypto?.randomUUID?.()
    ?? `section-${Date.now()}-${Math.random().toString(16).slice(2)}`
}
