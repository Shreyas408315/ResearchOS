import { lazy, Suspense, useCallback, useEffect, useLayoutEffect, useRef, useState } from 'react'
import { useMotionValue, useMotionValueEvent, type MotionValue } from 'motion/react'
import type { LandingSection } from '../landing/landing-sections'
import type { FeaturedSampleId } from '../workspace-preview/samples'
import { ConstellationProjection } from './ConstellationProjection'
import type { RendererMode } from './ResearchConstellation'
import { SceneBoundary } from './SceneBoundary'
import type { SceneColors, ScenePose } from './constellation'

const ConstellationScene = lazy(() => import('./ConstellationScene'))

export function ConstellationField({
  section, enabled, menu, stage, mapProgress, sample, scrollProgress, yaw, mode, onModeChange,
}: {
  section: LandingSection
  enabled: boolean
  menu: boolean
  stage: number
  mapProgress: number
  sample: FeaturedSampleId
  scrollProgress: MotionValue<number>
  yaw: MotionValue<number>
  mode: RendererMode
  onModeChange: (mode: RendererMode) => void
}) {
  const field = useRef<HTMLDivElement>(null)
  const [colors, setColors] = useState<SceneColors>()
  const progress = useMotionValue(0)
  const pose = useMotionValue<ScenePose>('opening')
  const running = useMotionValue(false)
  const featured = section === 'examples' && !menu
  const visible = menu || (section !== 'product' && section !== 'start')
  const position: ScenePose = menu ? 'menu' : featured ? sample
    : section === 'features' ? 'map'
    : section === 'instrument' ? 'story' : 'opening'
  const ready = useCallback(() => onModeChange('ready'), [onModeChange])
  const failed = useCallback(() => onModeChange('projection'), [onModeChange])
  const rendered = enabled ? mode : 'projection'
  const posterStage = position === 'story' ? stage
    : position === 'map' ? Math.round(mapProgress)
    : position === 'menu' ? 3 : featured ? 1 : 0

  useMotionValueEvent(scrollProgress, 'change', (next) => {
    if (position === 'story') progress.set(next)
  })

  useLayoutEffect(() => {
    pose.set(position)
    progress.set(position === 'story' ? scrollProgress.get()
      : position === 'map' ? mapProgress
      : position === 'menu' ? 3
      : featured ? 1 : 0)
  }, [featured, mapProgress, pose, position, progress, scrollProgress])

  useLayoutEffect(() => {
    const update = () => running.set(enabled && visible && !document.hidden)
    update()
    document.addEventListener('visibilitychange', update)
    return () => document.removeEventListener('visibilitychange', update)
  }, [enabled, visible, running])

  useEffect(() => {
    if (!enabled || !visible || colors || !field.current || mode === 'projection') return
    if (!('WebGL2RenderingContext' in window)) {
      failed()
      return
    }
    const style = getComputedStyle(field.current)
    const token = (name: string) => style.getPropertyValue('--field-' + name).trim()
    setColors({
      plate: token('material'), surface: token('volume'), trace: token('accent'),
      light: token('light'), guide: token('control'),
    })
  }, [colors, enabled, failed, mode, visible])

  return (
    <div className="constellation-viewport specimen-field" ref={field} aria-hidden="true"
      data-scene={menu ? 'menu' : section} data-composition={position} data-visible={visible}
      data-renderer={rendered}>
      {rendered !== 'ready' && (
        <ConstellationProjection stage={posterStage} study={featured ? sample : undefined} overview={menu} />
      )}
      {colors && mode !== 'projection' && (
        <SceneBoundary onFailure={failed}>
          <Suspense fallback={null}>
            <div className="constellation-canvas" data-ready={rendered === 'ready'}>
              <ConstellationScene progress={progress} pose={pose} yaw={yaw} colors={colors}
                running={running} onReady={ready} onFailure={failed} />
            </div>
          </Suspense>
        </SceneBoundary>
      )}
    </div>
  )
}
