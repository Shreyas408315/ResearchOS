
import { useEffect, useLayoutEffect, useMemo, useRef } from 'react'
import { createRoot, extend, useFrame, useThree } from '@react-three/fiber'
import {
  AmbientLight,
  BufferAttribute,
  BufferGeometry,
  CubicBezierCurve3,
  DirectionalLight,
  ExtrudeGeometry,
  Group,
  LineBasicMaterial,
  LineSegments,
  MathUtils,
  Mesh,
  MeshBasicMaterial,
  MeshStandardMaterial,
  OctahedronGeometry,
  Shape,
  SphereGeometry,
  Vector2,
  Vector3,
  type OrthographicCamera,
} from 'three'
import { useMotionValueEvent, type MotionValue } from 'motion/react'
import { SceneBoundary } from './SceneBoundary'
import type { SceneColors } from './constellation'

extend({
  AmbientLight, BufferAttribute, BufferGeometry, DirectionalLight, Group, LineBasicMaterial,
  LineSegments, Mesh, MeshBasicMaterial, MeshStandardMaterial, OctahedronGeometry, SphereGeometry,
})

type Point = [number, number, number]
type SceneProps = {
  progress: MotionValue<number>
  yaw: MotionValue<number>
  colors: SceneColors
  running: MotionValue<boolean>
  reduced: MotionValue<boolean>
  onReady: () => void
  onFailure: () => void
}

function segments(points: Point[], closed = false) {
  const positions: number[] = []
  for (let i = 1; i < points.length; i++) positions.push(...points[i - 1], ...points[i])
  if (closed) positions.push(...points[points.length - 1], ...points[0])
  return new Float32Array(positions)
}

function loop(radius: number, height: number, stretch: number, tilt = 0) {
  return segments(Array.from({ length: 64 }, (_, i): Point => {
    const angle = i * Math.PI / 32
    const depth = Math.sin(angle) * radius * stretch
    return [Math.cos(angle) * radius, height + tilt * depth, depth]
  }), true)
}

const corners: Point[] = [
  [-1.26, -0.79, 0], [-1.14, -0.91, 0], [1.14, -0.91, 0], [1.26, -0.79, 0],
  [1.26, 0.56, 0], [0.91, 0.91, 0], [-1.14, 0.91, 0], [-1.26, 0.79, 0],
]
const profile = new Shape(corners.map(([x, y]) => new Vector2(x, y)))
const folioEdge = segments(corners, true)
const faceNotch = segments([[0.89, 0.86, 0], [0.89, 0.53, 0], [1.23, 0.53, 0]])
const stamp = segments([[0.82, -0.57, 0], [1.01, -0.57, 0], [1.01, -0.67, 0], [0.82, -0.67, 0]], true)
const baseAxis = segments([[-3.95, -1.26, 0], [3.95, -1.26, 0]])
const outerTrack = loop(4.05, -1.26, 0.49)
const innerTrack = loop(3.48, -1.26, 0.47)
const seedTrack = loop(1.36, 0, 0.75, 0.53)
const seedMeridian = loop(1.00, 0, 0.88, -0.62)

const archive = [
  { position: [-3, 0.04, -1.37], angle: 0.35, scale: 0.68 },
  { position: [2.30, 0.28, -0.83], angle: -0.21, scale: 0.73 },
  { position: [3.31, -0.19, -1.90], angle: -0.35, scale: 0.58 },
] satisfies { position: Point; angle: number; scale: number }[]
const indexRail = segments([[-3.8, -1.06, -1.79], [-2.8, -1.06, -1.21], [2.15, -1.06, -1.05], [3.85, -1.06, -1.94]])
const contextLinks = segments([[-1.45, 0.69, -0.38], [-0.75, 0.41, 0.08], [0.72, 0.22, 0.08], [1.48, -0.37, -0.37]])
const returnPath = new CubicBezierCurve3(
  new Vector3(-3.38, -1.09, -1.11),
  new Vector3(-3.9, -1.24, 1.9),
  new Vector3(2.37, -1.33, 2.7),
  new Vector3(0.15, -0.86, 0.69),
)
const returnTrace = segments(returnPath.getPoints(56).map(({ x, y, z }) => [x, y, z]))

