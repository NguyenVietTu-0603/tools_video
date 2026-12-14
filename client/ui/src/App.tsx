import { useCallback, useEffect, useRef, useState } from 'react'
import {
  Activity,
  Bell,
  ChevronDown,
  CircleHelp,
  FolderKanban,
  LayoutDashboard,
  LoaderCircle,
  Plus,
  Search,
  Settings,
  Sparkles,
  Video,
  X,
} from 'lucide-react'
import type { ReactNode } from 'react'
import { motion } from 'motion/react'
import { ProjectDialog } from '@/components/ProjectDialog'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { AssistantPage } from '@/pages/AssistantPage'
import { OverviewPage } from '@/pages/OverviewPage'
import { ProjectsPage } from '@/pages/ProjectsPage'
import { SettingsPage } from '@/pages/SettingsPage'
import { WorkspacePage } from '@/pages/WorkspacePage'
import { YouTubeProductionPage } from '@/pages/YouTubeProductionPage'
import { callBridge, errorMessage, getBridge } from '@/lib/bridge'
import type {
  ConnectionState,
  CreateProjectInput,
  Job,
  Project,
  SettingsState,
  Snapshot,
  ProductionProjectState,
  Workflow,
} from '@/lib/types'
import { workflowLabels } from '@/lib/utils'

type Route = 'dashboard' | 'projects' | 'workspace' | 'assistant' | 'production' | 'settings'
type Toast = { message: string; type: 'success' | 'error' | 'info' }
type SaveState = 'saved' | 'saving' | 'error'

const emptyCatalog = { models: [], labels: [], rules: [] }
const initialSnapshot: Snapshot = {
  projects: [],
  currentProject: null,
  job: null,
  production: null,
  outputs: [],
  catalog: emptyCatalog,
  activeRuns: [],
}
const defaultSettings: SettingsState = {
  serverUrl: 'http://127.0.0.1:8787',
  clientKeyConfigured: false,
}

const routeTitles: Record<Route, string> = {
  dashboard: 'Dashboard',
  projects: 'Dự án',
  workspace: 'Workspace',
  assistant: 'Trợ lý AI',
    production: 'Sản xuất YouTube bằng AI',
  settings: 'Cài đặt',
}

function routeForProject(project: Project): Route {
  if (project.workflow === 'ai_video') return 'assistant'
  if (project.workflow === 'youtube_production') return 'production'
  return 'workspace'
}

