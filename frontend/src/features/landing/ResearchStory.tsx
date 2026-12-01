import { useState } from 'react'
import {
  ArrowUpRight, BookOpen, ClipboardList, FileText, Folder, History, Link2,
  ListChecks, ScanLine, Search, TextCursorInput, type LucideIcon,
} from 'lucide-react'
import { sampleInvestigation } from '../workspace-preview/samples'

type MapNode = { name: string; x: number; y: number; Icon: LucideIcon; detail: string; pose: number }

const fields: MapNode[] = [
  { name: 'Project', x: 50, y: 46, Icon: Folder, pose: 2, detail: 'The coastal sediment atlas is one project. Its name and description are saved together in the workspace.' },
  { name: 'Name', x: 22, y: 21, Icon: TextCursorInput, pose: 1.5, detail: 'The project name is “' + sampleInvestigation.name + '”. This is how it appears in the library and on the dashboard.' },
  { name: 'Description', x: 77, y: 21, Icon: FileText, pose: 2.18, detail: sampleInvestigation.description },
  { name: 'Library', x: 21, y: 73, Icon: BookOpen, pose: 3, detail: 'The library can search the project’s name and description. You can also filter by when it was updated.' },
  { name: 'Return', x: 78, y: 73, Icon: History, pose: 4, detail: 'The dashboard can take you back to the last project you opened in this browser. Saved updates also appear in recent activity.' },
]

const prompts: MapNode[] = [
  { name: 'Investigation', x: 50, y: 45, Icon: Folder, pose: 2, detail: 'Give the question a project of its own. The name and description stay together when you next open it.' },
  { name: 'Question', x: 50, y: 13, Icon: Search, pose: 0.3, detail: sampleInvestigation.question },
  { name: 'Sources', x: 15, y: 34, Icon: Link2, pose: 1.75, detail: 'Record a tide-station reference or report title in the project description so it is easy to find when you return.' },
  { name: 'Field notes', x: 85, y: 34, Icon: ClipboardList, pose: 1.9, detail: 'Use the description to note the transect, sampling date, and field conditions you want to remember.' },
  { name: 'Observations', x: 22, y: 75, Icon: ScanLine, pose: 2.1, detail: 'Summarize what you observed in plain language, such as where grain size differed between survey sites.' },
  { name: 'Next steps', x: 76, y: 75, Icon: ListChecks, pose: 2.25, detail: 'Write your next action in the description. For the coastal atlas, it might be comparing the survey results against the tide records.' },
]

export function ResearchStory({ onInspect }: { onInspect: (pose: number) => void }) {
  const [view, setView] = useState<'fields' | 'prompts'>('fields')
  const [selected, setSelected] = useState(0)
  const [inspected, setInspected] = useState<number | null>(null)
  const nodes = view === 'fields' ? fields : prompts
  const edges = nodes.slice(1).map<readonly [number, number]>((_, index) => [0, index + 1])
  if (view === 'fields') edges.push([3, 4])
  const active = inspected ?? selected
  const detail = nodes[selected]

  function changeView(next: 'fields' | 'prompts') {
    setView(next)
    setSelected(0)
    setInspected(null)
    onInspect(2)
  }

  return (
    <section id="features" className="signature-map research-bound" aria-labelledby="map-title" tabIndex={-1}>
      <div className="chapter-heading signature-reading">
        <p className="research-kicker">Research map</p>
        <h2 id="map-title">What stays with the work.</h2>
        <p>Trace what ResearchOS saves and the context you can write into a project.</p>
      </div>
      <div className="map-layout">
        <fieldset className="map-views">
          <legend className="sr-only">Map view</legend>
          <button type="button" aria-pressed={view === 'fields'} onClick={() => changeView('fields')}>Saved record</button>
          <button type="button" aria-pressed={view === 'prompts'} onClick={() => changeView('prompts')}>Research context</button>
        </fieldset>
        <div className="map-plot" role="group" aria-label="Research relationships" data-view={view}>
          <svg className="map-edges" viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true">
            <g className="map-orbits">
              <ellipse cx="50" cy="53" rx="46" ry="38" />
              <ellipse cx="50" cy="53" rx="39" ry="30" />
              <path d="M5 53H95M50 10V91" />
            </g>
            {edges.map(([a, b]) => (
              <line key={a + '-' + b} className={a === active || b === active ? 'map-edge-active' : 'map-edge-base'}
                x1={nodes[a].x} y1={nodes[a].y} x2={nodes[b].x} y2={nodes[b].y} />
            ))}
          </svg>
          {nodes.map(({ name, x, y, Icon }, index) => (
            <button key={name} type="button" className="map-node" style={{ left: x + '%', top: y + '%' }}
              aria-pressed={selected === index}
              aria-controls="map-description"
              data-hub={index === 0 || undefined}
              data-related={edges.some(([a, b]) => (a === active && b === index) || (b === active && a === index)) || undefined}
              onPointerEnter={(event) => { if (event.pointerType !== 'touch') setInspected(index) }}
              onPointerLeave={() => setInspected(null)}
              onFocus={() => setInspected(index)}
              onBlur={() => setInspected(null)}
              onClick={() => {
                setSelected(index)
                onInspect(nodes[index].pose)
              }}>
              <span className="map-node-icon"><Icon size={17} aria-hidden="true" /></span>
              <span>{name}</span>
            </button>
          ))}
        </div>
        <aside className="map-detail" aria-label="Selected relationship">
          <div id="map-description" aria-live="polite" aria-atomic="true">
            <h3>{detail.name}</h3>
            <p>{detail.detail}</p>
            {view === 'prompts' && <p className="map-prompt-note">These are writing prompts for the project description.</p>}
          </div>
          <a href="#product" className="chapter-link">
            Open the sample workspace <ArrowUpRight size={16} aria-hidden="true" />
          </a>
        </aside>
      </div>
    </section>
  )
}
