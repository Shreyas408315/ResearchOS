import { useRef, useState } from 'react'
import { motion, useReducedMotion } from 'motion/react'
import {
  ArrowUpRight,
  ClipboardList,
  FileText,
  Folder,
  ListChecks,
  ScanSearch,
  Telescope,
} from 'lucide-react'

const nodes = [
  {
    id: 'investigation',
    name: 'Investigation',
    x: 50,
    y: 49,
    Icon: Folder,
    field: 'Project name',
    text: 'Give the investigation a name you can recognize at a glance. It becomes the anchor for the question, evidence, and next steps in its description.',
  },
  {
    id: 'question',
    name: 'Question',
    x: 24,
    y: 21,
    Icon: ScanSearch,
    field: 'Project description',
    text: 'Open the description with a question you can answer. The wording gives you a test for whether a source or observation belongs in this project.',
  },
  {
    id: 'sources',
    name: 'Sources',
    x: 76,
    y: 21,
    Icon: FileText,
    field: 'Project description',
    text: 'Record the links and references that support your inquiry. Capture enough context to know why each source is worth returning to.',
  },
  {
    id: 'notes',
    name: 'Field notes',
    x: 18,
    y: 65,
    Icon: ClipboardList,
    field: 'Project description',
    text: 'Give dated observations a place in the project description. Keep the original note beside the conditions that produced it.',
  },
  {
    id: 'observations',
    name: 'Observations',
    x: 81,
    y: 65,
    Icon: Telescope,
    field: 'Project description',
    text: 'Summarize the patterns you see in your notes and sources. Distinguish the finding from your interpretation so both remain easy to revisit.',
  },
  {
    id: 'next',
    name: 'Next steps',
    x: 50,
    y: 81,
    Icon: ListChecks,
    field: 'Project description · Last updated',
    text: 'Write the next action where you’ll find it. Saving an edit updates the project timestamp, helping it resurface in your recent work.',
  },
] as const

const edges = [
  [0, 1],
  [0, 2],
  [0, 3],
  [0, 4],
  [0, 5],
  [1, 2],
  [2, 4],
  [3, 4],
  [4, 5],
] as const

function neighbours(index: number): number[] {
  return edges.flatMap(([a, b]) => (a === index ? [b] : b === index ? [a] : []))
}

export function ResearchStory() {
  const [selected, setSelected] = useState(0)
  const [inspected, setInspected] = useState<number | null>(null)
  const reduced = useReducedMotion()
  const active = inspected ?? selected
  const related = neighbours(active)
  const detail = nodes[selected]
  const detailHeading = useRef<HTMLHeadingElement>(null)
  return (
    <section id="features" className="signature-map research-bound">
      <div className="chapter-heading">
        <div>
          <p className="research-kicker">Research map</p>
          <h2>Give the question some context.</h2>
        </div>
        <p>
          Select a point to see how a question, evidence, or next step fits into the same project
          brief.
        </p>
      </div>
      <div className="map-layout">
        {/* biome-ignore lint/a11y/useSemanticElements: The plot needs a plain positioning container because fieldset clips its absolutely positioned nodes. */}
        <div className="map-plot field-theme" role="group" aria-label="Research relationships">
          <div className="map-legend">
            <span className="map-marker" />
            Project relationships
          </div>
          <svg
            className="map-edges"
            viewBox="0 0 100 100"
            preserveAspectRatio="none"
            aria-hidden="true"
          >
            <g className="map-orbits">
              <ellipse cx="50" cy="49" rx="26" ry="40" />
              <ellipse cx="50" cy="49" rx="36" ry="26" />
              <path d="M3 49H97M50 10V93" />
            </g>
            {edges.map(([a, b]) => (
              <g key={a + '-' + b}>
                <line
                  className="map-edge-base"
                  x1={nodes[a].x}
                  y1={nodes[a].y}
                  x2={nodes[b].x}
                  y2={nodes[b].y}
                />
                {(a === active || b === active) && (
                  <motion.line
                    className="map-edge-active"
                    x1={nodes[a].x}
                    y1={nodes[a].y}
                    x2={nodes[b].x}
                    y2={nodes[b].y}
                    initial={reduced ? false : { pathLength: 0 }}
                    animate={{ pathLength: 1 }}
                    transition={{ duration: reduced ? 0 : 0.27, ease: 'easeOut' }}
                  />
                )}
              </g>
            ))}
          </svg>
          {nodes.map(({ id, name, x, y, Icon }, index) => (
            <button
              key={id}
              type="button"
              className="map-node"
              style={{ left: x + '%', top: y + '%' }}
              aria-pressed={selected === index}
              data-related={related.includes(index) || undefined}
              onPointerEnter={(event) => {
                if (event.pointerType !== 'touch') setInspected(index)
              }}
              onPointerLeave={() => setInspected(null)}
              onFocus={() => setInspected(index)}
              onBlur={() => setInspected(null)}
              onClick={() => setSelected(index)}
            >
              <span className="map-node-icon">
                <Icon size={17} aria-hidden="true" />
              </span>
              <span>{name}</span>
            </button>
          ))}
        </div>
        <aside className="map-detail" aria-label="Selected relationship">
          <div aria-live="polite" aria-atomic="true">
            <span className="map-detail-icon">
              <detail.Icon size={22} aria-hidden="true" />
            </span>
            <h3 ref={detailHeading} tabIndex={-1}>
              {detail.name}
            </h3>
            <p>{detail.text}</p>
            <dl>
              <dt>Where it lives</dt>
              <dd>{detail.field}</dd>
            </dl>
          </div>
          <div className="map-related">
            <p>Related points</p>
            <div>
              {neighbours(selected).map((index) => (
                <button
                  type="button"
                  key={nodes[index].id}
                  onClick={() => {
                    setSelected(index)
                    detailHeading.current?.focus({ preventScroll: true })
                  }}
                >
                  {nodes[index].name}
                </button>
              ))}
            </div>
          </div>
          <a href="#product" className="chapter-link">
            Open the sample workspace <ArrowUpRight size={15} aria-hidden="true" />
          </a>
        </aside>
      </div>
      <p className="map-caption">Concept map for a single project</p>
    </section>
  )
}
