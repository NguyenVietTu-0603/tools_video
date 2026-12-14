import { FolderOpen, Trash2 } from 'lucide-react'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import type { Project } from '@/lib/types'
import { formatDate, statusLabels, workflowLabels } from '@/lib/utils'

const workflowClass: Record<string, string> = {
  transition_video: 'border-blue-500/30 bg-blue-500/10 text-blue-300',
  single_video: 'border-emerald-500/30 bg-emerald-500/10 text-emerald-300',
  batch_video: 'border-violet-500/30 bg-violet-500/10 text-violet-300',
  ai_video: 'border-orange-500/30 bg-orange-500/10 text-orange-300',
  youtube_production: 'border-pink-500/30 bg-pink-500/10 text-pink-300',
  image: 'border-border bg-muted text-muted-foreground',
}

const statusClass: Record<string, string> = {
  running: 'bg-blue-400',
  queued: 'bg-blue-400',
  success: 'bg-emerald-400',
  needs_edit: 'bg-amber-400',
  failed: 'bg-red-400',
  idle: 'bg-muted-foreground',
}

type Props = {
  project: Project
  onOpen: (project: Project) => void
  onDelete: (project: Project) => void
}

export function ProjectCard({ project, onOpen, onDelete }: Props) {
  return (
    <Card className="group overflow-hidden transition-colors hover:border-primary/50">
      <button
        type="button"
        className="block w-full text-left"
        onClick={() => onOpen(project)}
      >
        <div className="relative flex aspect-[16/7] items-center justify-center overflow-hidden bg-background">
          {project.previewUrl && project.previewKind === 'image' ? (
            <img
              src={project.previewUrl}
              alt={`Ảnh xem trước ${project.name}`}
              className="h-full w-full object-cover transition-transform duration-300 group-hover:scale-[1.03]"
              loading="lazy"
            />
          ) : project.previewUrl && project.previewKind === 'video' ? (
            <video
              src={project.previewUrl}
              className="h-full w-full object-cover"
              controls
              muted
              preload="metadata"
              aria-label={`Xem trước video ${project.name}`}
            />
          ) : (
            <div className="flex flex-col items-center gap-2 text-muted-foreground">
              <FolderOpen size={24} />
              <span className="text-xs">Chưa có nội dung xem trước</span>
            </div>
          )}
        </div>
        <div className="space-y-3 p-4">
          <div className="flex items-start justify-between gap-3">
            <div className="min-w-0">
              <h3 className="truncate text-sm font-semibold text-foreground">
                {project.name || 'Dự án'}
              </h3>
              <p className="mt-1 text-xs text-muted-foreground">
                Tạo ngày {formatDate(project.created)}
              </p>
            </div>
            <span className="flex shrink-0 items-center gap-2 text-xs text-muted-foreground">
              <span className={`size-2 rounded-full ${statusClass[project.status] ?? statusClass.idle}`} />
              {statusLabels[project.status] ?? project.status}
            </span>
          </div>
          <div className="flex items-center justify-between gap-2">
            <Badge className={workflowClass[project.workflow] ?? workflowClass.image}>
              {workflowLabels[project.workflow] ?? project.workflow}
            </Badge>
            <span className="text-xs text-muted-foreground">
              {project.workflow === 'youtube_production'
                ? 'Production'
                : `${project.shot_count} ${project.workflow === 'batch_video' ? 'video' : 'shot'}`}
            </span>
          </div>
        </div>
      </button>
      <div className="flex items-center justify-end gap-1 border-t border-border px-3 py-2">
        <Button
          variant="ghost"
          size="sm"
          onClick={() => onOpen(project)}
          aria-label={`Mở ${project.name}`}
        >
          <FolderOpen size={15} />
          Mở workspace
        </Button>
        <Button
          variant="ghost"
          size="icon"
          className="text-muted-foreground hover:text-red-300"
          onClick={() => onDelete(project)}
          aria-label={`Xóa ${project.name}`}
        >
          <Trash2 size={15} />
        </Button>
      </div>
    </Card>
  )
}
