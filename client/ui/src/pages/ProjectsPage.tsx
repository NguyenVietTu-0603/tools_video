import { FolderPlus, Search } from 'lucide-react'
import { ProjectCard } from '@/components/ProjectCard'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import type { Project } from '@/lib/types'
import { statusLabels, workflowLabels } from '@/lib/utils'
import { useMemo, useState } from 'react'

type Props = {
  projects: Project[]
  onCreate: () => void
  onOpenProject: (project: Project) => void
  onDeleteProject: (project: Project) => void
  searchTerm: string
  onSearchTermChange: (value: string) => void
}

export function ProjectsPage({
  projects,
  onCreate,
  onOpenProject,
  onDeleteProject,
  searchTerm,
  onSearchTermChange,
}: Props) {
  const [workflow, setWorkflow] = useState('all')
  const [status, setStatus] = useState('all')
  const query = searchTerm

  const filtered = useMemo(
    () =>
      projects.filter((project) => {
        const matchesQuery = project.name.toLocaleLowerCase().includes(query.toLocaleLowerCase())
        const matchesWorkflow = workflow === 'all' || project.workflow === workflow
        const matchesStatus = status === 'all' || project.status === status
        return matchesQuery && matchesWorkflow && matchesStatus
      }),
    [projects, query, status, workflow],
  )

  return (
    <div className="space-y-5">
      <div className="flex flex-col gap-3 xl:flex-row">
        <label className="relative min-w-0 flex-1">
          <Search
            size={16}
            className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-muted-foreground"
          />
          <Input
            value={query}
            onChange={(event) => onSearchTermChange(event.target.value)}
            placeholder="Tìm theo tên dự án…"
            className="pl-9"
          />
        </label>
        <select
          className="h-10 rounded-md border border-input bg-card px-3 text-sm text-foreground"
          value={workflow}
          onChange={(event) => setWorkflow(event.target.value)}
          aria-label="Lọc theo workflow"
        >
          <option value="all">Tất cả workflow</option>
          {Object.entries(workflowLabels).map(([key, label]) => (
            <option key={key} value={key}>{label}</option>
          ))}
        </select>
        <select
          className="h-10 rounded-md border border-input bg-card px-3 text-sm text-foreground"
          value={status}
          onChange={(event) => setStatus(event.target.value)}
          aria-label="Lọc theo trạng thái"
        >
          <option value="all">Tất cả trạng thái</option>
          {Object.entries(statusLabels).map(([key, label]) => (
            <option key={key} value={key}>{label}</option>
          ))}
        </select>
        <Button onClick={onCreate}>
          <FolderPlus size={16} />
          Tạo dự án
        </Button>
      </div>

      {filtered.length === 0 ? (
        <div className="flex min-h-72 flex-col items-center justify-center rounded-xl border border-dashed border-border px-6 text-center">
          <h2 className="font-medium">
            {projects.length ? 'Không tìm thấy dự án phù hợp' : 'Chưa có dự án'}
          </h2>
          <p className="mt-2 max-w-md text-sm text-muted-foreground">
            {projects.length
              ? 'Thử thay đổi từ khóa tìm kiếm hoặc bộ lọc.'
              : 'Tạo dự án để bắt đầu thiết lập shot và gửi tác vụ.'}
          </p>
          {!projects.length && (
            <Button className="mt-5" onClick={onCreate}>
              <FolderPlus size={16} />
              Tạo dự án đầu tiên
            </Button>
          )}
        </div>
      ) : (
        <div className="grid gap-4 md:grid-cols-2 2xl:grid-cols-3">
          {filtered.map((project) => (
            <ProjectCard
              key={project.id || project.folder}
              project={project}
              onOpen={onOpenProject}
              onDelete={onDeleteProject}
            />
          ))}
        </div>
      )}
    </div>
  )
}
