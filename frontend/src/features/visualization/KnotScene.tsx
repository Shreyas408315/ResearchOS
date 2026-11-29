import { useLayoutEffect, useMemo, useRef, useState, type ComponentRef } from 'react'
import { Canvas, useFrame, useThree } from '@react-three/fiber'
import { OrbitControls } from '@react-three/drei/core/OrbitControls'
import {
  MathUtils,
  PMREMGenerator,
  Spherical,
  TorusKnotGeometry,
  Vector3,
  type Group,
  type MeshPhysicalMaterial,
  type LineBasicMaterial,
} from 'three'
import { RoomEnvironment } from 'three/addons/environments/RoomEnvironment.js'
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
const rotation: [number, number, number] = [0.12, -0.42, 0.98]
const radius = 1.22

const etch: MeshPhysicalMaterial['onBeforeCompile'] = (shader) => {
  shader.vertexShader = shader.vertexShader
    .replace('#include <common>', '#include <common>\nvarying vec2 surfaceUV;')
    .replace('#include <begin_vertex>', '#include <begin_vertex>\nsurfaceUV = uv;')
  shader.fragmentShader = shader.fragmentShader
    .replace('#include <common>', '#include <common>\nvarying vec2 surfaceUV;')
    .replace(
      '#include <roughnessmap_fragment>',
      `#include <roughnessmap_fragment>
      float toolMarks = sin(6.283185 * (surfaceUV.x * 148.0 + surfaceUV.y * 3.0));
      float brushing = sin(6.283185 * (surfaceUV.y * 34.0 + surfaceUV.x * 11.0));
      roughnessFactor += 0.037 * toolMarks + 0.023 * brushing;
      diffuseColor.rgb *= 0.96 + 0.04 * brushing;`,
    )
}

function traceSurface(p: number, q: number, tube: number, rings: number, sides: number) {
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
  const wireMaterial = useRef<LineBasicMaterial>(null)
  const framed = useRef(false)
  const nextPaint = useRef(0)
  const assembly = useRef(0)
  const manuallyMoved = useRef(false)
  const previousRevision = useRef(command.revision)
  const [hovered, setHovered] = useState(false)
  const camera = useThree((state) => state.camera)
  const renderer = useThree((state) => state.gl)
  const scene = useThree((state) => state.scene)
  const invalidate = useThree((state) => state.invalidate)
  const width = useThree((state) => state.size.width)
  const compact = width < 510
  const rings = compact ? 160 : 256
  const sides = compact ? 16 : 24
  const tube = 0.235 * Math.min(1, 6 / (parameters.p + parameters.q))
  const traces = useMemo(
    () => traceSurface(parameters.p, parameters.q, tube, rings, sides),
    [parameters.p, parameters.q, tube, rings, sides],
  )

  useLayoutEffect(() => {
    const room = new RoomEnvironment()
    const generator = new PMREMGenerator(renderer)
    const probe = generator.fromScene(room, 0.12)
    const previous = scene.environment
    const previousIntensity = scene.environmentIntensity
    scene.environment = probe.texture
    scene.environmentIntensity = 0.82
    room.dispose()
    generator.dispose()
    invalidate()
    return () => {
      scene.environment = previous
      scene.environmentIntensity = previousIntensity
      probe.dispose()
    }
  }, [renderer, scene, invalidate])

  useLayoutEffect(() => {
    const element = renderer.domElement
    const lost = (event: Event) => {
      event.preventDefault()
      onFailure()
    }
    element.addEventListener('webglcontextlost', lost)
    return () => {
      element.removeEventListener('webglcontextlost', lost)
      cancelAnimationFrame(nextPaint.current)
    }
  }, [renderer, onFailure])

  useLayoutEffect(() => {
    if (camera.type !== 'PerspectiveCamera' || !('fov' in camera)) return
    camera.fov = compact ? 46 : 34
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

  const wire = mode === 'wire'
  const traceOpacity = wire ? 0.78 : hovered ? 0.34 : 0.2
  useFrame((_, delta) => {
    if (!framed.current) {
      framed.current = true
      nextPaint.current = requestAnimationFrame(onReady)
    }
    if (reduced || assembly.current >= 1 || !model.current) return
    assembly.current = Math.min(1, assembly.current + Math.min(delta, 0.04) / 0.59)
    const ease = 1 - (1 - assembly.current) ** 3
    model.current.scale.setScalar(0.86 + ease * 0.14)
    if (wireMaterial.current)
      wireMaterial.current.opacity = MathUtils.lerp(0.82, traceOpacity, ease)
    if (assembly.current < 1 && visible) invalidate()
  })

  return (
    <>
      <hemisphereLight color={colors.highlight} groundColor={colors.mesh} intensity={0.65} />
      <directionalLight color={colors.highlight} position={[-3, 5, 5]} intensity={2.2} />
      <directionalLight color={colors.grid} position={[1, 2, -5]} intensity={2.55} />
      <directionalLight color={colors.highlight} position={[4, -4, 2]} intensity={0.68} />
      <group ref={model} rotation={rotation}>
        <mesh onPointerOver={() => setHovered(true)} onPointerOut={() => setHovered(false)}>
          <torusKnotGeometry args={[radius, tube, rings, sides, parameters.p, parameters.q]} />
          <meshPhysicalMaterial
            color={colors.mesh}
            roughness={0.42}
            metalness={0.72}
            clearcoat={0.14}
            clearcoatRoughness={0.52}
            onBeforeCompile={etch}
            emissive={colors.grid}
            emissiveIntensity={hovered ? 0.1 : 0.024}
            colorWrite={!wire}
          />
        </mesh>
        <lineSegments>
          <bufferGeometry>
            <bufferAttribute attach="attributes-position" args={[traces, 3]} />
          </bufferGeometry>
          <lineBasicMaterial
            ref={wireMaterial}
            color={colors.grid}
            opacity={traceOpacity}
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
