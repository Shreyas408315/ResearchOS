import { useState } from 'react'
import { ChevronDown, FolderOpen, ListFilter, Plus } from 'lucide-react'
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

export default function Projects() {
  const query = useProjects()
  const { open, dialog } = useProjectActions()
  const [search, setSearch] = useState('')
  const [days, setDays] = useState(0)
  const [order, setOrder] = useState('updated')
  const term = search.trim().toLocaleLowerCase()
  const projects = query.data ?? []
  const cutoff = new Date()
  cutoff.setDate(cutoff.getDate() - days)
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
        description="Find and manage the investigations in your workspace."
        actions={projects.length || !query.isSuccess ? create : undefined}
      />
      {query.isPending ? (
        <WorkspaceSkeleton label="Loading projects…" />
      ) : (
        <section className="panel library-panel" aria-label="Project library">
          {query.isError ? (
            <WorkspaceState
              title="Couldn’t load projects"
              message={query.error.message}
              error
              action={<RetryButton retry={() => void query.refetch()} />}
            />
          ) : projects.length === 0 ? (
            <WorkspaceState
              title="Your library is ready"
              message="Create a project to keep a research question and its context together."
              icon={<FolderOpen size={21} />}
              action={create}
            />
          ) : (
            <>
              <div className="library-toolbar">
                <ProjectSearch value={search} onChange={setSearch} />
                <div className="library-filters">
                  <label className="filter-control">
                    <ListFilter size={16} aria-hidden="true" />
                    <select
                      aria-label="Filter by last update"
                      value={days}
                      onChange={(event) => setDays(Number(event.target.value))}
                    >
                      <option value={0}>Any time</option>
                      <option value={7}>Last 7 days</option>
                      <option value={30}>Last 30 days</option>
                    </select>
                    <ChevronDown size={14} aria-hidden="true" />
                  </label>
                  <label className="filter-control sort-control">
                    <select
                      aria-label="Sort projects"
                      value={order}
                      onChange={(event) => setOrder(event.target.value)}
                    >
                      <option value="updated">Last updated</option>
                      <option value="created">Newest first</option>
                      <option value="name">Name A–Z</option>
                    </select>
                    <ChevronDown size={14} aria-hidden="true" />
                  </label>
                </div>
              </div>
              <output className="result-count">
                {term || days ? visible.length + ' of ' : ''}
                {projects.length} {projects.length === 1 ? 'project' : 'projects'}
              </output>
              {visible.length ? (
                <ProjectRows projects={visible} label="Projects" open={open} />
              ) : (
                <WorkspaceState
                  title="No matching projects"
                  message="Try a different search or update period."
                  action={
                    <Button
                      variant="outline"
                      onClick={() => {
                        setSearch('')
                        setDays(0)
                      }}
                    >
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
