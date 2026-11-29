import { useMemo } from 'react'
import { traceKnot, type KnotParameters, type Perspective, type SurfaceMode } from './knot'

export function KnotProjection({
  parameters,
  perspective = 'angled',
  mode = 'solid',
  angle = 0,
  zoom = 1,
}: {
  parameters: KnotParameters
  perspective?: Perspective
  mode?: SurfaceMode
  angle?: number
  zoom?: number
}) {
  const paths = useMemo(() => {
    const tilt = { angled: 0.7, front: 0.2, top: 1.05 }[perspective]
    return Array.from({ length: 11 }, (_, line) => {
      const offset = (line - 5) * 0.018
      return traceKnot(parameters, angle + offset)
        .map(
          ([x, y, z], index) =>
            (index ? 'L' : 'M') +
            (360 + (x + offset * 2) * 147 * zoom).toFixed(1) +
            ',' +
            (220 + (y * Math.cos(tilt) + z * Math.sin(tilt) + offset) * 150 * zoom).toFixed(1),
        )
        .join(' ')
    })
  }, [parameters, perspective, angle, zoom])

  return (
    <svg className="knot-projection" viewBox="0 0 720 440" aria-hidden="true" fill="none">
      {mode === 'solid' && (
        <path d={paths[5]} stroke="var(--field-volume)" strokeWidth="24" opacity=".65" />
      )}
      {paths.map((d, i) => (
        <path
          key={i}
          d={d}
          stroke="var(--field-accent)"
          strokeWidth={i === 5 ? 1.5 : 0.65}
          opacity={i === 5 ? 0.82 : 0.27 + i * 0.025}
        />
      ))}
    </svg>
  )
}

export function PlotGrid() {
  return (
    <svg className="plot-grid" viewBox="0 0 720 520" aria-hidden="true" fill="none">
      <g transform="translate(362 258) rotate(-22)" stroke="currentColor">
        <ellipse rx="312" ry="113" />
        <ellipse rx="295" ry="105" strokeDasharray="2 7" />
        <ellipse rx="241" ry="87" />
        <ellipse rx="171" ry="62" strokeDasharray="2 6" />
        <path d="M-329 0H329M0-142V142" strokeDasharray="4 7" />
        <circle cx="267" cy="-59" r="3" fill="currentColor" />
        <circle cx="-224" cy="78" r="3" fill="currentColor" />
      </g>
      <g transform="translate(68 426)" stroke="currentColor">
        <path d="M0 0V-51M0 0l43 15M0 0l25-26" />
        <circle r="2.5" fill="currentColor" />
      </g>
      <g className="plot-axis-labels" fill="currentColor">
        <text x="63" y="367">
          Z
        </text>
        <text x="117" y="448">
          X
        </text>
        <text x="98" y="397">
          Y
        </text>
      </g>
    </svg>
  )
}
