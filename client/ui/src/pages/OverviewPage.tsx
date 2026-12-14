import { Activity, ArrowRight, Clock3, FolderPlus, Sparkles, Video } from 'lucide-react'
import { motion } from 'motion/react'
import { ProjectCard } from '@/components/ProjectCard'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import type { ReactNode } from 'react'
import type { Project } from '@/lib/types'
import { workflowLabels } from '@/lib/utils'

type Props = {
  projects: Project[]
  onCreate: () => void
  onOpenProject: (project: Project) => void
  onDeleteProject: (project: Project) => void
  onOpenAssistant: () => void
  onOpenProjects: () => void
}

export function OverviewPage({
  projects,
  onCreate,
  onOpenProject,
  onDeleteProject,
  onOpenAssistant,
  onOpenProjects,
}: Props) {
  const active = projects.filter((project) =>
    ['running', 'queued'].includes(project.status),
  )
  const complete = projects.filter((project) => project.status === 'success')
  const workflowCounts = projects.reduce<Record<string, number>>((counts, project) => {
    counts[project.workflow] = (counts[project.workflow] ?? 0) + 1
    return counts
  }, {})

  return (
    <motion.div
      className="space-y-6"
      initial={{ opacity: 0, y: 8 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ duration: 0.18 }}
    >
      {active.length > 0 ? (
        <Card className="flex flex-col gap-5 border-primary/30 bg-primary/[0.07] p-5 md:flex-row md:items-center md:justify-between">
          <div className="flex items-start gap-4">
            <div className="rounded-lg bg-primary/15 p-3 text-primary">
              <Activity size={21} />
            </div>
            <div>
              <div className="flex flex-wrap items-center gap-2">
                <h2 className="font-semibold">
                  {active.length} dự án đang xử lý
                </h2>
                <Badge className="border-blue-500/30 bg-blue-500/10 text-blue-300">
                  Trạng thái trực tiếp
                </Badge>
              </div>
              <p className="mt-1 text-sm text-muted-foreground">
                {active.slice(0, 3).map((project) => project.name).join(' · ')}
              </p>
            </div>
          </div>
          <Button variant="secondary" onClick={() => onOpenProject(active[0])}>
            Mở workspace
            <ArrowRight size={16} />
          </Button>
        </Card>
      ) : (
        <Card className="flex flex-col gap-5 p-5 md:flex-row md:items-center md:justify-between">
          <div className="flex items-start gap-4">
            <div className="rounded-lg bg-primary/15 p-3 text-primary">
              <Video size={21} />
            </div>
            <div>
              <h2 className="font-semibold">Sẵn sàng cho dự án tiếp theo</h2>
              <p className="mt-1 text-sm text-muted-foreground">
                Tạo project, chuẩn bị shot và gửi tác vụ tới server của bạn.
              </p>
            </div>
          </div>
          <Button onClick={onCreate}>
            <FolderPlus size={16} />
            Tạo dự án
          </Button>
        </Card>
      )}

      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <StatCard
          label="Tổng dự án"
          value={projects.length}
          detail="Được lưu trên thiết bị"
          icon={<Video size={17} />}
        />
        <StatCard
          label="Đang xử lý"
          value={active.length}
          detail="Theo trạng thái server"
          icon={<Activity size={17} />}
        />
        <StatCard
          label="Đã hoàn thành"
          value={complete.length}
          detail="Dự án có trạng thái hoàn tất"
          icon={<Clock3 size={17} />}
        />
        <Card className="flex items-center justify-between p-4 opacity-80">
          <div>
            <p className="text-xs font-medium text-muted-foreground">Thời lượng render</p>
            <p className="mt-2 text-sm font-medium">Sắp ra mắt</p>
            <p className="mt-1 text-xs text-muted-foreground">Chưa có dữ liệu thời gian tổng hợp.</p>
          </div>
          <Clock3 size={17} className="text-muted-foreground" />
        </Card>
      </div>

      <div className="grid gap-5 xl:grid-cols-[minmax(0,1.7fr)_minmax(280px,0.8fr)]">
        <Card className="min-w-0">
          <div className="flex items-center justify-between border-b border-border p-5">
            <div>
              <h2 className="font-semibold">Dự án gần đây</h2>
              <p className="mt-1 text-xs text-muted-foreground">
                Trạng thái và workflow lấy từ project trên máy.
              </p>
            </div>
            <Button variant="ghost" size="sm" onClick={onOpenProjects}>
              Tất cả dự án
              <ArrowRight size={15} />
            </Button>
          </div>
          {projects.length === 0 ? (
            <div className="flex min-h-64 flex-col items-center justify-center px-6 text-center">
              <div className="mb-4 rounded-full bg-muted p-4 text-muted-foreground">
                <Video size={24} />
              </div>
              <h3 className="font-medium">Chưa có dự án</h3>
              <p className="mt-1 max-w-sm text-sm text-muted-foreground">
                Tạo dự án đầu tiên để bắt đầu chuẩn bị prompt và tạo video.
              </p>
              <Button className="mt-5" onClick={onCreate}>
                <FolderPlus size={16} />
                Tạo dự án đầu tiên
              </Button>
            </div>
          ) : (
            <div className="grid gap-4 p-5 md:grid-cols-2">
              {projects.slice(0, 4).map((project) => (
                <ProjectCard
                  key={project.id || project.folder}
                  project={project}
                  onOpen={onOpenProject}
                  onDelete={onDeleteProject}
                />
              ))}
            </div>
          )}
        </Card>

        <div className="space-y-5">
          <Card className="p-5">
            <div className="flex items-start justify-between">
              <div>
                <h2 className="font-semibold">Workflow</h2>
                <p className="mt-1 text-xs text-muted-foreground">
                  Phân bố theo dự án hiện có.
                </p>
              </div>
              <Activity size={17} className="text-muted-foreground" />
            </div>
            {projects.length === 0 ? (
              <p className="mt-6 text-sm text-muted-foreground">Chưa có dữ liệu để tổng hợp.</p>
            ) : (
              <div className="mt-5 space-y-4">
                {Object.entries(workflowCounts).map(([workflow, count]) => (
                  <div key={workflow}>
                    <div className="mb-1.5 flex justify-between text-xs">
                      <span>{workflowLabels[workflow] ?? workflow}</span>
                      <span className="text-muted-foreground">{count}</span>
                    </div>
                    <div className="h-1.5 overflow-hidden rounded-full bg-muted">
                      <div
                        className="h-full rounded-full bg-primary"
                        style={{ width: `${(count / projects.length) * 100}%` }}
                      />
                    </div>
                  </div>
                ))}
              </div>
            )}
          </Card>

          <Card className="p-5">
            <div className="flex items-start gap-3">
              <div className="rounded-md bg-primary/15 p-2 text-primary">
                <Sparkles size={17} />
              </div>
              <div className="min-w-0">
                <h2 className="font-semibold">Trợ lý AI</h2>
                <p className="mt-1 text-sm leading-5 text-muted-foreground">
                  Tạo ý tưởng, chỉnh kịch bản và duyệt storyboard trước khi sản xuất.
                </p>
                <Button className="mt-4" variant="secondary" onClick={onOpenAssistant}>
                  Mở trợ lý AI
                  <ArrowRight size={15} />
                </Button>
              </div>
            </div>
          </Card>

          <Card className="flex items-center justify-between p-5 opacity-75">
            <div>
              <h2 className="text-sm font-semibold">Streak và thống kê nâng cao</h2>
              <p className="mt-1 text-xs text-muted-foreground">
                Chưa có dữ liệu tương ứng trên client/server.
              </p>
            </div>
            <Badge className="border-border bg-muted text-muted-foreground">Sắp ra mắt</Badge>
          </Card>
        </div>
      </div>
    </motion.div>
  )
}

function StatCard({
  label,
  value,
  detail,
  icon,
}: {
  label: string
  value: number
  detail: string
  icon: ReactNode
}) {
  return (
    <Card className="flex items-start justify-between p-4">
      <div>
        <p className="text-xs font-medium text-muted-foreground">{label}</p>
        <p className="mt-2 text-2xl font-semibold tracking-tight">{value}</p>
        <p className="mt-1 text-xs text-muted-foreground">{detail}</p>
      </div>
      <span className="rounded-md bg-muted p-2 text-muted-foreground">{icon}</span>
    </Card>
  )
}
