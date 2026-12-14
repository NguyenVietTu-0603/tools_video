import { useState } from 'react'
import { Check, ChevronDown, ChevronUp, Sparkles } from 'lucide-react'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { callBridge, errorMessage } from '@/lib/bridge'
import type { ProductionConcept, ProductionProjectState, Project } from '@/lib/types'

type Props = {
  project: Project
  production: ProductionProjectState
  onProductionUpdated: (production: ProductionProjectState) => void
  onStageChange: (stage: 'script') => void
  onToast: (message: string, type?: 'success' | 'error' | 'info') => void
}

export function ProductionConceptStage({
  project,
  production,
  onProductionUpdated,
  onStageChange,
  onToast,
}: Props) {
  const [conceptCount, setConceptCount] = useState(3)
  const [busy, setBusy] = useState(false)
  const [expandedConcept, setExpandedConcept] = useState<string | null>(null)

  const generate = async () => {
    setBusy(true)
    try {
      const updated = await callBridge((api) =>
        api.generate_production_concepts(project.folder, conceptCount),
      )
      onProductionUpdated(updated)
      onToast('Đã lưu lượt tạo concept mới.', 'success')
    } catch (error) {
      onToast(errorMessage(error), 'error')
    } finally {
      setBusy(false)
    }
  }

  const selectConcept = async (concept: ProductionConcept) => {
    setBusy(true)
    try {
      const updated = await callBridge((api) =>
        api.select_production_concept(project.folder, concept.id),
      )
      onProductionUpdated(updated)
      onStageChange('script')
      onToast(`Đã chọn concept “${concept.title}”.`, 'success')
    } catch (error) {
      onToast(errorMessage(error), 'error')
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="space-y-5">
      <Card className="space-y-4 p-5">
        <div>
          <h2 className="font-semibold">Phát triển concept</h2>
          <p className="mt-1 text-sm leading-6 text-muted-foreground">
            Gemini dựa trên Project Setup đã duyệt để đề xuất hướng nội dung.
            Mỗi lần tạo được lưu thành một lượt riêng, không ghi đè concept cũ.
          </p>
        </div>
        <div className="grid gap-4 sm:grid-cols-[minmax(0,1fr)_auto] sm:items-end">
          <label className="grid max-w-xs gap-1.5">
            <span className="field-label mb-0">Số concept mỗi lượt (2–6)</span>
            <Input
              type="number"
              min={2}
              max={6}
              value={conceptCount}
              onChange={(event) => {
                const value = Number(event.target.value)
                setConceptCount(Number.isFinite(value) ? Math.min(6, Math.max(2, value)) : 3)
              }}
            />
          </label>
          <Button onClick={() => void generate()} disabled={busy}>
            <Sparkles size={15} />
            {busy ? 'Đang xử lý…' : production.concept_runs.length ? 'Tạo thêm concept' : 'Tạo concept'}
          </Button>
        </div>
        {!production.concept_runs.length && (
          <p className="rounded-md border border-dashed border-border p-4 text-sm text-muted-foreground">
            Chưa có concept. Tạo concept để bắt đầu và chọn một hướng trước khi viết kịch bản.
          </p>
        )}
      </Card>

      {production.concept_runs.map((run) => (
        <section key={run.id} className="space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h3 className="text-sm font-semibold">Lượt tạo concept</h3>
              <p className="text-xs text-muted-foreground">
                {new Date(run.created_at).toLocaleString()}
              </p>
            </div>
            {run.source_inputs_hash !== production.current_inputs_hash && (
              <Badge className="border-amber-500/30 bg-amber-500/10 text-amber-300">
                Project Setup đã thay đổi
              </Badge>
            )}
          </div>
          <div className="grid gap-3 lg:grid-cols-2">
            {run.concepts.map((concept) => {
              const isSelected = production.selected_concept_id === concept.id
              const isExpanded = expandedConcept === concept.id
              const isCurrentRun = run.source_inputs_hash === production.current_inputs_hash
              return (
                <Card key={concept.id} className="space-y-3 p-4">
                  <div className="flex items-start justify-between gap-3">
                    <div className="min-w-0">
                      <h4 className="font-semibold">{concept.title}</h4>
                      <p className="mt-1 text-sm leading-6 text-muted-foreground">
                        {concept.core_idea}
                      </p>
                    </div>
                    {isSelected && <Badge className="shrink-0">Đã chọn</Badge>}
                  </div>
                  <div className="grid gap-2 text-sm sm:grid-cols-2">
                    <ConceptFact label="Góc tiếp cận" value={concept.angle} />
                    <ConceptFact label="Thông điệp" value={concept.key_message} />
                    <ConceptFact label="Sức hấp dẫn" value={concept.viewer_appeal} />
                    <ConceptFact label="Thời lượng" value={concept.estimated_duration} />
                  </div>
                  {isExpanded && (
                    <div className="space-y-2 border-t border-border pt-3 text-sm">
                      <ConceptFact label="Phong cách kể chuyện" value={concept.storytelling_style} />
                      <ConceptFact label="Cấu trúc dự kiến" value={concept.content_structure} />
                      <ConceptFact label="Lý do đề xuất" value={concept.reason} />
                    </div>
                  )}
                  <div className="flex flex-wrap justify-between gap-2 border-t border-border pt-3">
                    <Button
                      variant="ghost"
                      size="sm"
                      onClick={() => setExpandedConcept(isExpanded ? null : concept.id)}
                    >
                      {isExpanded ? <ChevronUp size={15} /> : <ChevronDown size={15} />}
                      {isExpanded ? 'Thu gọn' : 'Xem chi tiết'}
                    </Button>
                    <Button
                      size="sm"
                      variant={isSelected ? 'secondary' : 'default'}
                      disabled={busy || isSelected || !isCurrentRun}
                      onClick={() => void selectConcept(concept)}
                    >
                      {isSelected ? <Check size={15} /> : <Sparkles size={15} />}
                      {isSelected ? 'Đang phát triển' : isCurrentRun ? 'Chọn concept' : 'Cần tạo lại'}
                    </Button>
                  </div>
                </Card>
              )
            })}
          </div>
        </section>
      ))}
    </div>
  )
}

function ConceptFact({ label, value }: { label: string; value: string }) {
  return (
    <div>
      <p className="text-xs font-medium text-muted-foreground">{label}</p>
      <p className="mt-1 whitespace-pre-wrap leading-5">{value}</p>
    </div>
  )
}