function writing(rows: readonly number[], x: number, y: number, leading: number) {
  const marks: number[] = []
  rows.forEach((width, i) => {
    const row = y - i * leading
    marks.push(x, row, 0, x + width, row, 0)
  })
  return new Float32Array(marks)
}

const nameLines = writing([1.28, 0.85], -0.57, 0.53, 0.15)
const descriptionLines = writing([1.84, 1.36, 1.56, 0.96], -0.94, 0.05, 0.19)
const nameGuide = writing([1.86], -0.94, 0.26, 0)

function Trace({
  data, color, opacity = 1, geometry,
}: {
  data: Float32Array
  color: string
  opacity?: number
  geometry?: React.RefObject<BufferGeometry | null>
}) {
  return (
    <lineSegments>
      <bufferGeometry ref={geometry}>
        <bufferAttribute attach="attributes-position" args={[data, 3]} />
      </bufferGeometry>
      <lineBasicMaterial color={color} opacity={opacity} transparent depthWrite={false} toneMapped={false} />
    </lineSegments>
  )
}

function RecordPlate({
  geometry, colors, part,
}: {
  geometry: ExtrudeGeometry
  colors: SceneColors
  part: 'project' | 'name' | 'description' | 'library'
}) {
  const primary = part === 'project'
  return (
    <>
      <mesh geometry={geometry}>
        <meshStandardMaterial
          attach="material-0"
          color={primary ? colors.plate : colors.surface}
          roughness={primary ? 0.43 : 0.58}
          metalness={0.16}
        />
        <meshStandardMaterial attach="material-1" color={colors.guide} roughness={0.33} metalness={0.17} />
      </mesh>
      <group position-z={0.154}>
        <Trace data={folioEdge} color={colors.trace} opacity={primary ? 0.76 : 0.44} />
        <Trace data={faceNotch} color={colors.light} opacity={0.67} />
        {part !== 'description' && <Trace data={nameLines} color={colors.light} opacity={primary ? 0.94 : 0.73} />}
        {part !== 'name' && <Trace data={descriptionLines} color={colors.trace} opacity={primary ? 0.68 : 0.46} />}
        <Trace data={nameGuide} color={colors.light} opacity={0.36} />
        <Trace data={stamp} color={colors.trace} opacity={0.5} />
      </group>
    </>
  )
}

const revealAt = (progress: number, start: number, end: number) => MathUtils.smoothstep(progress, start, end)

