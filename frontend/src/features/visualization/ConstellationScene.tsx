
import { useEffect, useLayoutEffect, useMemo, useRef } from 'react'
import { createRoot, extend, useFrame, useThree } from '@react-three/fiber'
import {
  AmbientLight,
  BoxGeometry,
  BufferAttribute,
  BufferGeometry,
  Color,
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
  IcosahedronGeometry,
  Path,
  Shape,
  SphereGeometry,
  Vector2,
  Vector3,
  type OrthographicCamera,
} from 'three'
import { useMotionValueEvent, type MotionValue } from 'motion/react'
import { SceneBoundary } from './SceneBoundary'
import type { FeaturedSampleId } from '../workspace-preview/samples'
import type { SceneColors, ScenePose } from './constellation'

extend({
  AmbientLight, BoxGeometry, BufferAttribute, BufferGeometry, DirectionalLight, Group, LineBasicMaterial,
  LineSegments, Mesh, MeshBasicMaterial, MeshStandardMaterial, IcosahedronGeometry, SphereGeometry,
})

type Point = [number, number, number]
type SceneProps = {
  progress: MotionValue<number>
  pose: MotionValue<ScenePose>
  yaw: MotionValue<number>
  colors: SceneColors
  running: MotionValue<boolean>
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
  [-1.34, -0.56, 0], [-1.02, -0.88, 0], [0.83, -0.88, 0], [1.34, -0.37, 0],
  [1.34, 0.55, 0], [1.02, 0.88, 0], [-0.93, 0.88, 0], [-1.34, 0.47, 0],
]
const profile = new Shape(corners.map(([x, y]) => new Vector2(x, y)))
const frameProfile = profile.clone()
frameProfile.holes.push(new Path(corners.map(([x, y]) => new Vector2(x * 0.89, y * 0.83)).reverse()))
const faceNotch = segments([[-1.11, -0.38, 0], [-1.11, 0.30, 0], [-0.83, 0.59, 0], [0.87, 0.59, 0]])
const jaws: Point[] = [
  [0.46, 0.75, 0], [0.20, 1.01, 0], [-0.40, 1.01, 0], [-0.82, 0.59, 0],
  [-0.82, -0.48, 0], [-0.40, -0.90, 0], [0.28, -0.90, 0], [0.79, -0.39, 0],
  [0.79, 0.15, 0], [0.61, 0.15, 0], [0.61, -0.32, 0], [0.20, -0.72, 0],
  [-0.31, -0.72, 0], [-0.64, -0.38, 0], [-0.64, 0.50, 0], [-0.33, 0.82, 0],
  [0.13, 0.82, 0], [0.30, 0.65, 0],
]
const aperture = new Shape(jaws.map(([x, y]) => new Vector2(x, y)))
const machinedEdge = segments(jaws.slice(0, 9).map(([x, y]) => [x * 0.94, y * 0.95, 0.298]))
const stamp = segments([[0.82, -0.57, 0], [1.01, -0.57, 0], [1.01, -0.67, 0], [0.82, -0.67, 0]], true)
const outerTrack = loop(4.05, -1.26, 0.49)
const innerTrack = loop(3.48, -1.26, 0.47)
const seedTrack = loop(1.17, 0.06, 0.80, 0.74)
const calibration = new Float32Array(Array.from({ length: 32 }, (_, index) => {
  const angle = index * Math.PI / 16
  const length = index % 4 === 0 ? 0.16 : 0.075
  const outer = 4.05
  return [
    Math.cos(angle) * outer, -1.26, Math.sin(angle) * outer * 0.49,
    Math.cos(angle) * (outer - length), -1.26, Math.sin(angle) * (outer - length) * 0.49,
  ]
}).flat())
const outerDatum = new Float32Array([...outerTrack, ...calibration])

const archive = [
  { id: 'coasts', position: [-3, 0.10, -1.33], angle: 0.35, scale: 0.67 },
  { id: 'canopy', position: [1.72, 0.63, -1.34], angle: -0.21, scale: 0.69 },
  { id: 'citations', position: [3.05, -0.21, -0.63], angle: -0.35, scale: 0.58 },
] satisfies { id: FeaturedSampleId; position: Point; angle: number; scale: number }[]
const indexRail = segments([[-3.8, -1.06, -1.79], [-2.8, -1.06, -1.21], [2.15, -1.06, -1.05], [3.85, -1.06, -1.94]])
const contextLinks = new Float32Array([
  ...segments([[-2.05, 0.43, -0.82], [-1.57, 0.43, -0.58], [-1.12, 0.25, 0.02]]),
  ...segments([[1.10, -0.23, 0.01], [1.58, -0.53, -0.59], [2.10, -0.53, -0.96]]),
])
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

