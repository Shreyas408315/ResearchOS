type Placement = { x: number; y: number; scale: number; opacity: number }

function Sheet({ x, y, scale, opacity }: Placement) {
  return (
    <g transform={`translate(${x} ${y}) scale(${scale})`} opacity={opacity}>
      <path className="projection-sheet" d="M-53-76H28L53-51V76H-53Z" />
      <path className="projection-marks" d="M-38-49H29m-67 11h45m-45 20h73m-73 19h65m-65 13h49m-49 13h69m-69 13h54" />
    </g>
  )
}

export function ConstellationProjection({ stage }: { stage: number }) {
  const library = stage >= 3
  return (
    <svg className="constellation-projection" viewBox="0 0 620 380" aria-hidden="true">
      <g className="projection-track">
        <ellipse cx="310" cy="265" rx="235" ry="68" />
        <ellipse cx="310" cy="265" rx="174" ry="48" />
        <path d="M78 265h464M310 195v136" />
      </g>
      {stage === 0 ? (
        <g className="projection-seed">
          <ellipse cx="310" cy="171" rx="66" ry="20" />
          <ellipse cx="310" cy="171" rx="91" ry="28" />
          <path d="m310 143 22 28-22 28-22-28z" />
        </g>
      ) : (
        <>
          {stage === 2 && <><Sheet x={236} y={127} scale={0.87} opacity={0.62} /><Sheet x={389} y={178} scale={0.87} opacity={0.75} /></>}
          {library && <><Sheet x={142} y={169} scale={0.7} opacity={0.57} /><Sheet x={422} y={155} scale={0.7} opacity={0.63} /><Sheet x={498} y={184} scale={0.6} opacity={0.46} /></>}
          <Sheet x={stage === 3 ? 275 : 310} y={stage === 3 ? 164 : 144} scale={stage === 3 ? 0.86 : 1.15} opacity={1} />
          {stage === 4 && <path className="projection-return" d="M524 271c-50 58-220 100-260 35-20-32 24-63 45-76" />}
        </>
      )}
    </svg>
  )
}
