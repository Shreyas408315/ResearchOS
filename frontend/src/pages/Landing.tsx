import { useEffect, useRef, useState } from 'react'
import { Link, useLocation } from 'react-router-dom'
import { ArrowDown, ArrowRight, Github } from 'lucide-react'
import { MotionConfig, useScroll } from 'motion/react'
import { Brand } from '../components/UI'
import { LandingNav, repository } from '../features/landing/LandingNav'
import { ResearchStory } from '../features/landing/ResearchStory'
import { SignatureEntry, useSignatureEntry } from '../features/landing/SignatureEntry'
import { ResearchInstrument } from '../features/visualization/ResearchInstrument'
import { WorkspacePreview } from '../features/workspace-preview/WorkspacePreview'
import { sampleInvestigation } from '../features/workspace-preview/samples'
import { useSession } from '../lib/session'
import '../features/landing/landing.css'
import '../features/landing/signature.css'

export default function Landing() {
  const { user } = useSession()
  const entry = useSignatureEntry()
  const [previewRun, setPreviewRun] = useState(0)
  const { hash } = useLocation()
  const field = useRef<HTMLElement>(null)
  const { scrollYProgress } = useScroll({ target: field, offset: ['start end', 'end start'] })
  const workspace = user ? '/dashboard' : '/register'
  const workspaceLabel = user ? 'Open workspace' : 'Create workspace'
  useEffect(() => {
    const section = hash.slice(1)
    if (['instrument', 'features', 'product', 'start'].includes(section)) {
      document.getElementById(section)?.scrollIntoView()
    }
  }, [hash])
  return (
    <MotionConfig reducedMotion="user">
      <div className="research-landing signature-landing" inert={entry.active}>
        <LandingNav signedIn={!!user} />
        <main id="main" tabIndex={-1}>
          <section className="signature-hero">
            <div className="research-bound signature-editorial">
              <div>
                <p className="research-kicker">The personal research workspace</p>
                <h1>
                  Start with a question.
                  <br /> <em>Follow the thread.</em>
                </h1>
              </div>
              <div className="signature-hero-aside">
                <p>
                  Turn a question into a project and keep the context you’ll need when you return.
                </p>
                <div className="research-actions">
                  <Link className="btn primary" to={workspace}>
                    {workspaceLabel} <ArrowRight size={17} aria-hidden="true" />
                  </Link>
                  <a className="signature-explore" href="#product">
                    See a sample project <ArrowDown size={16} aria-hidden="true" />
                  </a>
                </div>
              </div>
            </div>
          </section>
          <section
            id="instrument"
            className="signature-field field-theme"
            ref={field}
            aria-labelledby="instrument-title"
          >
            <div className="research-bound signature-field-layout">
              <div className="field-aside">
                <p className="research-kicker">
                  <span /> Interactive study
                </p>
                <h2 id="instrument-title">
                  One rule,
                  <br /> many forms.
                </h2>
                <p>
                  Change the winding counts to see how they shape a torus knot. Switch to wireframe
                  to see the surface structure.
                </p>
                <dl className="field-key">
                  <div>
                    <dt>p</dt>
                    <dd>Turns around the ring</dd>
                  </div>
                  <div>
                    <dt>q</dt>
                    <dd>Turns around the tube</dd>
                  </div>
                </dl>
              </div>
              <ResearchInstrument progression={scrollYProgress} />
            </div>
          </section>
          <ResearchStory />
          <WorkspacePreview key={previewRun} signedIn={!!user} />
          <section className="research-closing field-theme" id="start">
            <div className="research-bound closing-layout closing-invitation">
              <div>
                <h2>What are you curious about?</h2>
                <div className="research-actions">
                  <Link className="btn primary" to={workspace}>
                    {workspaceLabel} <ArrowRight size={17} aria-hidden="true" />
                  </Link>
                  {!user && (
                    <Link className="btn secondary" to="/login">
                      Log in
                    </Link>
                  )}
                </div>
              </div>
              <figure className="closing-sample">
                <figcaption>One question to start</figcaption>
                <blockquote>{sampleInvestigation.question}</blockquote>
                <button
                  type="button"
                  onClick={() => {
                    setPreviewRun((run) => run + 1)
                    requestAnimationFrame(() => {
                      document
                        .getElementById('sample-workspace-title')
                        ?.focus({ preventScroll: true })
                      document.getElementById('product')?.scrollIntoView()
                    })
                  }}
                >
                  Explore this project <ArrowRight size={15} aria-hidden="true" />
                </button>
              </figure>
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
        skip={() => entry.finish(true)}
        onExit={entry.focusAfterEntry}
      />
    </MotionConfig>
  )
}