function cutaway(outline: Shape, depth: number, bevel: number) {
  return new ExtrudeGeometry(outline, {
    depth, bevelEnabled: true, bevelThickness: bevel, bevelSize: bevel, bevelSegments: 2, curveSegments: 1,
  })
}

const reliefs: Record<FeaturedSampleId, readonly [position: Point, size: Point, angle: number][]> = {
  coasts: [
    [[-0.30, -0.22, 0.191], [1.25, 0.11, 0.09], -0.14],
    [[0.05, -0.39, 0.215], [1.52, 0.10, 0.14], 0.11],
    [[0.26, -0.57, 0.247], [1.22, 0.09, 0.20], 0.19],
  ],
  canopy: [
    [[-0.66, -0.36, 0.21], [0.41, 0.38, 0.12], 0],
    [[0, -0.31, 0.28], [0.41, 0.48, 0.25], 0],
    [[0.66, -0.36, 0.23], [0.41, 0.38, 0.16], 0],
  ],
  citations: [
    [[-0.91, -0.43, 0.22], [0.15, 0.15, 0.14], 0.78],
    [[-0.52, -0.12, 0.26], [0.15, 0.15, 0.21], 0.78],
    [[0.05, -0.49, 0.28], [0.20, 0.20, 0.24], 0.78],
    [[0.56, -0.15, 0.25], [0.15, 0.15, 0.18], 0.78],
    [[0.92, -0.42, 0.22], [0.15, 0.15, 0.14], 0.78],
  ],
}

const featuredMarks: Record<FeaturedSampleId, Float32Array> = {
  coasts: new Float32Array(Array.from({ length: 3 }, (_, row) => segments(
    Array.from({ length: 22 }, (_, index): Point => [
      -0.92 + index * 0.086, -0.14 - row * 0.19 + Math.sin(index / 4 + row * 0.66) * 0.11, 0,
    ]),
  )).flatMap((line) => Array.from(line))),
  canopy: new Float32Array([-0.63, 0, 0.63].flatMap((x, index) => [
    ...segments([[x - 0.24, -0.04, 0], [x + 0.24, -0.04, 0], [x + 0.24, -0.62, 0], [x - 0.24, -0.62, 0]], true),
    ...writing([0.30, 0.23], x - 0.15, -0.22 - index * 0.06, 0.10),
  ])),
  citations: new Float32Array([
    ...segments([[-0.91, -0.43, 0], [-0.52, -0.12, 0], [0.05, -0.49, 0], [0.56, -0.15, 0], [0.92, -0.42, 0]]),
    ...segments([[-0.91, -0.43, 0], [0.05, -0.49, 0], [0.92, -0.42, 0]]),
    ...segments([[-0.52, -0.12, 0], [0.56, -0.15, 0]]),
    ...([[-0.91, -0.43], [-0.52, -0.12], [0.05, -0.49], [0.56, -0.15], [0.92, -0.42]].flatMap(([x, y]) =>
      Array.from(segments([[x, y + 0.06, 0], [x + 0.06, y, 0], [x, y - 0.06, 0], [x - 0.06, y, 0]], true)),
    )),
  ]),
}

type PlateFace = 'project' | 'name' | 'description' | FeaturedSampleId

const plateMarks: Record<PlateFace, Float32Array> = {
  project: new Float32Array([...nameGuide, ...nameLines, ...descriptionLines, ...stamp]),
  name: new Float32Array([...nameGuide, ...nameLines, ...stamp]),
  description: new Float32Array([...nameGuide, ...descriptionLines, ...stamp]),
  coasts: new Float32Array([...nameGuide, ...nameLines, ...featuredMarks.coasts]),
  canopy: new Float32Array([...nameGuide, ...nameLines, ...featuredMarks.canopy]),
  citations: new Float32Array([...nameGuide, ...nameLines, ...featuredMarks.citations]),
}

