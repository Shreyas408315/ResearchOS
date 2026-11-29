import { useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { ArrowDown, Github } from 'lucide-react'
import { MotionConfig, useScroll } from 'motion/react'
import { Brand } from '../components/UI'
import { LandingNav, repository } from '../features/landing/LandingNav'
import { ResearchStory } from '../features/landing/ResearchStory'
import { SignatureEntry, useSignatureEntry } from '../features/landing/SignatureEntry'
import { ResearchInstrument, type ScenePhase } from '../features/visualization/ResearchInstrument'
import { WorkspacePreview } from '../features/workspace-preview/WorkspacePreview'
import { useSession } from '../lib/session'
import '../features/landing/landing.css'
import '../features/landing/signature.css'

function ClosingFigure() {
  return (
    <svg className="closing-figure" viewBox="0 0 360 250" aria-hidden="true" fill="none">
      <g transform="translate(180 125)" stroke="currentColor">
        <circle r="104" opacity=".42" />
        <circle r="79" opacity=".36" strokeDasharray="2 4" />
        <path d="M-145 0H145M0-117V117" opacity=".44" strokeDasharray="2 6" />
        {[0, 1, 2, 3, 4, 5, 6].map((i) => (
          <ellipse
            key={i}
            rx="147"
            ry={39 + i * 5}
            transform={'rotate(' + (i * 24 - 73) + ')'}
            opacity={0.25 + i * 0.085}
          />
        ))}
        <circle cx="147" r="3" fill="currentColor" />
        <circle cy="-104" r="3" fill="currentColor" />
      </g>
    </svg>
  )
}

export default function Landing() {
  const { user } = useSession()
  const [phase, setPhase] = useState<ScenePhase>('loading')
  const entry = useSignatureEntry(phase)
  const hero = useRef<HTMLElement>(null)
  const { scrollYProgress } = useScroll({ target: hero, offset: ['start start', 'end start'] })
  const workspace = user ? '/dashboard' : '/register'
  const workspaceLabel = user ? 'Open workspace' : 'Create workspace'
  return (
    <MotionConfig reducedMotion="user">
      <div className="research-landing signature-landing" inert={entry.active}>
        <LandingNav signedIn={!!user} />
        <main id="main" tabIndex={-1}>
          <section className="signature-hero" ref={hero}>
            <div className="research-bound signature-editorial">
              <div>
                <p className="research-kicker">A workspace for inquiry</p>
                <h1>
                  Follow the <em>thread.</em>
                </h1>
              </div>
              <div className="signature-hero-aside">
                <p>
                  Give your research a place to take shape. Organize projects, keep the context, and
                  find your next step.
                </p>
                <div className="research-actions">
                  <Link className="btn primary" to={workspace}>
                    {workspaceLabel}
                  </Link>
                  <a className="signature-explore" href="#instrument">
                    Explore in 3D <ArrowDown size={16} aria-hidden="true" />
                  </a>
                </div>
              </div>
            </div>
            <div id="instrument" className="signature-field field-theme">
              <div className="research-bound signature-field-layout">
                <div className="field-aside">
                  <p className="research-kicker">
                    <span /> Interactive study
                  </p>
                  <h2>
                    Form from
                    <br />a rule.
                  </h2>
                  <p>
                    Change the two winding counts to see how a continuous curve takes on a different
                    structure.
                  </p>
                </div>
                <ResearchInstrument progression={scrollYProgress} onPhase={setPhase} />
              </div>
            </div>
          </section>
          <ResearchStory />
          <WorkspacePreview signedIn={!!user} />
          <section className="research-closing field-theme" id="start">
            <div className="research-bound closing-layout">
              <div>
                <p className="research-kicker">Your own workspace</p>
                <h2>Put your next question to work.</h2>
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
                <a href="#instrument">Instrument</a>
                <a href="#features">Research map</a>
                <a href="#product">Product overview</a>
                <a href={repository}>
                  <Github size={16} aria-hidden="true" /> GitHub
                </a>
              </nav>
            </footer>
          </section>
        </main>
      </div>
      <SignatureEntry
        active={entry.active}
        typeReady={entry.typeReady}
        skip={() => entry.finish(true)}
        onExit={entry.focusAfterEntry}
      />
    </MotionConfig>
  )
}
