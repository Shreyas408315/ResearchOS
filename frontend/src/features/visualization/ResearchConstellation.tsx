import { ArrowDown, ArrowLeft, ArrowRight, ArrowUpRight, RotateCcw, RotateCw } from 'lucide-react'
import { ConstellationProjection } from './ConstellationProjection'
import { lastStage, stages } from './constellation'

export type RendererMode = 'loading' | 'ready' | 'projection'

export function ResearchConstellation({
  stage, pinned, mode, choose, rotate,
}: {
  stage: number
  pinned: boolean
  mode: RendererMode
  choose: (stage: number) => void
  rotate?: (direction: number) => void
}) {
  const active = stages[stage]
  return (
    <section id="instrument" className="constellation-chapter" data-pinned={pinned}
      data-stage={active.name} aria-labelledby="constellation-title" tabIndex={-1}>
      <div className="research-bound constellation-sticky">
        <div className="constellation-reading">
          <p className="research-kicker" id="constellation-title">Research Constellation</p>
          <div className="constellation-copy">
            <p className="constellation-index">Stage {stage + 1} of {stages.length} <span>·</span> {active.name}</p>
            <div aria-live={pinned ? 'off' : 'polite'} aria-atomic="true">
              <h2>{active.title}</h2>
              <p className={stage === 0 ? 'constellation-question' : undefined}>{active.description}</p>
            </div>
            {active.name === 'Return' ? (
              <a className="chapter-link constellation-evidence" href="#product">
                Open the sample workspace <ArrowUpRight size={15} aria-hidden="true" />
              </a>
            ) : <p className="constellation-evidence">{active.evidence}</p>}
          </div>
          <div className="constellation-controls">
            <fieldset className="constellation-stages">
              <legend className="sr-only">Story stages</legend>
              {stages.map(({ name }, index) => (
                <button key={name} type="button" aria-current={index === stage ? 'step' : undefined}
                  data-passed={index < stage} onClick={() => choose(index)}>
                  {name}
                </button>
              ))}
            </fieldset>
            <div className="constellation-actions">
              <button className="icon-btn" type="button" onClick={() => choose(stage - 1)}
                aria-label="Previous stage" aria-disabled={stage === 0}>
                <ArrowLeft size={17} aria-hidden="true" />
              </button>
              <button className="icon-btn" type="button" onClick={() => choose(stage + 1)}
                aria-label="Next stage" aria-disabled={stage === lastStage}>
                <ArrowRight size={17} aria-hidden="true" />
              </button>
              <a href="#features" className="chapter-link">Inspect the map <ArrowDown size={15} aria-hidden="true" /></a>
              {mode === 'ready' && rotate && (
                <fieldset className="constellation-camera">
                  <legend className="sr-only">Model view</legend>
                  <button type="button" className="icon-btn" onClick={() => rotate(-1)} aria-label="Rotate model left"><RotateCcw size={17} aria-hidden="true" /></button>
                  <button type="button" className="icon-btn" onClick={() => rotate(1)} aria-label="Rotate model right"><RotateCw size={17} aria-hidden="true" /></button>
                </fieldset>
              )}
            </div>
          </div>
          <figure className="constellation-inline specimen-field" aria-hidden="true">
            <ConstellationProjection stage={stage} />
          </figure>
        </div>
      </div>
    </section>
  )
}