const fieldPoses: Record<ScenePose, {
  turn: number; pitch: number; lift: number; scale: number; seed: number; sample?: FeaturedSampleId
}> = {
  opening: { turn: 0.12, pitch: -0.07, lift: 0.20, scale: 1.13, seed: 1.83 },
  story: { turn: 0.08, pitch: 0, lift: 0.05, scale: 1, seed: 1.47 },
  map: { turn: -0.32, pitch: -0.10, lift: 0.12, scale: 0.93, seed: 1.35 },
  menu: { turn: -0.42, pitch: -0.23, lift: 0.38, scale: 1.12, seed: 1.4 },
  coasts: { turn: 0.10, pitch: 0.15, lift: 0.25, scale: 1.02, seed: 1.32, sample: 'coasts' },
  canopy: { turn: -0.37, pitch: -0.16, lift: 0.3, scale: 1.01, seed: 1.32, sample: 'canopy' },
  citations: { turn: 0.42, pitch: 0.04, lift: 0.25, scale: 1, seed: 1.32, sample: 'citations' },
}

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
  geometry, frame, colors, part, face, variants,
}: {
  geometry: ExtrudeGeometry
  frame?: ExtrudeGeometry
  colors: SceneColors
  part: PlateFace
  face?: React.RefObject<MeshStandardMaterial | null>
  variants?: React.RefObject<Group | null>
}) {
  const primary = part === 'project'
  return (
    <>
      <mesh geometry={geometry}>
        <meshStandardMaterial
          ref={face}
          attach="material-0"
          color={primary ? colors.plate : colors.surface}
          roughness={primary ? 0.71 : 0.81}
          metalness={0.05}
        />
        <meshStandardMaterial attach="material-1" color={colors.guide} roughness={0.49} metalness={0.29} />
      </mesh>
      {frame && (
        <mesh geometry={frame} position-z={0.133}>
          <meshStandardMaterial color={colors.guide} roughness={0.47} metalness={0.35} />
        </mesh>
      )}
      <group position-z={0.154}>
        <Trace data={faceNotch} color={colors.light} opacity={primary ? 0.60 : 0.36} />
        {variants ? (
          <group ref={variants}>
            {Object.entries(plateMarks).filter(([id]) => id !== 'name' && id !== 'description')
              .map(([id, data]) => (
                <group key={id} name={id} visible={id === part} scale={id === part ? 1 : 0.001}>
                  <Trace data={data} color={colors.light} opacity={0.74} />
                  {id !== 'project' && reliefs[id as FeaturedSampleId].map(([position, size, angle], index) => (
                    <mesh key={index} position={[position[0], position[1], position[2] - 0.154]} rotation-z={angle}>
                      <boxGeometry args={size} />
                      <meshStandardMaterial color={colors.guide} roughness={0.55} metalness={0.19} />
                    </mesh>
                  ))}
                </group>
              ))}
          </group>
        ) : <Trace data={plateMarks[part]} color={colors.trace} opacity={0.65} />}
      </group>
    </>
  )
}

const revealAt = (progress: number, start: number, end: number) => MathUtils.smoothstep(progress, start, end)

