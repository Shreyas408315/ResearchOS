import { lazy, Suspense, useCallback, useEffect, useRef, useState } from 'react'
import { ArrowDown, ArrowLeft, ArrowRight, ArrowUpRight, RotateCcw, RotateCw } from 'lucide-react'
import { useInView, useMotionValue, useMotionValueEvent, useReducedMotion, useScroll } from 'motion/react'
import { ConstellationProjection } from './ConstellationProjection'
import { lastStage, stages, type SceneColors } from './constellation'
import { SceneBoundary } from './SceneBoundary'

const ConstellationScene = lazy(() => import('./ConstellationScene'))
const stickyTop = 70
const stickyViewport = '(min-height: 690px)'

export function ResearchConstellation() {
  const track = useRef<HTMLElement>(null)
  const viewport = useRef<HTMLElement>(null)
  const [canPin, setCanPin] = useState(() => matchMedia(stickyViewport).matches)
  const reduced = useReducedMotion() === true
  const pinned = canPin && !reduced
  const visible = useInView(viewport)
  const near = useInView(viewport, { once: true, margin: '120px' })
  const [mode, setMode] = useState<'loading' | 'ready' | 'projection'>('loading')
  const [colors, setColors] = useState<SceneColors>()
  const [stage, setStage] = useState(0)
  const story = useMotionValue(0)
  const yaw = useMotionValue(0)
  const running = useMotionValue(false)
  const reduceMotion = useMotionValue(reduced)
  const { scrollYProgress } = useScroll({ target: track, offset: ['start 70px', 'end end'] })
  const ready = useCallback(() => setMode('ready'), [])
  const failed = useCallback(() => setMode('projection'), [])

  useEffect(() => { running.set(visible) }, [running, visible])
  useEffect(() => { reduceMotion.set(reduced) }, [reduceMotion, reduced])

  const syncScroll = (progress: number) => {
    if (!pinned) return
    const value = Math.min(lastStage, Math.max(0, progress * lastStage))
    const previous = Math.round(story.get())
    story.set(value)
    const next = Math.round(value)
    if (previous !== next) setStage(next)
  }

  useMotionValueEvent(scrollYProgress, 'change', syncScroll)
  useEffect(() => {
    const preference = matchMedia(stickyViewport)
    const update = () => setCanPin(preference.matches)
    preference.addEventListener('change', update)
    return () => preference.removeEventListener('change', update)
  }, [])

  useEffect(() => {
    if (!near || !viewport.current) return
    if (!('WebGL2RenderingContext' in window)) {
      failed()
      return
    }
    const style = getComputedStyle(viewport.current)
    setColors({
      plate: style.getPropertyValue('--field-material').trim(),
      surface: style.getPropertyValue('--field-volume').trim(),
      trace: style.getPropertyValue('--field-accent').trim(),
      light: style.getPropertyValue('--field-light').trim(),
      guide: style.getPropertyValue('--field-control').trim(),
    })
  }, [near, failed])

  function choose(next: number) {
    if (next < 0 || next > lastStage) return
    if (pinned && track.current) {
      const bounds = track.current.getBoundingClientRect()
      const start = scrollY + bounds.top - stickyTop
      const length = bounds.height - document.documentElement.clientHeight + stickyTop
      window.scrollTo({ top: start + length * next / lastStage, behavior: 'smooth' })
    } else {
      story.set(next)
      setStage(next)
    }
  }

  function rotate(amount: number) {
    yaw.set(Math.max(-0.65, Math.min(0.65, yaw.get() + amount)))
  }

  const active = stages[stage]
  return (
    <section id="instrument" className="constellation-chapter" ref={track} data-pinned={pinned}
      data-stage={active.name} aria-labelledby="constellation-title">
      <div className="research-bound constellation-sticky">
        <figure className="constellation-viewport" ref={viewport} data-renderer={mode}>
          <figcaption className="research-kicker" id="constellation-title">Research Constellation</figcaption>
          <div className="constellation-image" aria-hidden="true">
            {mode !== 'ready' && <ConstellationProjection stage={stage} />}
            {colors && mode !== 'projection' && (
              <SceneBoundary onFailure={failed}>
                <Suspense fallback={null}>
                  <div className="constellation-canvas" data-ready={mode === 'ready'}>
                    <ConstellationScene
                      progress={story} yaw={yaw} colors={colors} running={running}
                      reduced={reduceMotion} onReady={ready} onFailure={failed}
                    />
                  </div>
                </Suspense>
              </SceneBoundary>
            )}
          </div>
          {active.name === 'Return' ? (
            <a className="constellation-evidence chapter-link" href="#product">
              Open the sample workspace <ArrowUpRight size={15} aria-hidden="true" />
            </a>
          ) : <p className="constellation-evidence">{active.evidence}</p>}
          {mode === 'projection' && <p className="constellation-renderer">2D projection</p>}
        </figure>
        <div className="constellation-copy" aria-live="polite" aria-atomic="true">
          <div>
            <p className="constellation-index">Stage {stage + 1} of {stages.length} <span>·</span> {active.name}</p>
            <h2>{active.title}</h2>
          </div>
          <p className={stage === 0 ? 'constellation-question' : undefined}>{active.description}</p>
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
            {mode === 'ready' && (
              <fieldset className="constellation-camera">
                <legend className="sr-only">Model view</legend>
                <button type="button" className="icon-btn" onClick={() => rotate(-0.28)} aria-label="Rotate model left"><RotateCcw size={17} aria-hidden="true" /></button>
                <button type="button" className="icon-btn" onClick={() => rotate(0.28)} aria-label="Rotate model right"><RotateCw size={17} aria-hidden="true" /></button>
              </fieldset>
            )}
          </div>
        </div>
      </div>
    </section>
  )
}
