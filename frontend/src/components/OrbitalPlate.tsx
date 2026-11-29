import { useEffect, useRef } from 'react'
import './orbital.css'

type Point = [number, number, number]
type Facet = { points: Point[]; depth: number; light: number; meridian: boolean }

const TAU = Math.PI * 2
const WIDTH = 560
const HEIGHT = 352

function centerline(t: number): Point {
  const radius = 1 + 0.47 * Math.cos(3 * t)
  return [radius * Math.cos(2 * t), radius * Math.sin(2 * t), 0.47 * Math.sin(3 * t)]
}

function unit(vector: Point): Point {
  const length = Math.hypot(...vector)
  return [vector[0] / length, vector[1] / length, vector[2] / length]
}

function cross(a: Point, b: Point): Point {
  return [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]]
}

function project([x, y, z]: Point): Point {
  const up = y * 0.77 - z * 0.638
  const depth = y * 0.638 + z * 0.77
  return [x * 0.988 + up * 0.155, -x * 0.155 + up * 0.988, depth]
}

// A tube following a (2, 3) torus knot. The transverse rings show its
// local cross-section while the longitudinal lines follow the trajectory.
function buildSurface(): Facet[] {
  const steps = 196
  const sides = 32
  const rings: Point[][] = []

  for (let i = 0; i < steps; i++) {
    const t = (TAU * i) / steps
    const center = centerline(t)
    const next = centerline(t + 0.0001)
    const tangent = unit([next[0] - center[0], next[1] - center[1], next[2] - center[2]])
    const normal = unit(cross(tangent, [0, 0, 1]))
    const binormal = cross(tangent, normal)
    const ring: Point[] = []
    for (let j = 0; j < sides; j++) {
      const phi = (TAU * j) / sides
      const a = 0.19 * Math.cos(phi)
      const b = 0.19 * Math.sin(phi)
      ring.push(
        project([
          center[0] + a * normal[0] + b * binormal[0],
          center[1] + a * normal[1] + b * binormal[1],
          center[2] + a * normal[2] + b * binormal[2],
        ]),
      )
    }
    rings.push(ring)
  }

  const facets: Facet[] = []
  rings.forEach((ring, i) => {
    const nextRing = rings[(i + 1) % steps]
    ring.forEach((a, j) => {
      const k = (j + 1) % sides
      const b = nextRing[j]
      const c = nextRing[k]
      const d = ring[k]
      const along: Point = [b[0] - a[0], b[1] - a[1], b[2] - a[2]]
      const around: Point = [d[0] - a[0], d[1] - a[1], d[2] - a[2]]
      const normal = unit(cross(around, along))
      if (normal[2] < 0) return
      const light = Math.max(0, -0.48 * normal[0] - 0.62 * normal[1] + 0.62 * normal[2])
      facets.push({
        points: [a, b, c, d],
        depth: (a[2] + b[2] + c[2] + d[2]) / 4,
        light,
        meridian: j % 2 === 0,
      })
    })
  })
  return facets.sort((a, b) => a.depth - b.depth)
}

