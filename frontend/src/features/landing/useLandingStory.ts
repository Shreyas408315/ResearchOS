import { useLayoutEffect, useRef, useState, type RefObject } from 'react'
import { useMotionValue } from 'motion/react'
import { lastStage } from '../visualization/constellation'
import { landingSections, type LandingSection } from './landing-sections'

const wideExperience = '(min-width: 900px) and (min-height: 690px) and (prefers-reduced-motion: no-preference)'

function sectionFromHash(): LandingSection {
  return landingSections.find((id) => '#' + id === location.hash) ?? 'top'
}

export function useLandingStory(main: RefObject<HTMLElement | null>) {
  const [pinned, setPinned] = useState(() => matchMedia(wideExperience).matches)
  const [stage, setStage] = useState(0)
  const [section, setSection] = useState(sectionFromHash)
  const progress = useMotionValue(0)
  const range = useRef({ start: 0, travel: 1 })

  useLayoutEffect(() => {
    const page = main.current
    if (!page) return
    const query = matchMedia(wideExperience)
    const elements = landingSections.flatMap((id) => {
      const element = document.getElementById(id)
      return element ? [{ id, element }] : []
    })
    const track = document.getElementById('instrument')
    const trackBody = track?.firstElementChild
    let points: { id: LandingSection; top: number }[] = []
    let lastSection: LandingSection | undefined
    let lastFrame = -1
    let measurement = 0

    function update() {
      if (!points.length) return
      // The header and section opening have passed before the backdrop changes pose.
      const scan = scrollY + Math.min(innerHeight * 0.24, 170)
      let nextSection: LandingSection = 'top'
      for (const { id, top } of points) {
        if (top > scan) break
        nextSection = id
      }
      if (nextSection !== lastSection) {
        lastSection = nextSection
        setSection(nextSection)
      }
      if (!query.matches) return
      const { start, travel } = range.current
      const current = Math.max(0, Math.min(lastStage, ((scrollY - start) / travel) * lastStage))
      progress.set(current)
      const step = Math.round(current)
      if (step !== lastFrame) {
        lastFrame = step
        setStage(step)
      }
    }

    function measure() {
      if (!track || !trackBody) return
      const header = document.querySelector<HTMLElement>('.research-nav')?.offsetHeight ?? 70
      const bounds = track.getBoundingClientRect()
      points = elements.map(({ id, element }) => ({ id, top: scrollY + element.getBoundingClientRect().top }))
      range.current = {
        start: scrollY + bounds.top - header,
        travel: Math.max(1, bounds.height - trackBody.getBoundingClientRect().height),
      }
      update()
    }

    function preferenceChanged() {
      setPinned(query.matches)
    }

    function scheduleMeasure() {
      if (measurement) return
      measurement = requestAnimationFrame(() => {
        measurement = 0
        measure()
      })
    }

    const observer = new ResizeObserver(scheduleMeasure)
    observer.observe(page)
    elements.forEach(({ element }) => observer.observe(element))
    query.addEventListener('change', preferenceChanged)
    window.addEventListener('scroll', update, { passive: true })
    window.addEventListener('resize', scheduleMeasure)
    const destination = sectionFromHash()
    if (destination !== 'top') {
      document.getElementById(destination)?.scrollIntoView({ behavior: 'instant' })
      measure()
    } else {
      // The opening already has its correct pose. Measure its scroll range after the commit.
      scheduleMeasure()
    }
    return () => {
      cancelAnimationFrame(measurement)
      observer.disconnect()
      query.removeEventListener('change', preferenceChanged)
      window.removeEventListener('scroll', update)
      window.removeEventListener('resize', scheduleMeasure)
    }
  }, [main, progress])

  function choose(next: number) {
    if (next < 0 || next > lastStage) return
    if (pinned) {
      const { start, travel } = range.current
      window.scrollTo({ top: start + travel * next / lastStage, behavior: 'smooth' })
    } else {
      setStage(next)
    }
  }

  return { pinned, section, stage, progress, choose }
}