export default function App() {
  const [route, setRoute] = useState<Route>('dashboard')
  const [snapshot, setSnapshot] = useState<Snapshot>(initialSnapshot)
  const [settings, setSettings] = useState<SettingsState>(defaultSettings)
  const [connection, setConnection] = useState<ConnectionState>({
    state: 'unknown',
    message: 'Chưa kiểm tra kết nối',
  })
  const [saveState, setSaveState] = useState<SaveState>('saved')
  const [appReady, setAppReady] = useState(() => !getBridge())
  const [createOpen, setCreateOpen] = useState(false)
  const [createWorkflow, setCreateWorkflow] = useState<Workflow>('transition_video')
  const [deleteTarget, setDeleteTarget] = useState<Project | null>(null)
  const [deleteBusy, setDeleteBusy] = useState(false)
  const [toast, setToast] = useState<Toast | null>(null)
  const [search, setSearch] = useState('')
  const snapshotRef = useRef(snapshot)
  const dirtyRef = useRef(false)
  const saveTimer = useRef<ReturnType<typeof setTimeout> | null>(null)
  const toastTimer = useRef<ReturnType<typeof setTimeout> | null>(null)

  const commitSnapshot = useCallback((next: Snapshot) => {
    snapshotRef.current = next
    setSnapshot(next)
  }, [])

  const updateProduction = useCallback((production: ProductionProjectState) => {
    const next = { ...snapshotRef.current, production }
    snapshotRef.current = next
    setSnapshot(next)
  }, [])

  const refreshSnapshot = useCallback(async () => {
    if (!getBridge()) return
    const refreshed = await callBridge((api) => api.get_snapshot())
    const current = snapshotRef.current
    const next: Snapshot = {
      ...refreshed,
      job: dirtyRef.current ? current.job : refreshed.job,
    }
    commitSnapshot(next)
  }, [commitSnapshot])

  const showToast = useCallback((message: string, type: Toast['type'] = 'info') => {
    setToast({ message, type })
    if (toastTimer.current) clearTimeout(toastTimer.current)
    toastTimer.current = setTimeout(() => setToast(null), 5000)
  }, [])

  const refreshConnection = useCallback(async () => {
    if (!getBridge()) {
      setConnection({
        state: 'disconnected',
        message: 'Chỉ khả dụng trong ứng dụng desktop',
      })
      return
    }
    const result = await callBridge((api) => api.check_connection())
    setConnection({ state: result.state, message: result.message })
    setSnapshot((current) => {
      const next = { ...current, catalog: result.catalog }
      snapshotRef.current = next
      return next
    })
    return result
  }, [])

  const persistJob = useCallback(async (job: Job, force = false) => {
    if (!getBridge()) return
    if (!force && snapshotRef.current.job !== job) return
    setSaveState('saving')
    try {
      await callBridge((api) => api.save_project(job))
      if (snapshotRef.current.job === job) dirtyRef.current = false
      setSaveState('saved')
    } catch (error) {
      setSaveState('error')
      showToast(errorMessage(error), 'error')
      throw error
    }
  }, [showToast])

  const saveNow = useCallback(async (force = false) => {
    if (saveTimer.current) clearTimeout(saveTimer.current)
    const job = snapshotRef.current.job
    if (job && (dirtyRef.current || force)) {
      await persistJob(job, true)
    }
  }, [persistJob])

  const changeJob = useCallback((updater: (job: Job) => Job) => {
    const current = snapshotRef.current
    if (!current.job) return
    const next = { ...current, job: updater(current.job) }
    dirtyRef.current = true
    snapshotRef.current = next
    setSnapshot(next)
    setSaveState('saving')
    if (saveTimer.current) clearTimeout(saveTimer.current)
    const nextJob = next.job
    saveTimer.current = setTimeout(() => {
      void persistJob(nextJob).catch(() => undefined)
    }, 650)
  }, [persistJob])

  const openProject = useCallback(async (project: Project) => {
    try {
      await saveNow()
      const next = await callBridge((api) => api.open_project(project.folder))
      dirtyRef.current = false
      setSaveState('saved')
      commitSnapshot(next)
      setRoute(routeForProject(project))
      setSearch('')
    } catch (error) {
      showToast(errorMessage(error), 'error')
    }
  }, [commitSnapshot, saveNow, showToast])

  const createProject = useCallback(async (input: CreateProjectInput) => {
    const next = await callBridge((api) =>
      api.create_project(
        input.name,
        input.workflow,
        input.shot_count,
        input.video_mode,
      ),
    )
    dirtyRef.current = false
    commitSnapshot(next)
    setCreateOpen(false)
    setRoute(input.workflow === 'ai_video'
      ? 'assistant'
      : input.workflow === 'youtube_production' ? 'production' : 'workspace')
    showToast('Đã tạo dự án.', 'success')
  }, [commitSnapshot, showToast])

  const deleteProject = useCallback(async () => {
    if (!deleteTarget) return
    setDeleteBusy(true)
    try {
      await saveNow()
      const wasCurrent = snapshotRef.current.currentProject?.folder === deleteTarget.folder
      const next = await callBridge((api) => api.delete_project(deleteTarget.folder))
      commitSnapshot(next)
      if (wasCurrent) setRoute('dashboard')
      setDeleteTarget(null)
      showToast('Đã xóa dự án và file thuộc project.', 'success')
    } catch (error) {
      showToast(errorMessage(error), 'error')
    } finally {
      setDeleteBusy(false)
    }
  }, [commitSnapshot, deleteTarget, saveNow, showToast])

  const executeRun = useCallback(async (action: () => Promise<unknown>) => {
    try {
      await saveNow()
      const result = await refreshConnection()
      if (!result || result.state !== 'connected') {
        setRoute('settings')
        throw new Error(result?.message || 'Kiểm tra kết nối server trước khi chạy.')
      }
      await action()
      await refreshSnapshot()
      showToast('Tác vụ đã được gửi tới server.', 'success')
    } catch (error) {
      showToast(errorMessage(error), 'error')
    }
  }, [refreshConnection, refreshSnapshot, saveNow, showToast])

  const runProject = useCallback(
    () => executeRun(() => callBridge((api) => api.run_project())),
    [executeRun],
  )
  const resumeProject = useCallback(
    () => executeRun(() => callBridge((api) => api.resume_project())),
    [executeRun],
  )
  const runShot = useCallback(
    (index: number, resume: boolean) =>
      executeRun(() =>
        callBridge((api) =>
          resume ? api.resume_shot(index) : api.run_shot(index),
        ),
      ),
    [executeRun],
  )

  const openCreate = useCallback((workflow: Workflow = 'transition_video') => {
    setCreateWorkflow(workflow)
    setCreateOpen(true)
  }, [])

  const saveSettings = useCallback(async (serverUrl: string, key: string) => {
    try {
      const saved = await callBridge((api) => api.save_settings(serverUrl, key))
      setSettings(saved)
      const result = await refreshConnection()
      showToast(
        result?.state === 'connected'
          ? 'Đã lưu và kết nối tới server.'
          : 'Đã lưu cấu hình; kiểm tra lại URL hoặc key client.',
        result?.state === 'connected' ? 'success' : 'info',
      )
    } catch (error) {
      showToast(errorMessage(error), 'error')
      throw error
    }
  }, [refreshConnection, showToast])

  const checkConnection = useCallback(async () => {
    try {
      const result = await refreshConnection()
      showToast(result?.message ?? 'Đã kiểm tra kết nối.', result?.state === 'connected' ? 'success' : 'info')
    } catch (error) {
      showToast(errorMessage(error), 'error')
    }
  }, [refreshConnection, showToast])

  useEffect(() => {
    let active = true
    const load = async () => {
      if (!getBridge()) {
        if (active) setAppReady(true)
        return
      }
      try {
        const data = await callBridge((api) => api.bootstrap())
        if (!active) return
        setSettings(data.settings)
        commitSnapshot(data)
        setAppReady(true)
        try {
          const result = await refreshConnection()
          if (result?.state === 'error') setConnection({ state: 'error', message: result.message })
        } catch (error) {
          setConnection({ state: 'error', message: errorMessage(error) })
        }
      } catch (error) {
        if (active) {
          setAppReady(true)
          showToast(errorMessage(error), 'error')
        }
      }
    }
    const handleReady = () => void load()
    window.addEventListener('pywebviewready', handleReady)
    if (getBridge()) void load()
    return () => {
      active = false
      window.removeEventListener('pywebviewready', handleReady)
      if (saveTimer.current) clearTimeout(saveTimer.current)
      if (toastTimer.current) clearTimeout(toastTimer.current)
    }
  }, [commitSnapshot, refreshConnection, showToast])

  useEffect(() => {
    if (!appReady || !getBridge()) return
    const snapshotTimer = setInterval(() => {
      void refreshSnapshot().catch(() => undefined)
    }, 2500)
    const connectionTimer = setInterval(() => {
      void refreshConnection().catch(() => undefined)
    }, 30000)
    return () => {
      clearInterval(snapshotTimer)
      clearInterval(connectionTimer)
    }
  }, [appReady, refreshConnection, refreshSnapshot])

  const currentProject = snapshot.currentProject
  const navToProjects = () => {
    setRoute('projects')
    setSearch('')
  }
  const title =
    (route === 'workspace' || route === 'production') && currentProject
      ? currentProject.name
      : routeTitles[route]

  return (
    <div className="app-shell flex h-full w-full overflow-hidden">
      <aside className="app-sidebar flex w-[220px] shrink-0 flex-col border-r border-border bg-card">
        <button
          type="button"
          className="flex h-[60px] items-center gap-3 border-b border-border px-5 text-left"
          onClick={() => setRoute('dashboard')}
        >
          <span className="flex size-8 items-center justify-center rounded-lg bg-primary text-white">
            <Video size={17} />
          </span>
          <span className="min-w-0">
            <span className="block truncate text-sm font-semibold">VideoForge AI</span>
            <span className="block text-[10px] text-muted-foreground">Desktop client</span>
          </span>
        </button>

        <nav className="space-y-1 px-3 py-4" aria-label="Điều hướng chính">
          <NavButton
            active={route === 'dashboard'}
            icon={<LayoutDashboard size={17} />}
            label="Dashboard"
            onClick={() => setRoute('dashboard')}
          />
          <NavButton
            active={route === 'projects'}
            icon={<FolderKanban size={17} />}
            label="Dự án"
            onClick={navToProjects}
            count={snapshot.projects.length}
          />
          <NavButton
            active={route === 'assistant'}
            icon={<Sparkles size={17} />}
            label="Trợ lý AI"
            onClick={() => setRoute('assistant')}
          />
          {currentProject?.workflow === 'youtube_production' && (
            <NavButton
              active={route === 'production'}
              icon={<Sparkles size={17} />}
              label="Sản xuất YouTube"
              onClick={() => setRoute('production')}
            />
          )}
          <div className="my-4 border-t border-border" />
          <NavButton
            active={route === 'settings'}
            icon={<Settings size={17} />}
            label="Kết nối & cài đặt"
            onClick={() => setRoute('settings')}
          />
        </nav>

        <div className="sidebar-project mx-3 mt-2 rounded-lg border border-border bg-background p-3">
          <p className="mb-2 text-[10px] font-semibold uppercase tracking-wide text-muted-foreground">
            Project hiện tại
          </p>
          {currentProject ? (
            <button
              type="button"
              onClick={() => setRoute(routeForProject(currentProject))}
              className="w-full text-left"
            >
              <span className="block truncate text-xs font-medium">{currentProject.name}</span>
              <span className="mt-1 block truncate text-[10px] text-muted-foreground">
                {workflowLabels[currentProject.workflow] ?? currentProject.workflow}
              </span>
            </button>
          ) : (
            <p className="text-xs text-muted-foreground">Chưa mở project</p>
          )}
        </div>

        <div className="mt-auto space-y-3 p-3">
          <div className="flex items-center justify-between rounded-md border border-border px-3 py-2">
            <span className="flex items-center gap-2 text-xs">
              <span className={`size-2 rounded-full ${connectionColor(connection.state)}`} />
              <span className="truncate">{connection.message}</span>
            </span>
            <button
              type="button"
              className="shrink-0 text-muted-foreground hover:text-foreground"
              aria-label="Kiểm tra kết nối"
              onClick={() => void checkConnection()}
            >
              <Activity size={14} />
            </button>
          </div>
          <div className="flex items-center gap-3 rounded-md border border-border px-3 py-2.5">
            <span className="flex size-8 items-center justify-center rounded-full bg-muted text-xs font-semibold">
              VF
            </span>
            <span className="min-w-0 flex-1">
              <span className="block text-xs font-medium">Ứng dụng desktop</span>
              <span className="block text-[10px] text-muted-foreground">Tài khoản · Sắp ra mắt</span>
            </span>
            <ChevronDown size={14} className="text-muted-foreground" />
          </div>
        </div>
      </aside>

      <div className="flex min-w-0 flex-1 flex-col">
        <header className="flex h-[60px] shrink-0 items-center gap-4 border-b border-border bg-background px-5">
          <div className="min-w-0 flex-1">
            <p className="truncate text-sm font-semibold">{title}</p>
            {route === 'workspace' && currentProject && (
              <p className="truncate text-[10px] text-muted-foreground">
                {workflowLabels[currentProject.workflow]}
              </p>
            )}
          </div>
          <label className="top-search relative hidden w-full max-w-[440px] md:block">
            <Search size={15} className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-muted-foreground" />
            <Input
              value={search}
              onFocus={() => {
                if (route !== 'projects') setRoute('projects')
              }}
              onChange={(event) => {
                setSearch(event.target.value)
                if (route !== 'projects') setRoute('projects')
              }}
              placeholder="Tìm dự án…"
              className="h-9 border-transparent bg-card pl-9"
              aria-label="Tìm dự án"
            />
            {search && (
              <button
                type="button"
                className="absolute right-2 top-1/2 -translate-y-1/2 rounded p-1 text-muted-foreground hover:text-foreground"
                onClick={() => setSearch('')}
                aria-label="Xóa tìm kiếm"
              >
                <X size={13} />
              </button>
            )}
          </label>
          <Button
            variant="ghost"
            size="icon"
            disabled
            title="Thông báo · Sắp ra mắt"
            aria-label="Thông báo, sắp ra mắt"
          >
            <Bell size={17} />
          </Button>
          <Button size="sm" onClick={() => openCreate()}>
            <Plus size={16} />
            <span className="hidden sm:inline">Tạo dự án</span>
          </Button>
        </header>

        <main className="min-h-0 flex-1 overflow-y-auto p-4 md:p-6">
          {!appReady ? (
            <div className="flex h-full items-center justify-center gap-3 text-sm text-muted-foreground">
              <LoaderCircle size={18} className="animate-spin" />
              Đang khởi tạo ứng dụng…
            </div>
          ) : (
            <>
              {route === 'dashboard' && (
                <OverviewPage
                  projects={snapshot.projects}
                  onCreate={() => openCreate()}
                  onOpenProject={(project) => void openProject(project)}
                  onDeleteProject={setDeleteTarget}
                  onOpenAssistant={() => setRoute('assistant')}
                  onOpenProjects={navToProjects}
                />
              )}
              {route === 'projects' && (
                <ProjectsPage
                  projects={snapshot.projects}
                  onCreate={() => openCreate()}
                  onOpenProject={(project) => void openProject(project)}
                  onDeleteProject={setDeleteTarget}
                  searchTerm={search}
                  onSearchTermChange={setSearch}
                />
              )}
              {route === 'workspace' && currentProject && snapshot.job && (
                currentProject.workflow === 'image' ? (
                  <FeaturePlaceholder
                    title="Tạo ảnh"
                    description="Workflow tạo ảnh chưa được hỗ trợ trong client."
                  />
                ) : (
                  <WorkspacePage
                    key={currentProject.folder}
                    project={currentProject}
                    job={snapshot.job}
                    outputs={snapshot.outputs}
                    catalog={snapshot.catalog}
                    activeRuns={snapshot.activeRuns ?? []}
                    saving={saveState}
                    onChangeJob={changeJob}
                    onSave={() => saveNow(true)}
                    onRun={runProject}
                    onResume={resumeProject}
                    onRunShot={runShot}
                    onOpenFolder={() =>
                      callBridge((api) => api.open_project_folder())
                        .catch((error: unknown) => showToast(errorMessage(error), 'error'))
                    }
                    onToast={showToast}
                  />
                )
              )}
              {route === 'workspace' && !currentProject && (
                <FeaturePlaceholder
                  title="Chưa mở dự án"
                  description="Chọn một dự án trong danh sách để mở workspace."
                  action={() => navToProjects()}
                  actionLabel="Mở danh sách dự án"
                />
              )}
              {route === 'assistant' && (
                <AssistantPage
                  key={currentProject?.folder ?? 'no-project'}
                  project={currentProject}
                  onCreateProject={() => openCreate('ai_video')}
                  onToast={showToast}
                  onExported={() => {
                    dirtyRef.current = false
                    setRoute('workspace')
                    void refreshSnapshot().catch((error: unknown) => showToast(errorMessage(error), 'error'))
                  }}
                />
              )}
              {route === 'production' && currentProject?.workflow === 'youtube_production' && snapshot.production && (
                <YouTubeProductionPage
                  key={currentProject.folder}
                  project={currentProject}
                  production={snapshot.production}
                  onProductionUpdated={updateProduction}
                  onToast={showToast}
                />
              )}
              {route === 'production' && (!currentProject || !snapshot.production) && (
                <FeaturePlaceholder
                  title="Chưa mở project sản xuất YouTube"
                  description="Tạo hoặc mở một project Sản xuất YouTube bằng AI để bắt đầu."
                  action={navToProjects}
                  actionLabel="Mở danh sách dự án"
                />
              )}
              {route === 'settings' && (
                <SettingsPage
                  settings={settings}
                  connection={connection}
                  onSave={saveSettings}
                  onCheck={checkConnection}
                />
              )}
            </>
          )}
        </main>
      </div>

      <ProjectDialog
        key={createWorkflow}
        open={createOpen}
        initialWorkflow={createWorkflow}
        onClose={() => setCreateOpen(false)}
        onCreate={createProject}
      />

      {deleteTarget && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 p-5">
          <div
            role="dialog"
            aria-modal="true"
            aria-labelledby="delete-title"
            className="w-full max-w-md rounded-xl border border-border bg-card p-5 shadow-2xl"
          >
            <h2 id="delete-title" className="font-semibold">Xóa dự án “{deleteTarget.name}”?</h2>
            <p className="mt-2 text-sm leading-6 text-muted-foreground">
              Toàn bộ file trong thư mục dự án trên máy sẽ bị xóa. Hành động này không thể hoàn tác.
            </p>
            <div className="mt-5 flex justify-end gap-2">
              <Button variant="secondary" onClick={() => setDeleteTarget(null)} disabled={deleteBusy}>
                Hủy
              </Button>
              <Button variant="destructive" onClick={() => void deleteProject()} disabled={deleteBusy}>
                {deleteBusy && <LoaderCircle size={15} className="animate-spin" />}
                Xóa dự án
              </Button>
            </div>
          </div>
        </div>
      )}

      {toast && (
        <motion.div
          role={toast.type === 'error' ? 'alert' : 'status'}
          initial={{ opacity: 0, x: 18 }}
          animate={{ opacity: 1, x: 0 }}
          exit={{ opacity: 0, x: 18 }}
          className={`fixed bottom-5 right-5 z-[60] flex max-w-[min(90vw,460px)] items-start gap-3 rounded-lg border px-4 py-3 shadow-xl ${
            toast.type === 'error'
              ? 'border-red-500/30 bg-[#241719] text-red-200'
              : toast.type === 'success'
                ? 'border-emerald-500/30 bg-[#15221c] text-emerald-200'
                : 'border-border bg-card text-foreground'
          }`}
        >
          <span className="flex-1 text-sm leading-5">{toast.message}</span>
          <button type="button" onClick={() => setToast(null)} aria-label="Đóng thông báo">
            <X size={15} />
          </button>
        </motion.div>
      )}
    </div>
  )
}