function FieldScene({ progress, yaw, colors, running, reduced, onReady }: SceneProps) {
  const composition = useRef<Group>(null!)
  const seed = useRef<Group>(null!)
  const loops = useRef<Group>(null!)
  const project = useRef<Group>(null!)
  const plate = useRef<Group>(null!)
  const nameField = useRef<Group>(null!)
  const descriptionField = useRef<Group>(null!)
  const connectors = useRef<Group>(null!)
  const library = useRef<Group>(null!)
  const returning = useRef<Group>(null!)
  const returnGeometry = useRef<BufferGeometry>(null)
  const endpoint = useRef<Mesh>(null!)
  const level = useRef(progress.get())
  const angle = useRef(yaw.get())
  const firstFrame = useRef(false)
  const readyFrame = useRef(0)
  const camera = useThree((state) => state.camera) as OrthographicCamera
  const { height, width } = useThree((state) => state.size)
  const invalidate = useThree((state) => state.invalidate)
  const setFrameloop = useThree((state) => state.setFrameloop)
  const geometry = useMemo(() => new ExtrudeGeometry(profile, {
    depth: 0.12,
    bevelEnabled: true,
    bevelThickness: 0.033,
    bevelSize: 0.035,
    bevelSegments: 2,
    curveSegments: 1,
  }), [])

  const requestFrame = () => {
    if (running.get()) invalidate()
  }

  useMotionValueEvent(progress, 'change', requestFrame)
  useMotionValueEvent(yaw, 'change', requestFrame)
  useMotionValueEvent(reduced, 'change', requestFrame)
  useMotionValueEvent(running, 'change', (visible) => {
    setFrameloop(visible ? 'demand' : 'never')
    if (visible) invalidate()
  })

  useLayoutEffect(() => {
    camera.zoom = Math.min(width / (width < 560 ? 8.7 : 9.5), height / 4.05)
    camera.lookAt(0, 0.04, 0)
    camera.updateProjectionMatrix()
    invalidate()
  }, [camera, width, height, invalidate])

  useEffect(() => () => {
    geometry.dispose()
    cancelAnimationFrame(readyFrame.current)
  }, [geometry])

  useFrame((_, elapsed) => {
    const still = reduced.get()
    const delta = Math.min(elapsed, 1 / 30)
    const targetLevel = progress.get()
    const targetAngle = yaw.get()
    level.current = still ? targetLevel : MathUtils.damp(level.current, targetLevel, 22, delta)
    angle.current = still ? targetAngle : MathUtils.damp(angle.current, targetAngle, 19, delta)
    const t = level.current
    const form = revealAt(t, 0.06, 0.95)
    const unfold = revealAt(t, 1.05, 1.96)
    const shelve = revealAt(t, 2.02, 2.93)
    const resume = revealAt(t, 3.04, 3.96)
    const fieldSpread = unfold * (1 - shelve)

    composition.current.rotation.set(0, angle.current + 0.14 - 0.30 * form + 0.16 * shelve, 0)
    composition.current.position.y = 0.06 * (1 - form)
    composition.current.scale.setScalar(width < 560 ? 1 - 0.12 * shelve : 1)
    project.current.position.set(-0.57 * shelve * (1 - resume), 0.01 + 0.17 * resume, 0.52 * resume)
    project.current.scale.setScalar(1 - 0.20 * shelve + 0.31 * resume)
    project.current.rotation.set(-0.18 * (1 - form) + 0.02, 0.13 - shelve * 0.10, 0)
    plate.current.visible = form > 0.005
    plate.current.scale.set(0.28 + 0.72 * form, Math.max(0.008, form), 0.82 + 0.18 * form)

    seed.current.position.set(-0.83 * form, 0.61 * form, 0.25 * form)
    seed.current.scale.setScalar(1 - 0.82 * form)
    seed.current.rotation.set(0.22 * form, 0.38 + 0.42 * form, 0.13)
    loops.current.scale.setScalar(1 - 0.94 * form)
    loops.current.visible = form < 0.96

    nameField.current.visible = fieldSpread > 0.005
    nameField.current.position.set(-1.62 * fieldSpread, 0.71 * fieldSpread, -0.55 * fieldSpread)
    nameField.current.rotation.set(-0.14, -0.27 * fieldSpread, 0.16 * fieldSpread)
    nameField.current.scale.set(0.68, 0.34 + 0.21 * fieldSpread, 0.77)
    descriptionField.current.visible = fieldSpread > 0.005
    descriptionField.current.position.set(1.46 * fieldSpread, -0.48 * fieldSpread, -0.48 * fieldSpread)
    descriptionField.current.rotation.set(0.03, 0.22 * fieldSpread, -0.14 * fieldSpread)
    descriptionField.current.scale.set(0.72, 0.67, 0.72)
    connectors.current.visible = fieldSpread > 0.67

    library.current.visible = shelve > 0.005
    library.current.scale.set(0.25 + 0.75 * shelve, 0.45 + 0.55 * shelve, 0.12 + 0.88 * shelve)
    library.current.position.set(0, -0.68 * (1 - shelve), -0.39 * resume)
    returning.current.visible = resume > 0.006
    returnGeometry.current?.setDrawRange(0, 2 * Math.ceil(resume * returnTrace.length / 6))
    returnPath.getPoint(resume, endpoint.current.position)

    if (!firstFrame.current) {
      firstFrame.current = true
      readyFrame.current = requestAnimationFrame(onReady)
    }
    const moving = Math.abs(t - targetLevel) > 0.001 || Math.abs(angle.current - targetAngle) > 0.001
    if (!still && running.get() && moving) invalidate()
  })

  return (
    <>
      <ambientLight color={colors.light} intensity={0.55} />
      <directionalLight position={[-3, 4, 6]} color={colors.light} intensity={2.65} />
      <directionalLight position={[2, 3, -2]} color={colors.trace} intensity={2.4} />
      <directionalLight position={[4, -1, 2]} color={colors.plate} intensity={0.8} />
      <group ref={composition}>
        <Trace data={baseAxis} color={colors.guide} opacity={0.26} />
        <Trace data={outerTrack} color={colors.guide} opacity={0.50} />
        <Trace data={innerTrack} color={colors.trace} opacity={0.22} />
        <group ref={connectors}>
          <Trace data={contextLinks} color={colors.trace} opacity={0.71} />
        </group>
        <group ref={nameField}><RecordPlate geometry={geometry} colors={colors} part="name" /></group>
        <group ref={descriptionField}><RecordPlate geometry={geometry} colors={colors} part="description" /></group>
        <group ref={library}>
          <Trace data={indexRail} color={colors.trace} opacity={0.58} />
          {archive.map(({ position, angle: rotation, scale }) => (
            <group key={position[0]} position={position} rotation={[0.04, rotation, 0]} scale={scale}>
              <RecordPlate geometry={geometry} colors={colors} part="library" />
            </group>
          ))}
        </group>
        <group ref={project}>
          <group ref={plate}><RecordPlate geometry={geometry} colors={colors} part="project" /></group>
          <group ref={seed}>
            <mesh>
              <octahedronGeometry args={[0.57, 0]} />
              <meshStandardMaterial color={colors.plate} emissive={colors.trace} emissiveIntensity={0.42} roughness={0.38} />
            </mesh>
            <group ref={loops}>
              <mesh scale={1.28}>
                <octahedronGeometry args={[0.57, 0]} />
                <meshBasicMaterial color={colors.light} opacity={0.66} wireframe transparent toneMapped={false} />
              </mesh>
              <Trace data={seedTrack} color={colors.light} opacity={0.76} />
              <Trace data={seedMeridian} color={colors.trace} opacity={0.53} />
            </group>
          </group>
        </group>
        <group ref={returning}>
          <Trace data={returnTrace} color={colors.light} opacity={0.83} geometry={returnGeometry} />
          <mesh ref={endpoint}>
            <sphereGeometry args={[0.064, 12, 8]} />
            <meshBasicMaterial color={colors.light} toneMapped={false} />
          </mesh>
        </group>
      </group>
    </>
  )
}