function drawPlot(ctx: CanvasRenderingContext2D, facets: Facet[]) {
  const points = facets.flatMap((facet) => facet.points)
  const xs = points.map((point) => point[0])
  const ys = points.map((point) => point[1])
  const scale = Math.min(
    (WIDTH - 54) / (Math.max(...xs) - Math.min(...xs)),
    (HEIGHT - 42) / (Math.max(...ys) - Math.min(...ys)),
  )
  const cx = WIDTH / 2 - (scale * (Math.min(...xs) + Math.max(...xs))) / 2
  const cy = HEIGHT / 2 - (scale * (Math.min(...ys) + Math.max(...ys))) / 2
  const sx = (point: Point) => cx + point[0] * scale
  const sy = (point: Point) => cy + point[1] * scale

  ctx.clearRect(0, 0, WIDTH, HEIGHT)
  ctx.strokeStyle = '#334740'
  ctx.lineWidth = 0.6
  for (let x = 28; x < WIDTH; x += 42) {
    for (let y = 25; y < HEIGHT; y += 42) {
      ctx.beginPath()
      ctx.moveTo(x - 1.5, y)
      ctx.lineTo(x + 1.5, y)
      ctx.moveTo(x, y - 1.5)
      ctx.lineTo(x, y + 1.5)
      ctx.stroke()
    }
  }

  const axes = [
    { label: 'x', direction: project([1, 0, 0]) },
    { label: 'y', direction: project([0, 1, 0]) },
    { label: 'z', direction: project([0, 0, 1]) },
  ]
  ctx.strokeStyle = '#809a89'
  ctx.fillStyle = '#a5bdad'
  ctx.font = '12px monospace'
  ctx.textAlign = 'center'
  ctx.textBaseline = 'middle'
  for (const {
    direction: [x, y],
    label,
  } of axes) {
    ctx.beginPath()
    ctx.moveTo(36, HEIGHT - 35)
    ctx.lineTo(36 + x * 23, HEIGHT - 35 + y * 23)
    ctx.stroke()
    ctx.fillText(label, 36 + x * 32, HEIGHT - 35 + y * 37)
  }

  for (const {
    points: [a, b, c, d],
    light,
    depth,
    meridian,
  } of facets) {
    const ink = Math.min(1, 0.32 + 0.55 * light + 0.16 * (depth + 1.2))
    const surface = Math.round(28 + 70 * ink * ink)
    ctx.beginPath()
    ctx.moveTo(sx(a), sy(a))
    ctx.lineTo(sx(b), sy(b))
    ctx.lineTo(sx(c), sy(c))
    ctx.lineTo(sx(d), sy(d))
    ctx.closePath()
    ctx.fillStyle = `rgb(${Math.round(surface * 0.53)},${surface + 13},${Math.round(surface * 0.86)})`
    ctx.fill()
    ctx.lineWidth = 0.32
    ctx.strokeStyle = ctx.fillStyle
    ctx.stroke()

    ctx.beginPath()
    ctx.moveTo(sx(a), sy(a))
    ctx.lineTo(sx(d), sy(d))
    ctx.strokeStyle = `rgba(174, 245, 198, ${ink})`
    ctx.lineWidth = 1.05
    ctx.stroke()
    if (meridian) {
      ctx.beginPath()
      ctx.moveTo(sx(a), sy(a))
      ctx.lineTo(sx(b), sy(b))
      ctx.strokeStyle = `rgba(158, 216, 186, ${ink * 0.55})`
      ctx.lineWidth = 0.55
      ctx.stroke()
    }
  }
}

export default function OrbitalPlate() {
  const canvasRef = useRef<HTMLCanvasElement>(null)

  useEffect(() => {
    const canvas = canvasRef.current
    const ctx = canvas?.getContext('2d')
    if (!canvas || !ctx) return
    const surface = buildSurface()
    function render() {
      if (!canvas || !ctx) return
      const ratio = Math.min(window.devicePixelRatio || 1, 3)
      const width = Math.max(1, Math.round(canvas.clientWidth * ratio))
      canvas.width = width
      canvas.height = Math.round((width * HEIGHT) / WIDTH)
      ctx.setTransform(width / WIDTH, 0, 0, width / WIDTH, 0, 0)
      drawPlot(ctx, surface)
    }
    render()
    const observer = new ResizeObserver(render)
    observer.observe(canvas)
    return () => observer.disconnect()
  }, [])

  return (
    <figure className="orbital-plate" aria-label="Toroidal harmonics, a parametric illustration">
      <div className="orbital-heading">
        <span>
          <i className="orbital-crosshair" aria-hidden="true" />
          Toroidal harmonics
        </span>
        <span className="orbital-view">Orthographic view</span>
      </div>
      <div className="orbital-viewport">
        <canvas
          ref={canvasRef}
          width={WIDTH}
          height={HEIGHT}
          role="img"
          aria-label="A mint wireframe tube loops over and under itself to form a three-dimensional trefoil knot."
        />
        <span className="orbital-corner orbital-corner-tl" aria-hidden="true" />
        <span className="orbital-corner orbital-corner-br" aria-hidden="true" />
      </div>
      <figcaption className="orbital-caption">
        <span>
          <i aria-hidden="true" />
          Orbital trajectory
        </span>
        <span aria-label="Two longitudinal wraps, three meridional wraps">p = 2 &nbsp; q = 3</span>
      </figcaption>
    </figure>
  )
}
