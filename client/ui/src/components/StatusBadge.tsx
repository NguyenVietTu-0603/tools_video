import { Badge } from '@/components/ui/badge'
import { statusLabels, workflowLabels } from '@/lib/utils'

const statusStyles: Record<string, string> = {
  running: 'border-blue-500/30 bg-blue-500/10 text-blue-300',
  queued: 'border-blue-500/30 bg-blue-500/10 text-blue-300',
  success: 'border-emerald-500/30 bg-emerald-500/10 text-emerald-300',
  needs_edit: 'border-amber-500/30 bg-amber-500/10 text-amber-300',
  failed: 'border-red-500/30 bg-red-500/10 text-red-300',
  idle: 'border-border bg-muted text-muted-foreground',
}

const workflowStyles: Record<string, string> = {
  transition_video: 'border-blue-500/30 bg-blue-500/10 text-blue-300',
  single_video: 'border-emerald-500/30 bg-emerald-500/10 text-emerald-300',
  batch_video: 'border-violet-500/30 bg-violet-500/10 text-violet-300',
  ai_video: 'border-orange-500/30 bg-orange-500/10 text-orange-300',
  youtube_production: 'border-pink-500/30 bg-pink-500/10 text-pink-300',
  image: 'border-border bg-muted text-muted-foreground',
}

export function StatusBadge({ status }: { status: string }) {
  return (
    <Badge className={statusStyles[status] ?? statusStyles.idle}>
      <span className="size-1.5 rounded-full bg-current" />
      {statusLabels[status] ?? status}
    </Badge>
  )
}

export function WorkflowBadge({ workflow }: { workflow: string }) {
  return (
    <Badge className={workflowStyles[workflow] ?? workflowStyles.image}>
      {workflowLabels[workflow] ?? workflow}
    </Badge>
  )
}