export default function ConstellationScene(props: SceneProps) {
  const canvas = useRef<HTMLCanvasElement>(null)
  const { progress, yaw, colors, running, reduced, onReady, onFailure } = props

  useEffect(() => {
    const element = canvas.current
    const container = element?.parentElement
    if (!element || !container) return
    let active = true
    let surface: ReturnType<typeof createRoot<HTMLCanvasElement>> | undefined
    let resize: ResizeObserver | undefined
    const size = () => ({ width: container.clientWidth, height: container.clientHeight, top: 0, left: 0 })
    const dpr = (width: number) => Math.max(1, Math.min(devicePixelRatio, width < 560 ? 1.25 : 1.5))
    const loseContext = (event: Event) => {
      event.preventDefault()
      onFailure()
    }

    element.addEventListener('webglcontextlost', loseContext)
    queueMicrotask(async () => {
      if (!active) return
      try {
        const initial = size()
        surface = createRoot(element)
        await surface.configure({
          orthographic: true,
          frameloop: running.get() ? 'demand' : 'never',
          dpr: dpr(initial.width),
          size: initial,
          camera: { position: [3.05, 2.45, 9], near: 0.1, far: 24 },
          gl: { alpha: true, antialias: true, powerPreference: 'low-power' },
        })
        if (!active) return
        const store = surface.render(
          <SceneBoundary onFailure={onFailure}>
            <FieldScene
              progress={progress} yaw={yaw} colors={colors} running={running}
              reduced={reduced} onReady={onReady} onFailure={onFailure}
            />
          </SceneBoundary>,
        )
        resize = new ResizeObserver(() => {
          const { width, height } = size()
          if (!width || !height) return
          const state = store.getState()
          if (state.size.width !== width || state.size.height !== height) state.setSize(width, height)
          const ratio = dpr(width)
          if (state.viewport.dpr !== ratio) state.setDpr(ratio)
        })
        resize.observe(container)
      } catch {
        if (active) onFailure()
      }
    })
    return () => {
      active = false
      resize?.disconnect()
      element.removeEventListener('webglcontextlost', loseContext)
      surface?.unmount()
    }
  }, [progress, yaw, colors, running, reduced, onReady, onFailure])

  return <canvas ref={canvas} aria-hidden="true" />
}
