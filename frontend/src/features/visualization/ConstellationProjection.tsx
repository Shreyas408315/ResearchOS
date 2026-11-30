
type Placement = {
  x: number
  y: number
  scale: number
  rotation?: number
  part?: 'project' | 'name' | 'description'
}

function Plate({ x, y, scale, rotation = 0, part }: Placement) {
  return (
    <g transform={`translate(${x} ${y}) rotate(${rotation}) scale(${scale})`}>
      <path className={part === 'project' ? 'projection-sheet projection-primary' : 'projection-sheet'}
        d="M-69-47h112l26 23v65l-6 6H-63l-6-6Z" />
      <path className="projection-marks" d="M43-45v22h24m-124 16H51" />
      {part !== 'description' && <path className="projection-marks" d="M-38-30h70m-70 10h48" />}
      {part !== 'name' && <path className="projection-marks" d="M-52 4h92m-92 10h72m-72 10h54" />}
      {part === 'project' && <path className="projection-seed" d="m-48-29 4 4-4 4-4-4z" />}
    </g>
  )
}

export function ConstellationProjection({ stage }: { stage: number }) {
  const library = stage >= 3
  return (
    <svg className="constellation-projection" viewBox="0 0 600 320" aria-hidden="true">
      <g className="projection-track">
        <ellipse cx="300" cy="222" rx="237" ry="63" transform="rotate(8 300 222)" />
        <ellipse cx="300" cy="222" rx="196" ry="49" transform="rotate(8 300 222)" />
        <path className="projection-axis" d="M66 191l468 65" />
      </g>
      {stage === 0 ? (
        <g className="projection-seed">
          <ellipse cx="300" cy="128" rx="83" ry="24" transform="rotate(13 300 128)" />
          <ellipse cx="300" cy="128" rx="62" ry="23" transform="rotate(-28 300 128)" />
          <path d="m300 87 29 41-29 42-28-42z" />
          <path d="M300 87v83m-28-42h57" />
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
              <Plate x={151} y={117} scale={0.67} rotation={-8} />
              <Plate x={410} y={131} scale={0.7} rotation={9} />
              <Plate x={474} y={164} scale={0.54} rotation={14} />
            </>
          )}
          <Plate x={stage === 3 ? 268 : 295} y={stage === 3 ? 151 : 142}
            scale={stage === 3 ? 0.91 : 1.14} rotation={7} part="project" />
          {stage === 4 && <path className="projection-return" d="M109 198c-87 56 202 122 264 64 21-20-27-40-67-59" />}
        </>
      )}
    </svg>
  )
}
