import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { ArrowRight, Folder, FolderOpen, Plus } from 'lucide-react'
import { Button } from '../components/ui/button'
import { Onboarding } from '../components/Onboarding'
import { ProjectRows } from '../components/ProjectRows'
import ProjectChart from '../components/ProjectChart'
import { useProjectActions } from '../components/ProjectActions'
import {
  PageTitle,
  RetryButton,
  WorkspaceSkeleton,
  WorkspaceState,
} from '../components/WorkspaceUI'
import { useProjects } from '../lib/projects'
import { useSession } from '../lib/session'
import { readOnboarding, saveOnboarding } from '../lib/onboarding'
import { projectOverview } from '../lib/projectOverview'
import { formatDate } from '../components/UI'

function greeting() {
  const hour = new Date().getHours()
  if (hour < 12) return 'Good morning'
  if (hour < 18) return 'Good afternoon'
  return 'Good evening'
}

export default function Dashboard() {
  const user = useSession().user!
  const query = useProjects()
  const { open, dialog } = useProjectActions()
  const [step, setStep] = useState(() => readOnboarding(user.id))
  const hasProjects = Boolean(query.data?.length)
  useEffect(() => {
    if (hasProjects && step !== 'complete') {
      saveOnboarding(user.id, 'complete')
      setStep('complete')
    }
  }, [hasProjects, step, user.id])

  if (!query.isError && query.data?.length === 0 && step !== 'complete') {
    return <Onboarding owner={user.id} step={step} setStep={setStep} />
  }

  const create = (
    <Button data-create-project onClick={() => open({ kind: 'create' })}>
      <Plus size={18} aria-hidden="true" /> Create project
    </Button>
  )
  const summary = query.data ? projectOverview(query.data) : undefined
  const first = summary?.recent[0]
  return (
    <>
      <PageTitle
        title={greeting() + ', ' + user.full_name.trim().split(/\s+/)[0]}
        description="Pick up where you left off and see what’s changed in your workspace."
        actions={first || !query.isSuccess ? create : undefined}
      />
      {query.isPending ? (
        <WorkspaceSkeleton label="Loading dashboard…" />
      ) : query.isError ? (
        <section className="panel">
          <WorkspaceState
            title="Couldn’t load your dashboard"
            message={query.error.message}
            error
            action={<RetryButton retry={() => void query.refetch()} />}
          />
        </section>
      ) : !first || !summary ? (
        <section className="panel">
          <WorkspaceState
            title="Start with a question"
            message="Create a project to keep an investigation’s name and context in one place."
            icon={<FolderOpen size={22} />}
            action={create}
          />
        </section>
      ) : (
        <>
          <div className="dashboard-top">
            <section className="dashboard-resume field-theme" aria-labelledby="resume-heading">
              <h2 id="resume-heading">Continue your research</h2>
              <div className="resume-project">
                <span className="resume-icon">
                  <Folder size={20} aria-hidden="true" />
                </span>
                <div>
                  <h3>{first.name}</h3>
                  <p>
                    {first.description ||
                      'Add context to give this investigation a clear starting point.'}
                  </p>
                </div>
              </div>
              <div className="resume-footer">
                <Link to={'/projects/' + first.id} className="btn primary">
                  Open project <ArrowRight size={16} aria-hidden="true" />
                  <span className="sr-only">{first.name}</span>
                </Link>
                <time dateTime={first.updated_at}>Updated {formatDate(first.updated_at)}</time>
              </div>
            </section>
            <section className="panel dashboard-overview" aria-labelledby="overview-heading">
              <div className="panel-head">
                <h2 id="overview-heading">Workspace overview</h2>
                <Link className="arrow-link" to="/projects">
                  View projects <ArrowRight size={15} aria-hidden="true" />
                </Link>
              </div>
              <p className="project-total">
                <strong>{summary.total}</strong> {summary.total === 1 ? 'project' : 'projects'} in
                your library
              </p>
              <ProjectChart days={summary.days} />
            </section>
          </div>
          <div className={summary.recent.length > 1 ? 'dashboard-bottom' : undefined}>
            {summary.recent.length > 1 && (
              <section className="panel dashboard-list">
                <div className="panel-head">
                  <h2>Other recent projects</h2>
                </div>
                <ProjectRows projects={summary.recent.slice(1)} label="Other recent projects" />
              </section>
            )}
            <section className="panel activity-panel">
              <h2>Research activity</h2>
              <p>Latest saved change per project.</p>
              <ul className="research-activity">
                {summary.recent.slice(0, 3).map((project) => (
                  <li key={project.id}>
                    <span className="activity-dot" aria-hidden="true" />
                    <div>
                      <Link to={'/projects/' + project.id}>{project.name}</Link>
                      <p>
                        {Date.parse(project.created_at) === Date.parse(project.updated_at)
                          ? 'Created'
                          : 'Updated'}{' '}
                        <time dateTime={project.updated_at}>{formatDate(project.updated_at)}</time>
                      </p>
                    </div>
                  </li>
                ))}
              </ul>
            </section>
          </div>
        </>
      )}
      {dialog}
    </>
  )
}
