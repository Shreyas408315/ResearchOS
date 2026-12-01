
import { useId } from 'react'
import type { FeaturedSampleId } from '../workspace-preview/samples'

type Placement = {
  x: number
  y: number
  scale: number
  rotation?: number
  part?: 'project' | 'name' | 'description'
  study?: FeaturedSampleId
}

const studyMarks = {
  coasts: 'M-51 15q27-24 50-7t50-3m-100 22q29-20 52-3t48-1m-100 15q29-17 52-3t48 0',
  canopy: 'M-49 6h25v31h-25zm36 0h25v31h-25zm36 0h25v31h-25zM-45 27h17m19-9h17m19 5h17',
  citations: 'm-44 21 24-11 23 23 25-23 18 11M-44 21l47 12 43-12m-66-11h48m-72 8 3 3-3 3-3-3zm24-11 3 3-3 3-3-3zM3 30l3 3-3 3-3-3zm25-23 3 3-3 3-3-3zm18 11 3 3-3 3-3-3z',
}

function Plate({ x, y, scale, rotation = 0, part, study }: Placement) {
  return (
    <g transform={`translate(${x} ${y}) rotate(${rotation}) scale(${scale})`}>
      <path className={part === 'project' ? 'projection-sheet projection-primary' : 'projection-sheet'}
        d="M-69-47h112l26 23v65l-6 6H-63l-6-6Z" />
      <path className="projection-bevel" d="M-67 43 64 43 70 37v7l-6 6H-62z" />
      <path className="projection-marks" d="M43-45v22h24m-124 16H51" />
      {part !== 'description' && <path className="projection-marks" d="M-38-30h70m-70 10h48" />}
      {part !== 'name' && <path className="projection-marks" d={study ? studyMarks[study] : 'M-52 4h92m-92 10h72m-72 10h54'} />}
      {part === 'project' && <path className="projection-seed" d="m-48-29 4 4-4 4-4-4z" />}
    </g>
  )
}

export function ConstellationProjection({
  stage,
  study,
  overview = false,
}: {
  stage: number
  study?: FeaturedSampleId
  overview?: boolean
}) {
  const gradient = useId()
  const library = stage >= 3
  return (
    <svg className="constellation-projection" viewBox="0 0 600 320" aria-hidden="true">
      <defs>
        <linearGradient id={gradient} x1="0%" x2="90%" y2="100%">
          <stop stopColor="var(--field-light)" stopOpacity=".86" />
          <stop offset="1" stopColor="var(--field-material)" stopOpacity=".32" />
        </linearGradient>
      </defs>
      <g className="projection-technical">
        <path d="M42 81V45h31m454 0h31v36M42 242v34h31m454 0h31v-34M300 37v15m0 218v14M35 160h14m502 0h14" />
        <path className="projection-axis" d="M300 53v214M50 160h500" />
      </g>
      <g className="projection-track">
        <ellipse cx="300" cy="219" rx="235" ry="55" transform="rotate(8 300 219)" />
        <ellipse cx="300" cy="219" rx="193" ry="40" transform="rotate(8 300 219)" />
        <path className="projection-axis" d="M73 183l449 68M107 253l410-80M151 264l359-71" />
      </g>
      {stage === 0 ? (
        <g className="projection-seed">
          <ellipse cx="300" cy="135" rx="107" ry="33" transform="rotate(15 300 135)" />
          <ellipse cx="300" cy="135" rx="86" ry="32" transform="rotate(-31 300 135)" />
          <polygon points="300,64 344,123 324,171 300,195 256,127" fill={`url(#${gradient})`} />
          <polyline points="300,64 309,132 300,195 283,118 300,64 344,123 309,132 256,127 283,118 344,123" />
          <path className="projection-marks" d="M310 92l45-39h48M288 165l-38 44h-39" />
        </g>
      ) : (
        <>
          {stage === 2 && (
            <>
              <path className="projection-marks" d="m190 103 91 34m50 24 87 33" />
              <Plate x={203} y={104} scale={0.82} rotation={-13} part="name" />
              <Plate x={403} y={186} scale={0.84} rotation={12} part="description" />
            </>
          )}
          {library && (
            <>
              <path className="projection-marks" d="m94 177 24-16 318 26 67 21" />
              <Plate x={overview ? 184 : 153} y={overview ? 101 : 117} scale={0.67} rotation={-8} study="coasts" />
              <Plate x={407} y={overview ? 94 : 131} scale={0.7} rotation={9} study="canopy" />
              <Plate x={465} y={overview ? 161 : 168} scale={0.55} rotation={14} study="citations" />
            </>
          )}
          <Plate x={stage === 3 ? 268 : 295} y={stage === 3 ? 151 : 142}
            scale={stage === 3 ? 1 : study ? 1.32 : 1.2}
            rotation={study === 'canopy' ? -9 : study === 'citations' ? 13 : 7}
            part="project" study={study} />
          {stage === 4 && <path className="projection-return" d="M109 198c-87 56 202 122 264 64 21-20-27-40-67-59" />}
        </>
      )}
    </svg>
  )
}