function FieldScene({ progress, pose, yaw, colors, running, onReady }: SceneProps) {
  const composition = useRef<Group>(null!)
  const seed = useRef<Group>(null!)
  const loops = useRef<Group>(null!)
  const project = useRef<Group>(null!)
  const plate = useRef<Group>(null!)
  const plateFace = useRef<MeshStandardMaterial>(null!)
  const variants = useRef<Group>(null!)
  const nameField = useRef<Group>(null!)
  const descriptionField = useRef<Group>(null!)
  const connectors = useRef<Group>(null!)
  const library = useRef<Group>(null!)
  const returning = useRef<Group>(null!)
  const returnGeometry = useRef<BufferGeometry>(null)
  const endpoint = useRef<Mesh>(null!)
  const level = useRef(progress.get())
  const angle = useRef(yaw.get())
  const previewScale = useRef(pose.get() in featuredMarks ? 1 : 0)
  const seedScale = useRef(fieldPoses[pose.get()].seed)
  const firstFrame = useRef(false)
  const readyFrame = useRef(0)
  const camera = useThree((state) => state.camera) as OrthographicCamera
  const { height, width } = useThree((state) => state.size)
  const invalidate = useThree((state) => state.invalidate)
  const setFrameloop = useThree((state) => state.setFrameloop)
  const tints = useMemo(() => ({
    project: new Color(colors.plate),
    coasts: new Color(colors.plate).lerp(new Color(colors.trace), 0.16),
    canopy: new Color(colors.plate).lerp(new Color(colors.surface), 0.48),
    citations: new Color(colors.plate).lerp(new Color(colors.guide), 0.56),
    crystal: new Color(colors.plate).lerp(new Color(colors.light), 0.23),
    collar: new Color(colors.guide).lerp(new Color(colors.light), 0.15),
  }), [colors])
  const geometry = useMemo(() => cutaway(profile, 0.12, 0.025), [])
  const bezel = useMemo(() => cutaway(frameProfile, 0.045, 0.022), [])
  const collar = useMemo(() => cutaway(aperture, 0.13, 0.024), [])

  const requestFrame = () => {
    if (running.get()) invalidate()
  }

  useMotionValueEvent(progress, 'change', requestFrame)
  useMotionValueEvent(yaw, 'change', requestFrame)
  useMotionValueEvent(pose, 'change', requestFrame)
  useMotionValueEvent(running, 'change', (visible) => {
    setFrameloop(visible ? 'demand' : 'never')
    if (visible) invalidate()
  })

  useLayoutEffect(() => {
    camera.zoom = Math.min(width / 8.95, height / 4.65)
    camera.lookAt(0, 0.08, 0)
    camera.updateProjectionMatrix()
    invalidate()
  }, [camera, width, height, invalidate])

  useEffect(() => () => {
    geometry.dispose()
    bezel.dispose()
    collar.dispose()
    cancelAnimationFrame(readyFrame.current)
  }, [geometry, bezel, collar])

  useFrame((_, elapsed) => {
    const delta = Math.min(elapsed, 1 / 30)
    const targetLevel = progress.get()
    const currentPose = pose.get()
    const frame = fieldPoses[currentPose]
    const targetAngle = currentPose === 'story' ? yaw.get() : 0
    let moving = false
    function approach(value: number, target: number, speed = 15) {
      if (!firstFrame.current || Math.abs(value - target) < 0.0025) return target
      moving = true
      return MathUtils.damp(value, target, speed, delta)
    }
    level.current = approach(level.current, targetLevel, 22)
    angle.current = approach(angle.current, targetAngle, 19)
    seedScale.current = approach(seedScale.current, frame.seed)
    previewScale.current = approach(previewScale.current, frame.sample ? 1 : 0)
    const t = level.current
    const form = revealAt(t, 0.04, 0.94)
    const unfold = revealAt(t, 1.02, 1.97)
    const shelve = revealAt(t, 2.02, 2.93)
    const resume = revealAt(t, 3.04, 3.96)
    const fieldSpread = unfold * (1 - shelve)
    const nameSpread = revealAt(t, 1.00, 1.74) * (1 - shelve)
    const descriptionSpread = revealAt(t, 1.22, 1.98) * (1 - shelve)
    const elevation = approach(camera.position.y, 1.96 + 1.03 * fieldSpread + 0.95 * shelve - 1.21 * resume)
    if (camera.position.y !== elevation) {
      camera.position.y = elevation
      camera.lookAt(0, 0.08, 0)
    }

    const turn = frame.turn - 0.19 * form + 0.14 * shelve
    const rig = composition.current
    rig.rotation.x = approach(rig.rotation.x, frame.pitch)
    rig.rotation.y = approach(rig.rotation.y, turn + 0.06 * angle.current + 0.20 * unfold - 0.28 * resume)
    rig.position.y = approach(rig.position.y, frame.lift)
    rig.scale.setScalar(approach(rig.scale.x, frame.scale))
    project.current.position.set(-0.57 * shelve * (1 - resume), 0.01 + 0.17 * resume, 0.52 * resume)
    project.current.scale.setScalar(1 - 0.20 * shelve + 0.31 * resume + 0.68 * previewScale.current)
    project.current.rotation.set(-0.48 * (1 - form) + 0.10 * resume, 0.13 - shelve * 0.10 + angle.current, -0.15 * (1 - form))
    for (const layer of variants.current.children) {
      const amount = approach(layer.scale.x, layer.name === (frame.sample ?? 'project') ? 1 : 0.001, 19)
      layer.scale.setScalar(amount)
      layer.visible = amount > 0.08
    }
    const tint = tints[frame.sample ?? 'project']
    const face = plateFace.current.color
    face.setRGB(approach(face.r, tint.r), approach(face.g, tint.g), approach(face.b, tint.b))
    plate.current.visible = form > 0.005
    plate.current.position.x = -0.40 * (1 - form)
    plate.current.scale.set(0.40 + 0.60 * form, 0.40 + 0.60 * form, 0.55 + 0.45 * form)

    seed.current.position.set(-0.83 * form, 0.27 + 0.34 * form, 0.25 * form)
    seed.current.scale.setScalar(seedScale.current * (1 - form) + 0.18 * form)
    seed.current.rotation.set(0.22 * form, 0.19 + 0.50 * form, -0.23 + 0.36 * form)
    loops.current.scale.setScalar(1 - 0.94 * form)
    loops.current.visible = form < 0.96

    nameField.current.visible = nameSpread > 0.005
    nameField.current.position.set(-2.06 * nameSpread, 0.58 * nameSpread, -0.40 - 0.42 * nameSpread)
    nameField.current.rotation.set(-0.13, -0.69 * nameSpread, 0.22 * nameSpread)
    nameField.current.scale.set(0.68, 0.34 + 0.21 * nameSpread, 0.77)
    descriptionField.current.visible = descriptionSpread > 0.005
    descriptionField.current.position.set(2.10 * descriptionSpread, -0.37 * descriptionSpread, -0.42 - 0.54 * descriptionSpread)
    descriptionField.current.rotation.set(0.11, 0.55 * descriptionSpread, -0.16 * descriptionSpread)
    descriptionField.current.scale.set(0.72, 0.56 + 0.11 * descriptionSpread, 0.72)
    connectors.current.visible = fieldSpread > 0.5
    connectors.current.scale.set(MathUtils.lerp(0.5, 1, fieldSpread), 1, 1)

    library.current.visible = shelve > 0.005
    library.current.scale.set(0.25 + 0.75 * shelve, 0.45 + 0.55 * shelve, 0.12 + 0.88 * shelve)
    library.current.position.set(0, -0.68 * (1 - shelve), -0.39 * resume)
    library.current.rotation.y = -0.38 * (1 - shelve) + 0.24 * resume
    returning.current.visible = resume > 0.006
    returnGeometry.current?.setDrawRange(0, 2 * Math.ceil(resume * returnTrace.length / 6))
    returnPath.getPoint(resume, endpoint.current.position)

    if (!firstFrame.current) {
      firstFrame.current = true
      readyFrame.current = requestAnimationFrame(onReady)
    }
    if (running.get() && moving) invalidate()
  })

  return (
    <>
      <ambientLight color={colors.light} intensity={0.56} />
      <directionalLight position={[-3, 5, 4]} color={colors.light} intensity={2.85} />
      <directionalLight position={[2, 2, -4]} color={colors.trace} intensity={2.2} />
      <directionalLight position={[5, -1, 3]} color={colors.light} intensity={0.65} />
      <group ref={composition}>
        <Trace data={outerDatum} color={colors.guide} opacity={0.49} />
        <Trace data={innerTrack} color={colors.trace} opacity={0.22} />
        <group ref={connectors}>
          <Trace data={contextLinks} color={colors.trace} opacity={0.71} />
        </group>
        <group ref={nameField}><RecordPlate geometry={geometry} colors={colors} part="name" /></group>
        <group ref={descriptionField}><RecordPlate geometry={geometry} colors={colors} part="description" /></group>
        <group ref={library}>
          <Trace data={indexRail} color={colors.trace} opacity={0.58} />
          {archive.map(({ id, position, angle: rotation, scale }) => (
            <group key={id} position={position} rotation={[0.04, rotation, 0]} scale={scale}>
              <RecordPlate geometry={geometry} colors={colors} part={id} />
            </group>
          ))}
        </group>
        <group ref={project}>
          <group ref={plate}><RecordPlate geometry={geometry} frame={bezel} colors={colors} part="project" face={plateFace} variants={variants} /></group>
          <group ref={seed}>
            <mesh scale={[0.85, 1.16, 0.86]}>
              <icosahedronGeometry args={[0.52, 0]} />
              <meshStandardMaterial color={tints.crystal} roughness={0.53} flatShading />
            </mesh>
            <mesh geometry={collar} position-z={0.14}>
              <meshStandardMaterial attach="material-0" color={tints.collar} metalness={0.28} roughness={0.48} />
              <meshStandardMaterial attach="material-1" color={colors.plate} metalness={0.22} roughness={0.68} />
            </mesh>
            <Trace data={machinedEdge} color={colors.light} opacity={0.57} />
            <group ref={loops}>
              <Trace data={seedTrack} color={colors.light} opacity={0.42} />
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
  const { progress, pose, yaw, colors, running, onReady, onFailure } = props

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
            <FieldScene progress={progress} pose={pose} yaw={yaw} colors={colors} running={running}
              onReady={onReady} onFailure={onFailure} />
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
  }, [progress, pose, yaw, colors, running, onReady, onFailure])

  return <canvas ref={canvas} aria-hidden="true" />
}
