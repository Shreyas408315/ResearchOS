import { useEffect } from 'react'
import { Link, useLocation, useNavigate, useParams } from 'react-router-dom'
import { ArrowLeft, Folder, Pencil } from 'lucide-react'
import { Button } from '../components/ui/button'
import { useProjectActions } from '../components/ProjectActions'
import { ProjectMenu } from '../components/ProjectRows'
import { ResearchWorkspace } from '../components/ResearchWorkspace'
import { RetryButton, WorkspaceSkeleton, WorkspaceState } from '../components/WorkspaceUI'
import { formatDate } from '../components/UI'
import { ApiError } from '../lib/api'
import { isProjectId, useProject } from '../lib/projects'
import { useSession } from '../lib/session'
import { rememberWorkspace } from '../lib/recentWorkspace'

export default function ProjectDetail() {
  const { projectId = '' } = useParams()
  const { state } = useLocation()
  const navigate = useNavigate()
  const owner = useSession().user!.id
  const valid = isProjectId(projectId)
  const query = useProject(projectId, valid)
  const { open, dialog } = useProjectActions(() => navigate('/projects', { replace: true, state }))
  const project = query.data
  useEffect(() => {
    if (project && !query.isError) {
      document.title = project.name + ' · ResearchOS'
      rememberWorkspace(owner, project.id)
    }
  }, [owner, project, query.isError])

  if (valid && query.isPending) return <WorkspaceSkeleton label="Opening project…" layout="project" />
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
              <Link className="btn secondary" to="/projects" state={state}>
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
  const edit = () => open({ kind: 'edit', project })
  return (
    <article className="project-document" aria-labelledby="project-name">
      <header className="project-masthead">
        <div>
          <p className="project-kind">
            <Folder size={17} aria-hidden="true" /> Project brief
          </p>
          <h1 id="project-name">{project.name}</h1>
        </div>
        <div className="actions">
          <Button variant="outline" className="project-edit" onClick={edit}>
            <Pencil size={16} aria-hidden="true" /> Edit project
          </Button>
          <ProjectMenu project={project} open={open} deleteOnly />
        </div>
      </header>
      <div className="detail-grid">
        <section className="detail-context" aria-labelledby="project-context">
          <h2 id="project-context">Research context</h2>
          {project.description ? (
            <p className="project-description">{project.description}</p>
          ) : (
            <div className="detail-empty">
              <p>
                Add the question you’re investigating and the context you’ll want when you return.
              </p>
              <Button size="sm" variant="outline" onClick={edit}>
                Add a description
              </Button>
            </div>
          )}
        </section>
        <aside className="detail-meta" aria-labelledby="project-metadata">
          <h2 id="project-metadata">Project history</h2>
          <dl>
            <div>
              <dt>Created</dt>
              <dd>
                <time dateTime={project.created_at}>{formatDate(project.created_at)}</time>
              </dd>
            </div>
            <div>
              <dt>Last saved</dt>
              <dd>
                <time dateTime={project.updated_at}>{formatDate(project.updated_at)}</time>
              </dd>
            </div>
          </dl>
        </aside>
      </div>
      <ResearchWorkspace key={project.id} projectId={project.id} owner={owner} />
      <Link className="arrow-link project-return" to="/projects" state={state}>
        <ArrowLeft size={16} aria-hidden="true" /> Back to project library
      </Link>
      {dialog}
    </article>
  )
}
