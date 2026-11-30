import { useEffect } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { ArrowLeft, CalendarDays, Folder, Pencil } from 'lucide-react'
import { Button } from '../components/ui/button'
import { useProjectActions } from '../components/ProjectActions'
import { ProjectMenu } from '../components/ProjectRows'
import { RetryButton, WorkspaceSkeleton, WorkspaceState } from '../components/WorkspaceUI'
import { formatDate } from '../components/UI'
import { ApiError } from '../lib/api'
import { useProject } from '../lib/projects'

const validProjectId = /^[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}$/i

export default function ProjectDetail() {
  const { projectId = '' } = useParams()
  const navigate = useNavigate()
  const valid = validProjectId.test(projectId)
  const query = useProject(projectId, valid)
  const { open, dialog } = useProjectActions(() => navigate('/projects', { replace: true }))
  const project = query.data
  useEffect(() => {
    if (project) document.title = project.name + ' · ResearchOS'
  }, [project])

  if (valid && query.isPending) return <WorkspaceSkeleton label="Opening project…" />
  const missing =
    !valid || project === null || (query.error instanceof ApiError && query.error.status === 404)
  if (missing || !project || query.isError) {
    return (
      <section className="panel">
        <h1 className="sr-only">Project workspace</h1>
        <WorkspaceState
          title={missing ? 'Project not found' : 'Couldn’t open this project'}
          message={
            missing
              ? 'This project is unavailable in your workspace.'
              : 'Try loading the project again.'
          }
          error
          action={
            missing ? (
              <Link className="btn secondary" to="/projects">
                Back to project library
              </Link>
            ) : (
              <RetryButton retry={() => void query.refetch()} />
            )
          }
        />
      </section>
    )
  }
  return (
    <>
      <Link to="/projects" className="back-link">
        <ArrowLeft size={16} aria-hidden="true" /> Project library
      </Link>
      <header className="project-masthead field-theme">
        <div>
          <span className="project-masthead-icon">
            <Folder size={22} aria-hidden="true" />
          </span>
          <h1>{project.name}</h1>
        </div>
        <div className="actions">
          <Button variant="outline" onClick={() => open({ kind: 'edit', project })}>
            <Pencil size={16} aria-hidden="true" /> Edit project
          </Button>
          <ProjectMenu project={project} open={open} />
        </div>
      </header>
      <div className="detail-grid">
        <section className="panel detail-context">
          <h2>Research context</h2>
          {project.description ? (
            <p className="project-description">{project.description}</p>
          ) : (
            <>
              <p>
                Add the research question and any context you’ll need when you return to this
                project.
              </p>
              <Button size="sm" variant="outline" onClick={() => open({ kind: 'edit', project })}>
                Add a description
              </Button>
            </>
          )}
        </section>
        <aside className="panel detail-meta" aria-labelledby="project-metadata">
          <h2 id="project-metadata">
            <CalendarDays size={17} aria-hidden="true" /> Project details
          </h2>
          <dl>
            <div>
              <dt>Created</dt>
              <dd>
                <time dateTime={project.created_at}>{formatDate(project.created_at)}</time>
              </dd>
            </div>
            <div>
              <dt>Last updated</dt>
              <dd>
                <time dateTime={project.updated_at}>{formatDate(project.updated_at)}</time>
              </dd>
            </div>
          </dl>
        </aside>
      </div>
      {dialog}
    </>
  )
}
