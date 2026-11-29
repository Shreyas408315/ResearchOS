import { useLayoutEffect, useMemo, useRef, useState, type ComponentRef } from 'react'
import { Canvas, useFrame, useThree } from '@react-three/fiber'
import { OrbitControls } from '@react-three/drei/core/OrbitControls'
import { MathUtils, Spherical, TorusKnotGeometry, Vector3, type Group } from 'three'
import { useMotionValueEvent, type MotionValue } from 'motion/react'
import type { CameraCommand, KnotParameters, Perspective, SurfaceMode } from './knot'

type SceneProps = {
  parameters: KnotParameters
  perspective: Perspective
  mode: SurfaceMode
  command: CameraCommand
  progression: MotionValue<number>
  visible: boolean
  reduced: boolean
  colors: { mesh: string; grid: string; highlight: string }
  onReady: () => void
  onFailure: () => void
}

const positions: Record<Perspective, [number, number, number]> = {
  angled: [2.85, 2.82, 6.5],
  front: [0, 0.35, 7.9],
  top: [0.05, 8.4, 0.22],
}
const minDistance = 5.45
const maxDistance = 12
const rotation: [number, number, number] = [0.17, -0.34, 0.41]
const radius = 1.22
const tube = 0.225

function traceSurface(p: number, q: number, rings: number, sides: number) {
  const geometry = new TorusKnotGeometry(radius, tube + 0.002, rings, sides, p, q)
  const position = geometry.getAttribute('position')
  const segments: number[] = []
  function connect(a: number, b: number) {
    segments.push(position.getX(a), position.getY(a), position.getZ(a))
    segments.push(position.getX(b), position.getY(b), position.getZ(b))
  }
  for (let ring = 0; ring < rings; ring++) {
    const start = ring * (sides + 1)
    for (let side = 0; side < sides; side++) {
      if (side % 4 === 0) connect(start + side, start + side + sides + 1)
      if (ring % 6 === 0) connect(start + side, start + side + 1)
    }
  }
  geometry.dispose()
  return new Float32Array(segments)
}

function Instrument({
  parameters,
  perspective,
  mode,
  command,
  progression,
  visible,
  reduced,
  colors,
  onReady,
  onFailure,
}: SceneProps) {
  const orbit = useRef<ComponentRef<typeof OrbitControls>>(null)
  const model = useRef<Group>(null)
  const framed = useRef(false)
  const manuallyMoved = useRef(false)
  const previousRevision = useRef(command.revision)
  const [hovered, setHovered] = useState(false)
  const camera = useThree((state) => state.camera)
  const renderer = useThree((state) => state.gl)
  const invalidate = useThree((state) => state.invalidate)
  const width = useThree((state) => state.size.width)
  const compact = width < 510
  const rings = compact ? 160 : 256
  const sides = compact ? 16 : 24
  const traces = useMemo(
    () => traceSurface(parameters.p, parameters.q, rings, sides),
    [parameters.p, parameters.q, rings, sides],
  )

  useLayoutEffect(() => {
    const element = renderer.domElement
    const lost = (event: Event) => {
      event.preventDefault()
      onFailure()
    }
    element.addEventListener('webglcontextlost', lost)
    return () => element.removeEventListener('webglcontextlost', lost)
  }, [renderer, onFailure])

  useLayoutEffect(() => {
    if (camera.type !== 'PerspectiveCamera' || !('fov' in camera)) return
    camera.fov = compact ? 44 : 39
    camera.updateProjectionMatrix()
    invalidate()
  }, [camera, compact, invalidate])

  useLayoutEffect(() => {
    const controls = orbit.current
    if (!controls) return
    camera.position.set(...positions[perspective])
    controls.target.set(0, 0, 0)
    controls.update()
    invalidate()
  }, [camera, perspective, invalidate])

  useLayoutEffect(() => {
    const controls = orbit.current
    if (!controls || previousRevision.current === command.revision) return
    previousRevision.current = command.revision
    if (command.action === 'reset') {
      camera.position.set(...positions.angled)
      manuallyMoved.current = false
      model.current?.rotation.set(...rotation)
    } else {
      manuallyMoved.current = true
      const view = new Spherical().setFromVector3(camera.position)
      if (command.action === 'closer') view.radius *= 0.85
      if (command.action === 'farther') view.radius /= 0.85
      if (command.action === 'left') view.theta -= Math.PI / 9
      if (command.action === 'right') view.theta += Math.PI / 9
      view.radius = MathUtils.clamp(view.radius, minDistance, maxDistance)
      camera.position.setFromSpherical(view)
    }
    controls.update()
    invalidate()
  }, [camera, command, invalidate])

  useMotionValueEvent(progression, 'change', (value) => {
    if (reduced || !visible || manuallyMoved.current || !model.current) return
    model.current.rotation.set(
      rotation[0] + value * 0.42,
      rotation[1] + value * 0.72,
      rotation[2] - value * 0.4,
    )
    invalidate()
  })

  useFrame(() => {
    if (framed.current) return
    framed.current = true
    onReady()
  })

  const wire = mode === 'wire'
  return (
    <>
      <hemisphereLight color={colors.highlight} groundColor={colors.mesh} intensity={1.5} />
      <directionalLight color={colors.highlight} position={[-3, 5, 5]} intensity={3.9} />
      <directionalLight color={colors.grid} position={[1, 2, -5]} intensity={5.2} />
      <directionalLight color={colors.highlight} position={[4, -4, 2]} intensity={0.72} />
      <group ref={model} rotation={rotation}>
        <mesh onPointerOver={() => setHovered(true)} onPointerOut={() => setHovered(false)}>
          <torusKnotGeometry args={[radius, tube, rings, sides, parameters.p, parameters.q]} />
          <meshPhysicalMaterial
            color={colors.mesh}
            roughness={0.36}
            metalness={0.41}
            clearcoat={0.28}
            emissive={colors.grid}
            emissiveIntensity={hovered ? 0.18 : 0.035}
            colorWrite={!wire}
          />
        </mesh>
        <lineSegments>
          <bufferGeometry>
            <bufferAttribute attach="attributes-position" args={[traces, 3]} />
          </bufferGeometry>
          <lineBasicMaterial
            color={colors.grid}
            opacity={wire ? 0.72 : hovered ? 0.34 : 0.19}
            transparent
            depthWrite={false}
          />
        </lineSegments>
      </group>
      <OrbitControls
        ref={orbit}
        minDistance={minDistance}
        maxDistance={maxDistance}
        enablePan={false}
        enableDamping={!reduced}
        dampingFactor={0.12}
        onStart={() => {
          manuallyMoved.current = true
        }}
        onChange={() => invalidate()}
      />
    </>
  )
}

export default function KnotScene(props: SceneProps) {
  return (
    <Canvas
      className="knot-canvas"
      frameloop={props.visible ? 'demand' : 'never'}
      dpr={[1, 1.65]}
      camera={{ position: new Vector3(...positions.angled), fov: 39, near: 0.1, far: 32 }}
      gl={{ alpha: true, antialias: true, powerPreference: 'low-power' }}
    >
      <Instrument {...props} />
    </Canvas>
  )
}
