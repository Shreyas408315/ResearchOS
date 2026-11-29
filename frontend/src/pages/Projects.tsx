import { useState } from 'react'
import { Link } from 'react-router-dom'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import {
  Activity,
  Folder,
  FolderOpen,
  Folders,
  Pencil,
  Plus,
  Search,
  Trash2,
  Ellipsis,
  ListFilter,
  ChevronDown,
} from 'lucide-react'
import { toast } from 'sonner'
import { Button } from '../components/ui/button'
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from '../components/ui/dropdown-menu'
import { Skeleton } from '../components/ui/skeleton'
import ProjectChart from '../components/ProjectChart'
import { formatDate } from '../components/UI'
import { ProjectDialog, type ProjectAction } from '../components/ProjectDialog'
import type { Project } from '../lib/api'
import { api, useSession } from '../lib/session'

export default function Projects({ dashboard = false }: { dashboard?: boolean }) {
  const { user } = useSession()
  const client = useQueryClient()
  const [search, setSearch] = useState('')
  const [action, setAction] = useState<ProjectAction | null>(null)
  const [days, setDays] = useState(0)
  const key = ['projects', user!.id]
  const query = useQuery({ queryKey: key, queryFn: () => api<Project[]>('/projects') })
  const projects = query.data || []
  const term = search.trim().toLowerCase()
  const cutoff = new Date()
  cutoff.setDate(cutoff.getDate() - days)
  const visible = dashboard
    ? projects.slice(0, 5)
    : projects.filter(
        (project) =>
          (project.name + ' ' + project.description).toLowerCase().includes(term) &&
          (!days || new Date(project.updated_at) >= cutoff),
      )
  const filtered = !dashboard && Boolean(term || days)
  return (
    <>
      <div className="page-title">
        <div>
          <p className="kicker">
            <span className="kicker-rule" />
            Personal workspace
          </p>
          <h1>{dashboard ? 'Welcome, ' + user!.full_name.split(/\s+/)[0] : 'Projects'}</h1>
          <p>
            {dashboard
              ? 'An overview of your research workspace.'
              : 'Create, find, and manage your research projects.'}
          </p>
        </div>
        <Button data-create-project onClick={() => setAction({ kind: 'create' })}>
          <Plus size={18} />
          Create project
        </Button>
      </div>
      {dashboard && (
        <div className="overview-grid">
          <section className="stat-panel">
            <div className="tile-label">
              <Folders size={18} />
              Total projects
            </div>
            <strong>{query.isSuccess ? projects.length : '—'}</strong>
            <Link to="/projects">View projects</Link>
          </section>
          <section className="chart-panel">
            {query.isSuccess ? (
              <ProjectChart projects={projects} />
            ) : (
              <div role="status">
                {query.isPending ? (
                  <>
                    <Skeleton className="skeleton-heading" />
                    <span className="sr-only">Loading chart</span>
                  </>
                ) : (
                  'Chart unavailable'
                )}
              </div>
            )}
          </section>
        </div>
      )}
      <section className="panel">
        <div className="panel-head">
          <h2>{dashboard ? 'Recent projects' : 'Project library'}</h2>
          {dashboard ? (
            <Link to="/projects">View all</Link>
          ) : (
            <div className="library-filters">
              <label className="search">
                <Search size={17} />
                <input
                  type="search"
                  aria-label="Search projects"
                  placeholder="Search projects"
                  value={search}
                  onChange={(e) => setSearch(e.target.value)}
                />
              </label>
              <label className="filter-control">
                <ListFilter size={16} />
                <select
                  aria-label="Filter by last update"
                  value={days}
                  onChange={(e) => setDays(Number(e.target.value))}
                >
                  <option value={0}>Any time</option>
                  <option value={7}>Last 7 days</option>
                  <option value={30}>Last 30 days</option>
                </select>
                <ChevronDown size={14} />
              </label>
            </div>
          )}
        </div>
        {query.isPending ? (
          <div className="skeleton-list" role="status">
            <span className="sr-only">Loading projects…</span>
            {[0, 1, 2].map((i) => (
              <Skeleton key={i} />
            ))}
          </div>
        ) : query.isError ? (
          <div className="empty">
            <p role="alert">{query.error.message}</p>
            <button className="btn secondary" onClick={() => void query.refetch()}>
              Try again
            </button>
          </div>
        ) : visible.length === 0 ? (
          <div className="empty">
            <span className="feature-icon">
              <FolderOpen />
            </span>
            <h3>{filtered ? 'No matching projects' : 'Your library is ready'}</h3>
            <p>
              {filtered
                ? 'Try a different search or update period.'
                : 'Create your first project to start organizing your research.'}
            </p>
            {filtered && (
              <Button
                variant="outline"
                size="sm"
                onClick={() => {
                  setSearch('')
                  setDays(0)
                }}
              >
                Clear filters
              </Button>
            )}
          </div>
        ) : (
          <table className="project-table">
            <caption className="sr-only">
              {dashboard ? 'Recent projects' : 'Project library'}
            </caption>
            <thead>
              <tr>
                <th scope="col">Project name</th>
                <th scope="col" className="date-cell">
                  Last updated
                </th>
                <th scope="col">
                  <span className="sr-only">Actions</span>
                </th>
              </tr>
            </thead>
            <tbody>
              {visible.map((project) => (
                <tr key={project.id}>
                  <td>
                    <div className="name-cell">
                      <span className="project-symbol">
                        <Folder size={20} />
                      </span>
                      <div className="project-info">
                        <button
                          className="project-name"
                          onClick={() => setAction({ kind: 'edit', project })}
                        >
                          {project.name}
                        </button>
                        {project.description && (
                          <p title={project.description}>{project.description}</p>
                        )}
                        <small className="mobile-date">
                          Updated {formatDate(project.updated_at)}
                        </small>
                      </div>
                    </div>
                  </td>
                  <td className="date-cell">
                    <time dateTime={project.updated_at}>{formatDate(project.updated_at)}</time>
                  </td>
                  <td className="action-cell">
                    <DropdownMenu>
                      <DropdownMenuTrigger
                        className="icon-btn"
                        aria-label={'Actions for ' + project.name}
                      >
                        <Ellipsis size={18} />
                      </DropdownMenuTrigger>
                      <DropdownMenuContent>
                        <DropdownMenuItem onClick={() => setAction({ kind: 'edit', project })}>
                          <Pencil size={15} />
                          Edit project
                        </DropdownMenuItem>
                        <DropdownMenuItem
                          className="delete-item"
                          onClick={() => setAction({ kind: 'delete', project })}
                        >
                          <Trash2 size={15} />
                          Delete project
                        </DropdownMenuItem>
                      </DropdownMenuContent>
                    </DropdownMenu>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </section>
      {dashboard && (
        <section className="activity-strip">
          <Activity size={18} />
          <div>
            <h2>Recent activity</h2>
            <p>Activity history will appear here.</p>
          </div>
        </section>
      )}
      {action && (
        <ProjectDialog
          action={action}
          close={() => setAction(null)}
          saved={() => {
            toast.success(
              action.kind === 'create'
                ? 'Project created.'
                : action.kind === 'edit'
                  ? 'Changes saved.'
                  : 'Project deleted.',
              { id: 'project-mutation' },
            )
            setAction(null)
            void client.invalidateQueries({ queryKey: key })
          }}
        />
      )}
    </>
  )
}
