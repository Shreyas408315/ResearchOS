import { useCallback, useEffect, useLayoutEffect, useRef, useState } from 'react'
import { AnimatePresence, motion, useReducedMotion } from 'motion/react'

const visitKey = 'researchos.entry.v2'

export function useSignatureEntry(visualReady: boolean) {
  const [active, setActive] = useState(
    () => document.documentElement.dataset.signatureEntry === 'pending',
  )
  const [fontReady, setFontReady] = useState(false)
  const restoreFocus = useRef(false)
  const finish = useCallback((skipped = false) => {
    restoreFocus.current = skipped || Boolean(document.activeElement?.closest('.signature-entry'))
    try {
      sessionStorage.setItem(visitKey, 'seen')
    } catch {
      /* Continue if storage is disabled. */
    }
    delete document.documentElement.dataset.signatureEntry
    setActive(false)
  }, [])

  useLayoutEffect(() => {
    document.getElementById('signature-bootstrap')?.remove()
    return () => {
      delete document.documentElement.dataset.signatureEntry
    }
  }, [])

  useEffect(() => {
    if (!active) return
    let alive = true
    const deadline = window.setTimeout(() => finish(), 900)
    const useAvailableFont = () => { if (alive) setFontReady(true) }
    void document.fonts.load('500 1rem "Geist Variable"').then(useAvailableFont, useAvailableFont)
    return () => {
      alive = false
      window.clearTimeout(deadline)
    }
  }, [active, finish])

  useEffect(() => {
    if (active && visualReady && fontReady) finish()
  }, [active, finish, fontReady, visualReady])

  function focusAfterEntry() {
    if (restoreFocus.current) document.getElementById('main')?.focus({ preventScroll: true })
  }

  return { active, finish, focusAfterEntry }
}

export function SignatureEntry({
  active,
  skip,
  onExit,
}: {
  active: boolean
  skip: () => void
  onExit: () => void
}) {
  const reduced = useReducedMotion()
  return (
    <AnimatePresence onExitComplete={onExit}>
      {active && (
        <motion.div
          className="signature-entry field-theme"
          initial={false}
          exit={{ opacity: 0, y: reduced ? 0 : -6, pointerEvents: 'none' }}
          transition={{ duration: reduced ? 0 : 0.17, ease: 'easeOut' }}
        >
          <div className="entry-center">
            <div className="entry-optics" aria-hidden="true">
              <svg viewBox="0 0 440 280" fill="none" aria-hidden="true">
                <g className="entry-orbits" transform="translate(220 140)">
                  {[0, 1, 2, 3, 4].map((i) => (
                    <ellipse
                      key={i}
                      rx={175 - i * 9}
                      ry={61 - i * 4}
                      transform={'rotate(' + (i * 33 - 55) + ')'}
                      pathLength="1"
                    />
                  ))}
                </g>
                <path
                  className="entry-axes"
                  d="M24 140H416M220 14V266M61 61h16m-8-8v16m294 158h16m-8-8v16"
                />
              </svg>
              <img width="60" height="60" src="/mark.svg" alt="" />
            </div>
            <div className="entry-wordmark">
              Research<span>OS</span>
            </div>
            <output>Opening ResearchOS…</output>
          </div>
          <button className="btn secondary" type="button" onClick={skip}>
            Skip introduction
          </button>
        </motion.div>
      )}
    </AnimatePresence>
  )
}
