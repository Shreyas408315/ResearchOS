import { useLayoutEffect, useRef } from 'react'
import { Canvas, useFrame, useThree } from '@react-three/fiber'
import { MathUtils, Shape, Vector2, type Group, type OrthographicCamera } from 'three'
import { useMotionValueEvent, type MotionValue } from 'motion/react'
import type { SceneColors } from './constellation'

type Point = [number, number, number]
type Props = {
  progress: MotionValue<number>
  yaw: MotionValue<number>
  colors: SceneColors
  visible: boolean
  reduced: boolean
  onReady: () => void
  onFailure: () => void
}

function segments(points: Point[], closed = false) {
  const vertices: number[] = []
  for (let i = 1; i < points.length; i++) vertices.push(...points[i - 1], ...points[i])
  if (closed) vertices.push(...points[points.length - 1], ...points[0])
  return new Float32Array(vertices)
}

const corners: Point[] = [
  [-1.06, -1.46, 0], [1.06, -1.46, 0], [1.06, 1.06, 0],
  [0.68, 1.46, 0], [-1.06, 1.46, 0],
]
const folioShape = new Shape(corners.map(([x, y]) => new Vector2(x, y)))
const folioEdge = segments(corners, true)
const folioDepth = { depth: 0.068, bevelEnabled: true, bevelThickness: 0.018, bevelSize: 0.022, bevelSegments: 1 }

function loop(radius: number, height: number, stretch = 1) {
  return segments(Array.from({ length: 72 }, (_, i): Point => {
    const angle = i * Math.PI / 36
    return [Math.cos(angle) * radius, height, Math.sin(angle) * radius * stretch]
  }), true)
}

const baseAxis = new Float32Array([-4.05, -1.8, 0, 4.05, -1.8, 0, 0, -1.8, -2.15, 0, -1.8, 2.15])
const outerTrack = loop(4.0, -1.8, 0.52)
const innerTrack = loop(3.18, -1.8, 0.52)
const seedTracks = [loop(0.78, 0, 0.78), loop(1.12, 0, 0.78)]
const archiveOffsets = [
  [-2.85, 0.14, -0.88],
  [2.12, 0.25, -0.64],
  [3.21, -0.24, -1.23],
] as const
const libraryRail = segments([[-3.5, -1.46, -1.1], [-2.8, -1.46, -0.55], [1.7, -1.46, -0.55], [3.8, -1.46, -1.4]])
const returnTrail = segments(Array.from({ length: 93 }, (_, i): Point => {
  const u = i / 92
  const angle = (1 - u) * Math.PI * 1.27
  const radius = 0.26 + (1 - u) * 3.65
  return [Math.cos(angle) * radius, -1.62 + u * 0.72, Math.sin(angle) * radius * 0.61]
}))

function writing(rows: readonly number[], y: number, tick: number) {
  const marks: number[] = []
  rows.forEach((width, index) => {
    const row = y - index * tick
    marks.push(-0.76, row, 0.013, -0.76 + width, row, 0.013)
  })
  return new Float32Array(marks)
}

const headerInk = writing([1.42, 0.92], 0.92, 0.19)
const bodyInk = writing([1.51, 1.24, 1.48, 0.96, 1.29], 0.24, 0.21)
const specimenInk = writing([0.34, 0.7], -0.92, 0.18)
const splitRule = writing([1.48], 0.46, 0)
const bind = segments([[0.64, 1.40, 0], [0.64, 1.02, 0], [1.01, 1.02, 0]])

function Trace({ data, color, opacity = 1 }: { data: Float32Array; color: string; opacity?: number }) {
  return (
    <lineSegments>
      <bufferGeometry>
        <bufferAttribute attach="attributes-position" args={[data, 3]} />
      </bufferGeometry>
      <lineBasicMaterial color={color} opacity={opacity} transparent depthWrite={false} toneMapped={false} />
    </lineSegments>
  )
}

function Folio({ colors, kind }: { colors: SceneColors; kind: 'project' | 'name' | 'description' | 'record' }) {
  const primary = kind === 'project'
  return (
    <>
      <mesh position-z={-0.09}>
        <extrudeGeometry args={[folioShape, folioDepth]} />
        <meshStandardMaterial color={primary ? colors.plate : colors.surface} emissive={colors.surface} emissiveIntensity={0.18} metalness={0.23} roughness={0.59} />
      </mesh>
      <group position-z={0.02}>
        <Trace data={folioEdge} color={primary ? colors.light : colors.trace} opacity={primary ? 0.92 : 0.60} />
        <Trace data={bind} color={colors.trace} opacity={0.65} />
        {kind !== 'description' && <Trace data={headerInk} color={colors.light} opacity={primary ? 0.92 : 0.67} />}
        {kind !== 'name' && <Trace data={bodyInk} color={colors.trace} opacity={primary ? 0.73 : 0.48} />}
        <Trace data={splitRule} color={colors.guide} opacity={0.60} />
        <Trace data={specimenInk} color={colors.trace} opacity={0.54} />
      </group>
    </>
  )
}

function resizeGroup(group: Group, strength: number) {
  group.visible = strength > 0.006
  group.scale.setScalar(Math.max(0.006, strength))
}

