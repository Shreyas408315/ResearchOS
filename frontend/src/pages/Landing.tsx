import { useLayoutEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { ArrowDown, ArrowRight, Github } from 'lucide-react'
import { MotionConfig } from 'motion/react'
import { Brand } from '../components/UI'
import { LandingNav, repository } from '../features/landing/LandingNav'
import { ResearchStory } from '../features/landing/ResearchStory'
import { SignatureEntry, useSignatureEntry } from '../features/landing/SignatureEntry'
import { ResearchConstellation } from '../features/visualization/ResearchConstellation'
import { WorkspacePreview } from '../features/workspace-preview/WorkspacePreview'
import { useSession } from '../lib/session'
import '../features/landing/landing.css'
import '../features/landing/signature.css'
import '../features/landing/constellation.css'

export default function Landing() {
  const { user } = useSession()
  const entry = useSignatureEntry()
  const [previewRun, setPreviewRun] = useState(0)
  const workspace = user ? '/dashboard' : '/register'
  const workspaceLabel = user ? 'Open workspace' : 'Create workspace'

  useLayoutEffect(() => {
    const section = window.location.hash.slice(1)
    if (['instrument', 'features', 'product', 'start'].includes(section)) {
      document.getElementById(section)?.scrollIntoView({ behavior: 'instant' })
    }
  }, [])

  return (
    <MotionConfig reducedMotion="user">
      <div className="research-landing signature-landing" inert={entry.active}>
        <LandingNav signedIn={!!user} />
        <main id="main" tabIndex={-1}>
          <section className="signature-hero field-theme">
            <div className="research-bound signature-editorial">
              <div>
                <p className="research-kicker">The personal research workspace</p>
                <h1>Start with a question.<br /> <em>Follow the thread.</em></h1>
              </div>
              <div className="signature-hero-aside">
                <p>Turn a question into an investigation. Keep the context you’ll need when you return.</p>
                <div className="research-actions">
                  <Link className="btn primary" to={workspace}>
                    {workspaceLabel} <ArrowRight size={17} aria-hidden="true" />
                  </Link>
                  <a className="signature-explore" href="#instrument">
                    Follow the investigation <ArrowDown size={16} aria-hidden="true" />
                  </a>
                </div>
              </div>
            </div>
          </section>
          <div className="narrative-field field-theme">
            <ResearchConstellation />
            <ResearchStory />
          </div>
          <WorkspacePreview key={previewRun} signedIn={!!user} />
          <section className="research-closing field-theme" id="start">
            <div className="research-bound closing-layout closing-invitation">
              <div>
                <h2>What are you curious about?</h2>
                <div className="research-actions">
                  <Link className="btn primary" to={workspace}>
                    {workspaceLabel} <ArrowRight size={17} aria-hidden="true" />
                  </Link>
                  {!user && <Link className="btn secondary" to="/login">Log in</Link>}
                </div>
              </div>
              <button type="button" className="closing-return chapter-link" onClick={() => {
                setPreviewRun((run) => run + 1)
                requestAnimationFrame(() => {
                  document.getElementById('sample-workspace-title')?.focus({ preventScroll: true })
                  document.getElementById('product')?.scrollIntoView()
                })
              }}>
                Reopen the sample project <ArrowRight size={15} aria-hidden="true" />
              </button>
            </div>
          </section>
        </main>
        <footer className="research-bound research-footer field-theme">
          <Brand />
          <nav aria-label="Footer navigation">
            <a href="#instrument">Constellation</a>
            <a href="#features">Research map</a>
            <a href="#product">Product overview</a>
            <a href={repository}><Github size={16} aria-hidden="true" /> GitHub</a>
          </nav>
        </footer>
      </div>
      <SignatureEntry active={entry.active} skip={() => entry.finish(true)} onExit={entry.focusAfterEntry} />
    </MotionConfig>
  )
}
