import { useState } from 'react'
import { ArrowUpRight, BookOpen, FileText, Folder, History, TextCursorInput } from 'lucide-react'
import { sampleInvestigation } from '../workspace-preview/samples'

const nodes = [
  { name: 'Project', x: 50, y: 46, Icon: Folder, detail: 'The coastal sediment atlas is one project. Its name and description are saved together in the workspace.' },
  { name: 'Name', x: 22, y: 22, Icon: TextCursorInput, detail: 'The project name is “' + sampleInvestigation.name + '”. This is how it appears in the library and on the dashboard.' },
  { name: 'Description', x: 76, y: 22, Icon: FileText, detail: sampleInvestigation.description },
  { name: 'Library', x: 21, y: 74, Icon: BookOpen, detail: 'The library can search the project’s name and description. You can also filter by when it was updated.' },
  { name: 'Return', x: 77, y: 74, Icon: History, detail: 'The dashboard can take you back to the last project you opened in this browser. Saved updates also appear in recent activity.' },
] as const

const edges = [[0, 1], [0, 2], [0, 3], [0, 4], [3, 4]] as const

export function ResearchStory() {
  const [selected, setSelected] = useState(0)
  const [inspected, setInspected] = useState<number | null>(null)
  const active = inspected ?? selected
  const detail = nodes[selected]

  return (
    <section id="features" className="signature-map research-bound" aria-labelledby="map-title">
      <div className="chapter-heading">
        <div>
          <p className="research-kicker">Research map</p>
          <h2 id="map-title">One project, connected to the way you work.</h2>
        </div>
        <p>Inspect the coastal atlas to see what is saved and how you’ll find it again.</p>
      </div>
      <div className="map-layout">
        {/* biome-ignore lint/a11y/useSemanticElements: A positioning container keeps the plot controls from being clipped by fieldset layout. */}
        <div className="map-plot" role="group" aria-label="Research relationships">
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
              data-related={edges.some(([a, b]) => (a === active && b === index) || (b === active && a === index)) || undefined}
              onPointerEnter={(event) => { if (event.pointerType !== 'touch') setInspected(index) }}
              onPointerLeave={() => setInspected(null)}
              onFocus={() => setInspected(index)}
              onBlur={() => setInspected(null)}
              onClick={() => setSelected(index)}>
              <span className="map-node-icon"><Icon size={17} aria-hidden="true" /></span>
              <span>{name}</span>
            </button>
          ))}
        </div>
        <aside className="map-detail" aria-label="Selected relationship">
          <div aria-live="polite" aria-atomic="true">
            <h3>{detail.name}</h3>
            <p>{detail.detail}</p>
          </div>
          <a href="#product" className="chapter-link">
            Open the sample workspace <ArrowUpRight size={16} aria-hidden="true" />
          </a>
        </aside>
      </div>
    </section>
  )
}
