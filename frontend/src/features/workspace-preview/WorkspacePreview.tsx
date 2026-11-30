import { useMemo, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { Tabs } from '@base-ui/react/tabs'
import {
  ArrowUpRight,
  CalendarDays,
  Folder,
  FolderOpen,
  Folders,
  LayoutDashboard,
} from 'lucide-react'
import { motion, useReducedMotion } from 'motion/react'
import { ProjectSearch } from '../../components/ProjectSearch'
import { Button } from '../../components/ui/button'
import ProjectChart from '../../components/ProjectChart'
import { formatDate } from '../../components/UI'
import { projectOverview } from '../../lib/projectOverview'
import { sampleInvestigation } from './samples'

const sampleContent = [
  sampleInvestigation,
  {
    id: 'canopy',
    name: 'Canopy temperature study',
    area: 'Fieldwork',
    created: 3,
    updated: 1,
    question: 'How much does tree cover cool a pedestrian route?',
    description:
      'Compare readings across shaded and exposed plots. Record sensor placement and revisit the results after peak afternoon heating.',
  },
  {
    id: 'citations',
    name: 'Citation networks',
    area: 'Literature',
    created: 1,
    updated: 1,
    question: 'Which papers link separate lines of inquiry?',
    description:
      'Review the references in a reading list. Record the papers that appear across disciplines and identify connections to follow up.',
  },
  {
    id: 'imaging',
    name: 'Microscopy methods',
    area: 'Literature',
    created: 1,
    updated: 1,
    question: 'Which imaging methods resolve boundaries most consistently?',
    description:
      'Summarize the sample preparation and settings used in published fluorescence imaging workflows.',
  },
] as const

function createSamples() {
  const today = new Date()
  const date = (days: number) =>
    new Date(today.getFullYear(), today.getMonth(), today.getDate() - days, 12).toISOString()
  return sampleContent.map((project) => ({
    ...project,
    created_at: date(project.created),
    updated_at: date(project.updated),
  }))
}

export function WorkspacePreview({ signedIn }: { signedIn: boolean }) {
  const [projects] = useState(createSamples)
  const [tab, setTab] = useState('projects')
  const [search, setSearch] = useState('')
  const [area, setArea] = useState('All projects')
  const [selected, setSelected] = useState<string>(projects[0].id)
  const reduced = useReducedMotion()
  const projectTab = useRef<HTMLButtonElement>(null)
  const detail = useRef<HTMLDivElement>(null)
  const overview = useMemo(() => projectOverview(projects), [projects])
  const term = search.trim().toLowerCase()
  const filtered = projects.filter(
    (item) =>
      (area === 'All projects' || area === item.area) &&
      (item.name + ' ' + item.description + ' ' + item.question).toLowerCase().includes(term),
  )
  const project = filtered.find((item) => item.id === selected) || filtered[0]
  function showProjects() {
    setTab('projects')
    projectTab.current?.focus()
  }

  function open(id: string) {
    setSearch('')
    setArea('All projects')
    setSelected(id)
    showProjects()
  }

  return (
    <section id="product" className="signature-product">
      <div className="research-bound">
        <div className="chapter-heading">
          <div>
            <p className="research-kicker">The coastal sediment atlas</p>
            <h2 id="sample-workspace-title" tabIndex={-1}>
              Open an investigation.
            </h2>
          </div>
          <p>
            Start with the coastal study. Read its brief, explore the library, then use Overview to
            return to recent work.
          </p>
        </div>
        <Tabs.Root value={tab} onValueChange={setTab} className="demo-shell signature-demo">
          <div className="demo-top">
            <span>
              <img src="/mark.svg" width="25" height="25" alt="" /> ResearchOS{' '}
              <span className="demo-slash">/</span> Workspace preview
            </span>
            <span className="demo-sample">
              <span />
              Sample data
            </span>
          </div>
          <Tabs.List
            activateOnFocus
            aria-label="Sample workspace views"
            className="signature-demo-tabs"
          >
            <Tabs.Tab value="projects" ref={projectTab}>
              <Folders size={17} aria-hidden="true" /> Projects
            </Tabs.Tab>
            <Tabs.Tab value="overview">
              <LayoutDashboard size={17} aria-hidden="true" /> Overview
            </Tabs.Tab>
          </Tabs.List>
          <Tabs.Panel value="projects" className="demo-tab-panel signature-library">
            <div className="signature-list">
              <div className="demo-library-heading">
                <h3>Project library</h3>
                <output>
                  {filtered.length} {filtered.length === 1 ? 'project' : 'projects'}
                </output>
              </div>
              <div className="demo-filters">
                <ProjectSearch value={search} onChange={setSearch} />
                <select
                  aria-label="Filter sample projects"
                  value={area}
                  onChange={(event) => setArea(event.target.value)}
                >
                  {['All projects', 'Fieldwork', 'Literature'].map((value) => (
                    <option key={value}>{value}</option>
                  ))}
                </select>
              </div>
              {project ? (
                <ul className="signature-rows">
                  {filtered.map((item) => (
                    <li key={item.id}>
                      <button
                        type="button"
                        aria-pressed={item.id === project.id}
                        onClick={() => {
                          setSelected(item.id)
                          if (matchMedia('(max-width: 720px)').matches) {
                            detail.current?.focus({ preventScroll: true })
                            detail.current?.scrollIntoView({ block: 'nearest' })
                          }
                        }}
                      >
                        <span className="project-symbol">
                          <Folder size={17} aria-hidden="true" />
                        </span>
                        <span className="row-label">
                          <strong>{item.name}</strong>
                          <small>{item.area}</small>
                        </span>
                        <time dateTime={item.updated_at}>{formatDate(item.updated_at)}</time>
                      </button>
                    </li>
                  ))}
                </ul>
              ) : (
                <div className="demo-empty signature-empty">
                  <FolderOpen size={22} aria-hidden="true" />
                  <p>No matching projects</p>
                  <Button
                    variant="outline"
                    size="sm"
                    onClick={() => {
                      setSearch('')
                      setArea('All projects')
                    }}
                  >
                    Clear filters
                  </Button>
                </div>
              )}
            </div>
            <div ref={detail} tabIndex={-1} className="signature-detail" aria-live="polite">
              {project ? (
                <motion.article
                  key={project.id}
                  initial={reduced ? false : { y: 4 }}
                  animate={{ y: 0 }}
                  transition={{ duration: 0.18 }}
                >
                  <span className="demo-detail-icon">
                    <FolderOpen size={23} aria-hidden="true" />
                  </span>
                  <p className="research-kicker">{project.area}</p>
                  <h3>{project.name}</h3>
                  <dl>
                    <div>
                      <dt>Research question</dt>
                      <dd>{project.question}</dd>
                    </div>
                    <div>
                      <dt>Project description</dt>
                      <dd>{project.description}</dd>
                    </div>
                  </dl>
                  <p className="demo-updated">
                    <CalendarDays size={16} aria-hidden="true" /> Updated{' '}
                    <time dateTime={project.updated_at}>{formatDate(project.updated_at)}</time>
                  </p>
                </motion.article>
              ) : (
                <p>Choose a project to see its details.</p>
              )}
            </div>
          </Tabs.Panel>
          <Tabs.Panel value="overview" className="demo-tab-panel signature-overview">
            <div className="signature-summary">
              <div className="signature-count">
                <Folders size={20} aria-hidden="true" />
                <p>Total sample projects</p>
                <strong>{overview.total}</strong>
              </div>
              <ProjectChart days={overview.days} />
            </div>
            <div className="signature-recents">
              <div className="demo-library-heading">
                <h3>Recent projects</h3>
                <button type="button" onClick={showProjects}>
                  Browse projects
                </button>
              </div>
              <ul>
                {overview.recent.map((item) => (
                  <li key={item.id}>
                    <button type="button" onClick={() => open(item.id)}>
                      <Folder size={17} aria-hidden="true" />
                      <span>{item.name}</span>
                      <time dateTime={item.updated_at}>{formatDate(item.updated_at)}</time>
                      <ArrowUpRight size={15} aria-hidden="true" />
                    </button>
                  </li>
                ))}
              </ul>
            </div>
          </Tabs.Panel>
        </Tabs.Root>
        <div className="demo-caption">
          <Link to={signedIn ? '/dashboard' : '/register'}>
            {signedIn ? 'Open your workspace' : 'Create your own workspace'}{' '}
            <ArrowUpRight size={15} aria-hidden="true" />
          </Link>
        </div>
      </div>
    </section>
  )
}
