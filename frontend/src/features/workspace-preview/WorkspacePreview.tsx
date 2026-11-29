import { useState } from 'react'
import { Link } from 'react-router-dom'
import { Tabs } from '@base-ui/react/tabs'
import {
  Folder,
  FolderOpen,
  LayoutDashboard,
  Folders,
  CalendarDays,
  BookOpenText,
} from 'lucide-react'
import { motion, useReducedMotion } from 'motion/react'
import { ProjectSearch } from '../../components/ProjectSearch'
import { Button } from '../../components/ui/button'

const samples = [
  {
    id: 'coasts',
    name: 'Coastal sediment atlas',
    area: 'Fieldwork',
    date: '12 Nov 2026',
    summary: 'How does grain size vary along a coastline after seasonal storms?',
    description:
      'Catalog sediment samples from three transects. Compare grain size, mineral composition, and deposition patterns against local tide records.',
  },
  {
    id: 'canopy',
    name: 'Canopy temperature study',
    area: 'Fieldwork',
    date: '08 Nov 2026',
    summary: 'How much does tree cover cool a pedestrian route?',
    description:
      'Compare temperature readings across shaded and exposed plots. Record sensor placement and revisit measurements after afternoon peak heating.',
  },
  {
    id: 'citations',
    name: 'Citation networks',
    area: 'Literature',
    date: '02 Nov 2026',
    summary: 'Which papers link otherwise separate lines of inquiry?',
    description:
      'Review the references in a reading list and identify recurring source papers. Record possible connections to follow up in the next review.',
  },
  {
    id: 'imaging',
    name: 'Microscopy methods',
    area: 'Literature',
    date: '28 Oct 2026',
    summary: 'Which imaging methods resolve boundaries most consistently?',
    description:
      'Summarize the sample preparation and settings used in published fluorescence imaging workflows.',
  },
] as const

export function WorkspacePreview({ signedIn }: { signedIn: boolean }) {
  const [tab, setTab] = useState('projects')
  const [search, setSearch] = useState('')
  const [area, setArea] = useState('All projects')
  const [selected, setSelected] = useState<string>(samples[0].id)
  const reduced = useReducedMotion()
  const term = search.trim().toLowerCase()
  const filtered = samples.filter(
    (project) =>
      (area === 'All projects' || area === project.area) &&
      (project.name + ' ' + project.description + ' ' + project.summary)
        .toLowerCase()
        .includes(term),
  )
  const active = filtered.find((project) => project.id === selected) || filtered[0]

  return (
    <section id="product" className="research-preview">
      <div className="research-bound">
        <div className="preview-intro">
          <div>
            <p className="research-kicker">Product overview</p>
            <h2>Open a research project.</h2>
          </div>
          <p>
            Try the project library. Find a sample project, select it, and see how its research
            context stays within reach.
          </p>
        </div>
        <div className="demo-shell">
          <div className="demo-top">
            <span>
              <img src="/mark.svg" width="24" height="24" alt="" /> ResearchOS{' '}
              <span className="demo-slash">/</span> Workspace preview
            </span>
            <span className="demo-sample">
              <span />
              Sample data
            </span>
          </div>
          <Tabs.Root
            orientation="horizontal"
            value={tab}
            onValueChange={setTab}
            className="demo-workspace"
          >
            <div className="demo-sidebar">
              <Tabs.List aria-label="Sample workspace views" className="demo-tabs" activateOnFocus>
                <Tabs.Tab value="overview">
                  <LayoutDashboard size={16} aria-hidden="true" /> Overview
                </Tabs.Tab>
                <Tabs.Tab value="projects">
                  <Folders size={16} aria-hidden="true" /> Projects
                </Tabs.Tab>
              </Tabs.List>
            </div>
            <Tabs.Panel value="projects" className="demo-tab-panel demo-library">
              <div className="demo-list-pane">
                <div className="demo-library-heading">
                  <h3>Projects</h3>
                  <span role="status">
                    {filtered.length} {filtered.length === 1 ? 'project' : 'projects'}
                  </span>
                </div>
                <div className="demo-filters">
                  <ProjectSearch value={search} onChange={setSearch} />
                  <select
                    aria-label="Filter sample projects"
                    value={area}
                    onChange={(e) => setArea(e.target.value)}
                  >
                    {['All projects', 'Fieldwork', 'Literature'].map((value) => (
                      <option key={value}>{value}</option>
                    ))}
                  </select>
                </div>
                {active ? (
                  <ul className="demo-projects">
                    {filtered.map((project) => (
                      <li key={project.id}>
                        <button
                          aria-pressed={active.id === project.id}
                          onClick={() => setSelected(project.id)}
                        >
                          <span className="project-symbol">
                            <Folder size={17} aria-hidden="true" />
                          </span>
                          <span>
                            <strong>{project.name}</strong>
                            <small>{project.area}</small>
                          </span>
                        </button>
                      </li>
                    ))}
                  </ul>
                ) : (
                  <div className="demo-empty">
                    <FolderOpen size={23} aria-hidden="true" />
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
              <div className="demo-detail" aria-live="polite">
                {active ? (
                  <motion.article
                    key={active.id}
                  initial={reduced ? false : { y: 5 }}
                  animate={{ y: 0 }}
                    transition={{ duration: 0.18 }}
                  >
                    <span className="demo-detail-icon">
                      <FolderOpen size={22} aria-hidden="true" />
                    </span>
                    <p className="research-kicker">{active.area}</p>
                    <h3>{active.name}</h3>
                    <p className="demo-question">{active.summary}</p>
                    <p>{active.description}</p>
                    <p className="demo-updated">
                      <CalendarDays size={15} aria-hidden="true" /> Updated {active.date}
                    </p>
                  </motion.article>
                ) : (
                  <p>Clear the filters or try another search to see a project.</p>
                )}
              </div>
            </Tabs.Panel>
            <Tabs.Panel value="overview" className="demo-tab-panel demo-overview">
              <BookOpenText size={23} aria-hidden="true" />
              <h3>Workspace overview</h3>
              <p>{samples.length} sample projects across fieldwork and literature.</p>
              <Button variant="outline" onClick={() => setTab('projects')}>
                Browse projects
              </Button>
            </Tabs.Panel>
          </Tabs.Root>
        </div>
        <a className="sr-only" href="#start">
          Skip to workspace sign-up
        </a>
        <div className="demo-caption">
          <Link to={signedIn ? '/dashboard' : '/register'}>
            {signedIn ? 'Open your workspace' : 'Create your own workspace'}
          </Link>
        </div>
      </div>
    </section>
  )
}
