import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { ArrowRight, Folder, Plus, ScanSearch } from 'lucide-react'
import { Button } from '../components/ui/button'
import { Onboarding } from '../components/Onboarding'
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
import { readRecentWorkspace } from '../lib/recentWorkspace'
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
  const [lastOpened] = useState(() => readRecentWorkspace(user.id))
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
  const opened = query.data?.find((project) => project.id === lastOpened)
  const resume = opened ?? summary?.recent[0]
  return (
    <>
      <PageTitle
        title={greeting() + ', ' + user.full_name.trim().split(/\s+/)[0]}
        description={
          resume ? 'Return to an investigation or see what was saved recently.' : undefined
        }
        actions={resume || !query.isSuccess ? create : undefined}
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
      ) : !resume || !summary ? (
        <section className="panel dashboard-empty">
          <WorkspaceState
            title="Start with a question"
            icon={<ScanSearch size={23} />}
            message="Keep an investigation’s question, context, and next step together in a project."
            action={create}
          />
        </section>
      ) : (
        <div className="dashboard-columns">
          <section className="dashboard-resume" aria-labelledby="resume-heading">
            <h2 id="resume-heading">Continue your research</h2>
            <div className="resume-project">
              <span className="resume-icon">
                <Folder size={22} aria-hidden="true" />
              </span>
              <div>
                <p className="resume-source">{opened ? 'Last opened' : 'Most recently saved'}</p>
                <h3>{resume.name}</h3>
                <p className="resume-description">
                  {resume.description ||
                    'Add a brief so you can pick up this investigation with the context you need.'}
                </p>
              </div>
            </div>
            <div className="resume-footer">
              <Link to={'/projects/' + resume.id} className="btn primary">
                Open project <ArrowRight size={16} aria-hidden="true" />
                <span className="sr-only">{resume.name}</span>
              </Link>
              <time dateTime={resume.updated_at}>Saved {formatDate(resume.updated_at)}</time>
            </div>
          </section>
          <aside className="dashboard-overview" aria-labelledby="overview-heading">
            <h2 id="overview-heading">Workspace overview</h2>
            <p className="project-total">
              <strong>{summary.total}</strong> {summary.total === 1 ? 'project' : 'projects'}
            </p>
            <ProjectChart days={summary.days} />
            <Link className="arrow-link" to="/projects">
              View projects <ArrowRight size={15} aria-hidden="true" />
            </Link>
          </aside>
          <section className="dashboard-journal">
            <div className="panel-head">
              <h2>Research activity</h2>
            </div>
            <p>Latest saved change for each recent project.</p>
            <ul className="research-activity">
              {summary.recent.map((project) => (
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
      )}
      {dialog}
    </>
  )
}
