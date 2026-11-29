export type KnotParameters = { p: number; q: number }
export type Perspective = 'angled' | 'front' | 'top'
export type SurfaceMode = 'solid' | 'wire'
export type CameraAction = 'left' | 'right' | 'closer' | 'farther' | 'reset'
export type CameraCommand = { action: CameraAction; revision: number }

export const defaultKnot: KnotParameters = { p: 2, q: 3 }

export function coprime(a: number, b: number) {
  while (b) [a, b] = [b, a % b]
  return a === 1
}

type Point = [number, number, number]

export function traceKnot({ p, q }: KnotParameters, phase = 0, samples = 220): Point[] {
  return Array.from({ length: samples + 1 }, (_, i) => {
    const t = (i / samples) * Math.PI * 2
    const radius = 1 + 0.46 * Math.cos(q * t)
    return [
      radius * Math.cos(p * t + phase),
      radius * Math.sin(p * t + phase),
      0.46 * Math.sin(q * t),
    ]
  })
}