function FieldScene({ progress, yaw, colors, visible, reduced, onReady, onFailure }: Props) {
  const root = useRef<Group>(null!)
  const question = useRef<Group>(null!)
  const project = useRef<Group>(null!)
  const nameLayer = useRef<Group>(null!)
  const descriptionLayer = useRef<Group>(null!)
  const library = useRef<Group>(null!)
  const returning = useRef<Group>(null!)
  const stage = useRef(progress.get())
  const angle = useRef(yaw.get())
  const firstFrame = useRef(false)
  const readyFrame = useRef(0)
  const renderer = useThree((state) => state.gl)
  const camera = useThree((state) => state.camera) as OrthographicCamera
  const { width, height } = useThree((state) => state.size)
  const invalidate = useThree((state) => state.invalidate)
  const requestFrame = () => { if (visible) invalidate() }

  useMotionValueEvent(progress, 'change', requestFrame)
  useMotionValueEvent(yaw, 'change', requestFrame)

  useLayoutEffect(() => {
    camera.zoom = Math.min(width / 9.0, height / 5.8)
    camera.lookAt(0, -0.1, 0)
    camera.updateProjectionMatrix()
    invalidate()
  }, [camera, width, height, invalidate])

  useLayoutEffect(() => {
    if (visible) invalidate()
  }, [visible, reduced, invalidate])

  useLayoutEffect(() => {
    const element = renderer.domElement
    function contextLost(event: Event) {
      event.preventDefault()
      onFailure()
    }
    element.addEventListener('webglcontextlost', contextLost)
    return () => {
      element.removeEventListener('webglcontextlost', contextLost)
      cancelAnimationFrame(readyFrame.current)
    }
  }, [renderer, onFailure])

  useFrame((_, elapsed) => {
    const delta = Math.min(elapsed, 1 / 24)
    stage.current = reduced ? progress.get() : MathUtils.damp(stage.current, progress.get(), 13, delta)
    angle.current = reduced ? yaw.get() : MathUtils.damp(angle.current, yaw.get(), 15, delta)
    const t = stage.current
    const reveal = MathUtils.smoothstep(t, 0.25, 1.02)
    const context = MathUtils.smoothstep(t, 1.18, 2)
    const index = MathUtils.smoothstep(t, 2.22, 3)
    const back = MathUtils.smoothstep(t, 3.20, 4)
    root.current.rotation.y = angle.current + (reduced ? 0 : -0.12 + 0.13 * index)
    resizeGroup(question.current, (1 - reveal) * 1.28)
    resizeGroup(project.current, reveal * (1 - 0.24 * index + 0.29 * back))
    project.current.position.set(-0.6 * index * (1 - back), -0.28 * index * (1 - back), back * 0.65)
    resizeGroup(nameLayer.current, context * (1 - index * 0.99))
    nameLayer.current.position.set(-1.20 * context, 0.76 * context, -0.43)
    resizeGroup(descriptionLayer.current, context * (1 - index * 0.99))
    descriptionLayer.current.position.set(1.1 * context, -0.26 * context, -0.43)
    resizeGroup(library.current, index * (1 - back * 0.11))
    library.current.position.z = -0.42 * back
    resizeGroup(returning.current, back)

    if (!firstFrame.current) {
      firstFrame.current = true
      readyFrame.current = requestAnimationFrame(onReady)
    }
    const moving = Math.abs(progress.get() - t) > 0.001 || Math.abs(yaw.get() - angle.current) > 0.001
    if (visible && !reduced && moving) invalidate()
  })

  return (
    <>
      <ambientLight intensity={1.15} />
      <directionalLight position={[-3, 5, 5]} color={colors.light} intensity={2.25} />
      <directionalLight position={[4, 0, 2]} color={colors.trace} intensity={0.85} />
      <group ref={root}>
        <Trace data={baseAxis} color={colors.guide} opacity={0.38} />
        <Trace data={outerTrack} color={colors.guide} opacity={0.56} />
        <Trace data={innerTrack} color={colors.trace} opacity={0.26} />
        <group ref={question}>
          <mesh>
            <octahedronGeometry args={[0.32, 0]} />
            <meshStandardMaterial color={colors.trace} emissive={colors.trace} emissiveIntensity={0.75} roughness={0.55} />
          </mesh>
          <mesh scale={1.78}>
            <octahedronGeometry args={[0.32, 0]} />
            <meshBasicMaterial color={colors.light} opacity={0.55} wireframe transparent toneMapped={false} />
          </mesh>
          <Trace data={seedTracks[0]} color={colors.light} opacity={0.78} />
          <Trace data={seedTracks[1]} color={colors.guide} opacity={0.74} />
        </group>
        <group ref={nameLayer} rotation={[0, -0.14, -0.14]}><Folio colors={colors} kind="name" /></group>
        <group ref={descriptionLayer} rotation={[0, 0.15, 0.10]}><Folio colors={colors} kind="description" /></group>
        <group ref={library}>
          <Trace data={libraryRail} color={colors.trace} opacity={0.66} />
          {archiveOffsets.map(([x, y, z]) => (
            <group key={x} position={[x, y, z]} scale={x > 3 ? 0.56 : 0.67} rotation={[0, x < 0 ? 0.25 : -0.2, 0]}>
              <Folio colors={colors} kind="record" />
            </group>
          ))}
        </group>
        <group ref={project} rotation={[-0.06, -0.16, 0]}>
          <group position={[0.06, -0.07, -0.17]}><Folio colors={colors} kind="record" /></group>
          <Folio colors={colors} kind="project" />
        </group>
        <group ref={returning}>
          <Trace data={returnTrail} color={colors.light} />
          <mesh position={[0.26, -0.90, 0]}>
            <sphereGeometry args={[0.075, 12, 8]} />
            <meshBasicMaterial color={colors.light} toneMapped={false} />
          </mesh>
        </group>
      </group>
    </>
  )
}

export default function ConstellationScene(props: Props) {
  return (
    <Canvas
      orthographic
      frameloop={props.visible ? 'demand' : 'never'}
      dpr={[1, 1.5]}
      camera={{ position: [3.8, 2.7, 9], zoom: 55, near: 0.1, far: 30 }}
      gl={{ alpha: true, antialias: true, powerPreference: 'low-power' }}
    >
      <FieldScene {...props} />
    </Canvas>
  )
}
