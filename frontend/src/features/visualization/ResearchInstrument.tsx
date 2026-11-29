import {
  Component,
  lazy,
  Suspense,
  useCallback,
  useEffect,
  useRef,
  useState,
  type ReactNode,
} from 'react'
import {
  ScanLine,
  RotateCcw,
  Minus,
  Plus,
  ChevronLeft,
  ChevronRight,
  Box,
  Grid2X2,
} from 'lucide-react'
import { motion, useInView, useReducedMotion, type MotionValue } from 'motion/react'
import { KnotProjection, PlotGrid } from './KnotProjection'
import {
  coprime,
  defaultKnot,
  type CameraAction,
  type CameraCommand,
  type Perspective,
  type SurfaceMode,
} from './knot'

const KnotScene = lazy(() => import('./KnotScene'))
const cameraOptions = { angled: 'Isometric', front: 'Front', top: 'Top' }

class SceneBoundary extends Component<
  { children: ReactNode; onFailure: () => void },
  { failed: boolean }
> {
  state = { failed: false }
  static getDerivedStateFromError() {
    return { failed: true }
  }
  componentDidCatch() {
    this.props.onFailure()
  }
  render() {
    return this.state.failed ? null : this.props.children
  }
}

const tools = [
  { action: 'left', label: 'Rotate left', Icon: ChevronLeft },
  { action: 'right', label: 'Rotate right', Icon: ChevronRight },
  { action: 'farther', label: 'Zoom out', Icon: Minus },
  { action: 'closer', label: 'Zoom in', Icon: Plus },
  { action: 'reset', label: 'Reset camera', Icon: RotateCcw },
] as const

function CameraButtons({ execute }: { execute: (action: CameraAction) => void }) {
  return (
    <div role="group" aria-label="Camera controls" className="scope-camera">
      {tools.map(({ action, label, Icon }) => (
        <button
          key={action}
          type="button"
          onClick={() => execute(action)}
          aria-label={label}
          title={label}
        >
          <Icon size={17} aria-hidden="true" />
        </button>
      ))}
    </div>
  )
}

export type ScenePhase = 'loading' | 'ready' | 'projection'

