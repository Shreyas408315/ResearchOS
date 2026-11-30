import { useLocation, useNavigate } from 'react-router-dom'
import { ChevronDown, FolderOpen, ListFilter, Plus, X } from 'lucide-react'
import { Button } from '../components/ui/button'
import { ProjectSearch } from '../components/ProjectSearch'
import { ProjectRows } from '../components/ProjectRows'
import { useProjectActions } from '../components/ProjectActions'
import {
  PageTitle,
  RetryButton,
  WorkspaceSkeleton,
  WorkspaceState,
} from '../components/WorkspaceUI'
import { useProjects } from '../lib/projects'
import { readLibraryView, type LibraryView } from '../lib/libraryView'

export default function Projects() {
  const query = useProjects()
  const { open, dialog } = useProjectActions()
  const { state } = useLocation()
  const navigate = useNavigate()
  const view = readLibraryView(state)
  const { search, days, order } = view
  const setView = (next: Partial<LibraryView>) =>
    navigate('/projects', { replace: true, state: { libraryView: { ...view, ...next } } })
  const term = search.trim().toLocaleLowerCase()
  const projects = query.data ?? []
  const cutoff = new Date()
  cutoff.setHours(0, 0, 0, 0)
  cutoff.setDate(cutoff.getDate() - days + 1)
  const visible = projects
    .filter(
      (project) =>
        (project.name + ' ' + project.description).toLocaleLowerCase().includes(term) &&
        (!days || new Date(project.updated_at) >= cutoff),
    )
    .sort((a, b) => {
      if (order === 'name') return a.name.localeCompare(b.name)
      if (order === 'created') return Date.parse(b.created_at) - Date.parse(a.created_at)
      return Date.parse(b.updated_at) - Date.parse(a.updated_at)
    })
  const create = (
    <Button data-create-project onClick={() => open({ kind: 'create' })}>
      <Plus size={18} aria-hidden="true" /> Create project
    </Button>
  )
  return (
    <>
      <PageTitle
        title="Project library"
        description="Find an investigation by name or by what you wrote about it."
        actions={projects.length || !query.isSuccess ? create : undefined}
      />
      {query.isPending ? (
        <WorkspaceSkeleton label="Loading projects…" layout="library" />
      ) : (
        <section className="library-panel" aria-label="Project library">
          {query.isError ? (
            <WorkspaceState
              title="Couldn’t load projects"
              message={query.error.message}
              error
              action={<RetryButton retry={() => void query.refetch()} />}
            />
          ) : projects.length === 0 ? (
            <div className="library-empty">
              <WorkspaceState
                title="Your library is ready"
                message="Create a project to keep a research question and its context together."
                icon={<FolderOpen size={21} />}
                action={create}
              />
            </div>
          ) : (
            <>
              <div className="library-toolbar">
                <ProjectSearch value={search} onChange={(search) => setView({ search })} />
                <div className="library-filters">
                  <label className="filter-control">
                    <ListFilter size={16} aria-hidden="true" />
                    <select
                      aria-label="Filter by last update"
                      value={days}
                      onChange={(event) => setView({ days: Number(event.target.value) })}
                    >
                      <option value={0}>Updated anytime</option>
                      <option value={7}>Last 7 days</option>
                      <option value={30}>Last 30 days</option>
                    </select>
                    <ChevronDown size={14} aria-hidden="true" />
                  </label>
                  <label className="filter-control sort-control">
                    <select
                      aria-label="Sort projects"
                      value={order}
                      onChange={(event) =>
                        setView({ order: event.target.value as LibraryView['order'] })
                      }
                    >
                      <option value="updated">Last updated</option>
                      <option value="created">Newest first</option>
                      <option value="name">Name A–Z</option>
                    </select>
                    <ChevronDown size={14} aria-hidden="true" />
                  </label>
                </div>
              </div>
              <div className="library-status">
                <output className="result-count">
                  {term || days ? visible.length + ' of ' : ''}
                  {projects.length} {projects.length === 1 ? 'project' : 'projects'}
                </output>
                {term && (
                  <button className="filter-chip" type="button" aria-label={'Remove search: ' + search.trim()}
                    onClick={() => setView({ search: '' })}>
                    <span>“{search.trim()}”</span><X size={15} aria-hidden="true" />
                  </button>
                )}
                {days > 0 && (
                  <button className="filter-chip" type="button" aria-label={'Remove last ' + days + ' days filter'}
                    onClick={() => setView({ days: 0 })}>
                    <span>Last {days} days</span><X size={15} aria-hidden="true" />
                  </button>
                )}
                {visible.length > 0 && (term || days) ? (
                  <button
                    className="text-button"
                    type="button"
                    onClick={() => setView({ search: '', days: 0 })}
                  >
                    Clear filters
                  </button>
                ) : null}
              </div>
              {visible.length ? (
                <>
                  <div className="library-columns" aria-hidden="true">
                    <span>Project</span>
                    <span>Last updated</span>
                  </div>
                  <ProjectRows projects={visible} label="Projects" open={open} libraryView={view} />
                </>
              ) : (
                <WorkspaceState
                  title="No matching projects"
                  message="Try a different search or update period."
                  action={
                    <Button variant="outline" onClick={() => setView({ search: '', days: 0 })}>
                      Clear filters
                    </Button>
                  }
                />
              )}
            </>
          )}
        </section>
      )}
      {dialog}
    </>
  )
}
