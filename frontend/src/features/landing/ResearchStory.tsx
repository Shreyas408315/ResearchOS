import { useRef } from 'react'
import { motion, useReducedMotion, useScroll, useTransform, type MotionValue } from 'motion/react'
import { traceKnot } from '../visualization/knot'

const nodes = [
  { label: 'Investigation', start: [300, 215], end: [302, 202], kind: 'project' },
  { label: 'Question', start: [281, 153], end: [139, 99], kind: 'question' },
  { label: 'Sources', start: [374, 186], end: [465, 109], kind: 'document' },
  { label: 'Field notes', start: [228, 251], end: [114, 275], kind: 'document' },
  { label: 'Observations', start: [347, 253], end: [488, 267], kind: 'document' },
  { label: 'Next steps', start: [294, 308], end: [315, 337], kind: 'document' },
] as const

type Node = (typeof nodes)[number]

function usePosition(progress: MotionValue<number>, point: Node, axis: 0 | 1) {
  return useTransform(progress, [0.1, 0.76], [point.start[axis], point.end[axis]])
}

function Connector({ node, progress }: { node: Node; progress: MotionValue<number> }) {
  const x1 = usePosition(progress, nodes[0], 0)
  const y1 = usePosition(progress, nodes[0], 1)
  const x2 = usePosition(progress, node, 0)
  const y2 = usePosition(progress, node, 1)
  const opacity = useTransform(progress, [0.09, 0.76], [0.2, 0.85])
  return <motion.line x1={x1} y1={y1} x2={x2} y2={y2} opacity={opacity} strokeDasharray="3 5" />
}

function ResearchNode({ node, progress }: { node: Node; progress: MotionValue<number> }) {
  const x = usePosition(progress, node, 0)
  const y = usePosition(progress, node, 1)
  const opacity = useTransform(progress, [0.05, 0.7], [0.22, 1])
  const labelOpacity = useTransform(progress, [0.5, 0.8], [0, 1])
  const center = node.kind === 'project'
  return (
    <motion.g
      style={{ x, y }}
      opacity={opacity}
      className={center ? 'network-project' : 'network-node'}
    >
      <circle r={center ? 24 : 14} />
      {node.kind === 'document' ? (
        <path d="M-4-6H2L5-3V6H-4ZM-2 0H3M-2 3H3" />
      ) : (
        <path d={center ? 'M-8-4H-1L1-1H8V6H-8Z' : 'M-4 0H4M0-4V4'} />
      )}
      <motion.text y={center ? 50 : 36} textAnchor="middle" opacity={labelOpacity}>
        {node.label}
      </motion.text>
    </motion.g>
  )
}

const traces = Array.from({ length: 7 }, (_, i) =>
  traceKnot({ p: 2, q: 3 }, i * 0.055, 118)
    .map(
      ([x, y, z], j) =>
        (j ? 'L' : 'M') + (300 + x * 105).toFixed(1) + ',' + (205 + y * 74 + z * 37).toFixed(1),
    )
    .join(' '),
)

export function ResearchStory() {
  const section = useRef<HTMLElement>(null)
  const reduced = useReducedMotion()
  const { scrollYProgress } = useScroll({ target: section, offset: ['start 0.9', 'end 0.54'] })
  const settled = useTransform(() => (reduced ? 1 : scrollYProgress.get()))
  const orbitOpacity = useTransform(settled, [0, 0.68, 1], [0.84, 0.28, 0.07])
  const orbitRotation = useTransform(settled, [0, 1], [-14, 32])
  return (
    <section id="features" ref={section} className="research-story research-bound">
      <div className="section-copy">
        <p className="research-kicker">From question to project</p>
        <h2>
          Find the shape
          <br />
          of your work.
        </h2>
        <p>
          Start with a question. Give it a project, capture what you’re investigating, and keep the
          next step in view.
        </p>
        <dl className="research-steps">
          <div>
            <dt>Define the investigation</dt>
            <dd>Give the project a name and write down what you want to learn.</dd>
          </div>
          <div>
            <dt>Keep context together</dt>
            <dd>Use the project description for sources, observations, and next steps.</dd>
          </div>
          <div>
            <dt>Find your way back</dt>
            <dd>Search the library or return to recently updated projects from your dashboard.</dd>
          </div>
        </dl>
      </div>
      <figure className="network-figure">
        <div className="network-grid">
          <svg
            viewBox="0 0 600 425"
            role="img"
            aria-label="Concept diagram. A mathematical curve resolves into an investigation connected to its question, sources, field notes, observations, and next steps."
            fill="none"
          >
            <motion.g
              className="network-traces"
              style={{ opacity: orbitOpacity, rotate: orbitRotation, transformOrigin: '50% 49%' }}
            >
              {traces.map((d) => (
                <path key={d} d={d} />
              ))}
            </motion.g>
            <g className="network-links">
              {nodes.slice(1).map((node) => (
                <Connector key={node.label} node={node} progress={settled} />
              ))}
            </g>
            {nodes.map((node) => (
              <ResearchNode key={node.label} node={node} progress={settled} />
            ))}
          </svg>
        </div>
        <figcaption>
          <span className="legend-mark" /> Concept diagram
          <span className="figure-caption-end">Project structure</span>
        </figcaption>
      </figure>
    </section>
  )
}
