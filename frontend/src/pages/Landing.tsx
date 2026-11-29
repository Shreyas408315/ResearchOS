import { useRef } from 'react'
import { Link } from 'react-router-dom'
import { Github } from 'lucide-react'
import { motion, MotionConfig, useReducedMotion, useScroll } from 'motion/react'
import { Brand } from '../components/UI'
import { LandingNav, repository } from '../features/landing/LandingNav'
import { ResearchStory } from '../features/landing/ResearchStory'
import { ResearchInstrument } from '../features/visualization/ResearchInstrument'
import { WorkspacePreview } from '../features/workspace-preview/WorkspacePreview'
import dashboardScreenshot from '../features/landing/research-dashboard.webp'
import { useSession } from '../lib/session'
import '../features/landing/landing.css'

function ClosingFigure() {
  return (
    <svg className="closing-figure" viewBox="0 0 340 260" aria-hidden="true" fill="none">
      <g transform="translate(170 130) rotate(-26)" stroke="currentColor">
        {[0, 1, 2, 3, 4, 5, 6, 7, 8, 9].map((i) => (
          <ellipse
            key={i}
            rx={158 - i * 8}
            ry={89 - i * 6}
            transform={'rotate(' + i * 8 + ')'}
            opacity={0.18 + i * 0.065}
          />
        ))}
        <path d="M-168 0H168M0-112V112" opacity=".6" strokeDasharray="2 5" />
        <circle cx="122" cy="54" r="3.5" fill="currentColor" />
        <circle cx="-136" cy="-44" r="3.5" fill="currentColor" />
      </g>
    </svg>
  )
}

export default function Landing() {
  const { user } = useSession()
  const reduced = useReducedMotion()
  const hero = useRef<HTMLElement>(null)
  const { scrollYProgress } = useScroll({ target: hero, offset: ['start start', 'end start'] })
  const workspace = user ? '/dashboard' : '/register'
  const workspaceLabel = user ? 'Open workspace' : 'Create workspace'
  return (
    <MotionConfig reducedMotion="user">
      <div className="research-landing">
        <LandingNav signedIn={!!user} />
        <main id="main" tabIndex={-1}>
          <section className="research-hero field-theme" ref={hero}>
            <div className="research-bound hero-layout">
              <motion.div
                className="research-intro"
                initial={reduced ? false : { opacity: 0.8 }}
                animate={{ opacity: 1 }}
                transition={{ duration: 0.32 }}
              >
                <p className="research-kicker">A workspace for inquiry</p>
                <h1>
                  Give your
                  <br />
                  research
                  <br className="headline-break" /> <em>direction.</em>
                </h1>
                <p className="research-lede">
                  Organize your investigations, keep track of projects, and decide what to explore
                  next in one private workspace.
                </p>
                <div className="research-actions">
                  <Link className="btn primary" to={workspace}>
                    {workspaceLabel}
                  </Link>
                  <a className="btn secondary" href="#features">
                    Explore features
                  </a>
                </div>
              </motion.div>
              <ResearchInstrument progression={scrollYProgress} />
            </div>
          </section>
          <ResearchStory />
          <WorkspacePreview signedIn={!!user} />
          <section className="research-bound research-return">
            <figure>
              <img
                src={dashboardScreenshot}
                alt="The ResearchOS dashboard shows three sample projects, a seven-day project creation chart, and the recent projects list."
                width={838}
                height={535}
                loading="lazy"
                decoding="async"
              />
              <figcaption>ResearchOS dashboard · Sample account</figcaption>
            </figure>
            <div>
              <p className="research-kicker">Your dashboard</p>
              <h2>Pick up where you left off.</h2>
              <p>
                See what you’ve created in the past seven days and return to your recently updated
                projects.
              </p>
            </div>
          </section>
          <section className="research-closing field-theme" id="start">
            <div className="research-bound closing-layout">
              <div>
                <p className="research-kicker">Your own research workspace</p>
                <h2>Start with a question.</h2>
                <p>Make a place for your next investigation.</p>
                <div className="research-actions">
                  <Link className="btn primary" to={workspace}>
                    {workspaceLabel}
                  </Link>
                  {!user && (
                    <Link className="btn secondary" to="/login">
                      Log in
                    </Link>
                  )}
                </div>
              </div>
              <ClosingFigure />
            </div>
            <footer className="research-bound research-footer">
              <Brand />
              <nav aria-label="Footer navigation">
                <a href="#features">Features</a>
                <a href="#product">Product overview</a>
                <a href={repository}>
                  <Github size={16} aria-hidden="true" /> GitHub
                </a>
              </nav>
            </footer>
          </section>
        </main>
      </div>
    </MotionConfig>
  )
}