export function ResearchInstrument({
  progression,
  onPhase,
}: {
  progression: MotionValue<number>
  onPhase: (phase: ScenePhase) => void
}) {
  const scope = useRef<HTMLDivElement>(null)
  const visible = useInView(scope)
  const near = useInView(scope, { once: true, margin: '100px' })
  const reduced = useReducedMotion() === true
  const [phase, setPhase] = useState<ScenePhase>('loading')
  const [colors, setColors] = useState<{ mesh: string; grid: string; highlight: string }>()
  const [parameters, update] = useState(defaultKnot)
  const [perspective, setPerspective] = useState<Perspective>('angled')
  const [mode, setMode] = useState<SurfaceMode>('solid')
  const [touchOrbit, setTouchOrbit] = useState(false)
  const [command, setCommand] = useState<CameraCommand>({ action: 'reset', revision: 0 })
  const [projection, setProjection] = useState({ angle: 0, zoom: 1 })
  const ready = useCallback(() => setPhase('ready'), [])
  const failed = useCallback(() => setPhase('projection'), [])

  useEffect(() => {
    onPhase(phase)
  }, [phase, onPhase])

  useEffect(() => {
    if (!near) return
    const probe = document.createElement('canvas').getContext('webgl2')
    if (!probe) {
      failed()
      return
    }
    probe.getExtension('WEBGL_lose_context')?.loseContext()
    const style = getComputedStyle(scope.current!)
    setColors({
      mesh: style.getPropertyValue('--field-material').trim(),
      grid: style.getPropertyValue('--field-accent').trim(),
      highlight: style.getPropertyValue('--field-light').trim(),
    })
  }, [failed, near])

  function execute(action: CameraAction) {
    setCommand((previous) => ({ action, revision: previous.revision + 1 }))
    if (action === 'reset') setPerspective('angled')
    setProjection((previous) => {
      if (action === 'reset') return { angle: 0, zoom: 1 }
      if (action === 'left' || action === 'right')
        return { ...previous, angle: previous.angle + (action === 'left' ? -0.3 : 0.3) }
      return {
        ...previous,
        zoom: Math.max(0.65, Math.min(1.28, previous.zoom * (action === 'closer' ? 1.12 : 0.89))),
      }
    })
  }

  return (
    <div className="instrument" ref={scope} data-renderer={phase}>
      <div className="scope-stage" data-touch-orbit={touchOrbit}>
        <div className="scope-meta">
          <ScanLine aria-hidden="true" size={15} />
          <span>Torus knot</span>
          <span className="scope-id">
            K({parameters.p}, {parameters.q})
          </span>
        </div>
        <PlotGrid />
        {phase !== 'ready' && (
          <div className={'scope-projection ' + (phase === 'loading' ? 'is-loading' : '')}>
            <KnotProjection
              parameters={parameters}
              perspective={perspective}
              mode={mode}
              {...projection}
            />
          </div>
        )}
        {colors && phase !== 'projection' && (
          <SceneBoundary onFailure={failed}>
            <Suspense fallback={null}>
              <motion.div
                className="scope-graphics"
                animate={{ opacity: phase === 'ready' ? 1 : 0 }}
                transition={{ duration: reduced ? 0 : 0.46 }}
                aria-hidden="true"
                onWheelCapture={(event) => {
                  if (!event.shiftKey) event.stopPropagation()
                }}
              >
                <KnotScene
                  parameters={parameters}
                  perspective={perspective}
                  mode={mode}
                  command={command}
                  progression={progression}
                  visible={visible}
                  reduced={reduced}
                  colors={colors}
                  onReady={ready}
                  onFailure={failed}
                />
              </motion.div>
            </Suspense>
          </SceneBoundary>
        )}
        {phase === 'loading' && (
          <div className="scope-loader" role="status">
            <img src="/mark.svg" width="28" height="28" alt="" /> Initializing 3D study…
          </div>
        )}
        <span className="scope-hint">
          {phase === 'projection' ? (
            '2D projection · WebGL unavailable'
          ) : phase === 'ready' ? (
            <span className="scope-mouse-hint">Drag to orbit · Shift + scroll to zoom</span>
          ) : (
            'Torus knot'
          )}
        </span>
        {phase === 'ready' && (
          <button
            type="button"
            className="scope-touch"
            aria-pressed={touchOrbit}
            onClick={() => setTouchOrbit((enabled) => !enabled)}
          >
            Touch orbit
          </button>
        )}
        <p className="sr-only" role="status">
          Torus knot with p {parameters.p} and q {parameters.q}.{' '}
          {phase === 'ready'
            ? 'Interactive 3D model.'
            : phase === 'projection'
              ? 'Alternate scientific projection.'
              : ''}{' '}
          {mode === 'solid' ? 'Solid' : 'Wireframe'} surface. {cameraOptions[perspective]} view.
        </p>
        <CameraButtons execute={execute} />
      </div>
      <div className="scope-control-strip">
        <div className="scope-mode" role="group" aria-label="Surface rendering">
          <button type="button" aria-pressed={mode === 'solid'} onClick={() => setMode('solid')}>
            <Box size={15} aria-hidden="true" /> Solid
          </button>
          <button type="button" aria-pressed={mode === 'wire'} onClick={() => setMode('wire')}>
            <Grid2X2 size={15} aria-hidden="true" /> Wireframe
          </button>
        </div>
        <label className="scope-select scope-view">
          <span>View</span>
          <select
            aria-label="Camera perspective"
            value={perspective}
            onChange={(event) => {
              setPerspective(event.target.value as Perspective)
              setProjection({ angle: 0, zoom: 1 })
            }}
          >
            {Object.entries(cameraOptions).map(([key, label]) => (
              <option key={key} value={key}>
                {label}
              </option>
            ))}
          </select>
        </label>
        <div className="scope-parameters">
          <label className="scope-select">
            <span>p</span>
            <select
              aria-label="Parameter p"
              value={parameters.p}
              onChange={(event) => update({ ...parameters, p: Number(event.target.value) })}
            >
              {[2, 3, 4, 5].map((p) => (
                <option key={p} value={p} disabled={!coprime(p, parameters.q)}>
                  {p}
                </option>
              ))}
            </select>
          </label>
          <label className="scope-select">
            <span>q</span>
            <select
              aria-label="Parameter q"
              value={parameters.q}
              onChange={(event) => update({ ...parameters, q: Number(event.target.value) })}
            >
              {[2, 3, 4, 5, 6, 7].map((q) => (
                <option key={q} value={q} disabled={!coprime(parameters.p, q)}>
                  {q}
                </option>
              ))}
            </select>
          </label>
        </div>
      </div>
    </div>
  )
}