function NavButton({
  icon,
  label,
  active,
  count,
  onClick,
}: {
  icon: ReactNode
  label: string
  active: boolean
  count?: number
  onClick: () => void
}) {
  return (
    <button
      type="button"
      onClick={onClick}
      className={`flex h-10 w-full items-center gap-3 rounded-md px-3 text-left text-sm transition-colors ${
        active
          ? 'bg-primary/15 font-medium text-foreground'
          : 'text-muted-foreground hover:bg-accent hover:text-foreground'
      }`}
    >
      {icon}
      <span className="flex-1">{label}</span>
      {count !== undefined && (
        <span className="text-xs text-muted-foreground">{count}</span>
      )}
    </button>
  )
}

function FeaturePlaceholder({
  title,
  description,
  action,
  actionLabel,
}: {
  title: string
  description: string
  action?: () => void
  actionLabel?: string
}) {
  return (
    <div className="flex min-h-[55vh] flex-col items-center justify-center text-center">
      <div className="rounded-full bg-muted p-4 text-muted-foreground">
        <CircleHelp size={24} />
      </div>
      <h1 className="mt-4 text-lg font-semibold">{title}</h1>
      <p className="mt-2 max-w-md text-sm leading-6 text-muted-foreground">{description}</p>
      {action && actionLabel && (
        <Button className="mt-5" variant="secondary" onClick={action}>
          {actionLabel}
        </Button>
      )}
      {!action && (
        <Badge className="mt-4 border-border bg-muted text-muted-foreground">Sắp ra mắt</Badge>
      )}
    </div>
  )
}

function connectionColor(state: ConnectionState['state']) {
  if (state === 'connected') return 'bg-emerald-400'
  if (state === 'error' || state === 'unavailable') return 'bg-red-400'
  return 'bg-muted-foreground'
}
