import { useLayoutEffect, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { ArrowDown, ArrowRight, Github } from 'lucide-react'
import { MotionConfig, useMotionValue } from 'motion/react'
import { Brand } from '../components/UI'
import { LandingNav, repository } from '../features/landing/LandingNav'
import { FeaturedProjects } from '../features/landing/FeaturedProjects'
import { ResearchStory } from '../features/landing/ResearchStory'
import { SignatureEntry, useSignatureEntry } from '../features/landing/SignatureEntry'
import { ResearchConstellation, type RendererMode } from '../features/visualization/ResearchConstellation'
import { ConstellationProjection } from '../features/visualization/ConstellationProjection'
import { ConstellationField } from '../features/visualization/ConstellationField'
import { WorkspacePreview } from '../features/workspace-preview/WorkspacePreview'
import { sampleInvestigation, type FeaturedSampleId } from '../features/workspace-preview/samples'
import { useLandingStory } from '../features/landing/useLandingStory'
import { useSession } from '../lib/session'
import '../features/landing/landing.css'
import '../features/landing/signature.css'
import '../features/landing/constellation.css'

export default function Landing() {
  const { user } = useSession()
  const main = useRef<HTMLElement>(null)
  const story = useLandingStory(main)
  const [mode, setMode] = useState<RendererMode>('loading')
  const entry = useSignatureEntry(!story.pinned || mode !== 'loading')
  const yaw = useMotionValue(0)
  const [menu, setMenu] = useState(false)
  const [sample, setSample] = useState<FeaturedSampleId>(sampleInvestigation.id)
  const [inspected, setInspected] = useState(2)
  const [preview, setPreview] = useState<{ id: FeaturedSampleId; visit: number }>({
    id: sampleInvestigation.id,
    visit: 0,
  })
  const workspace = user ? '/dashboard' : '/register'
  const workspaceLabel = user ? 'Open workspace' : 'Create workspace'

  useLayoutEffect(() => {
    if (!preview.visit) return
    const frame = requestAnimationFrame(() => {
      document.getElementById('sample-workspace-title')?.focus({ preventScroll: true })
      document.getElementById('product')?.scrollIntoView()
    })
    return () => cancelAnimationFrame(frame)
  }, [preview.visit])

  function openSample(id: FeaturedSampleId) {
    setPreview((current) => ({ id, visit: current.visit + 1 }))
  }

  return (
    <MotionConfig reducedMotion="user">
      <div className="research-landing signature-landing field-theme" inert={entry.active}>
        <LandingNav signedIn={!!user} section={story.section} open={menu} setOpen={setMenu} />
        <main id="main" ref={main} tabIndex={-1}>
          <ConstellationField section={story.section} enabled={story.pinned} menu={menu}
            stage={story.stage} mapProgress={inspected} sample={sample} scrollProgress={story.progress}
            yaw={yaw} mode={mode} onModeChange={setMode} />
          <section className="signature-hero" id="top">
            <div className="research-bound signature-editorial">
              <div className="signature-reading">
                <p className="research-kicker">The personal research workspace</p>
                <h1>Start with a question.<br /> <em>Follow the thread.</em></h1>
                <div className="signature-hero-aside">
                  <p>Give an investigation a home. Save its context, organize your projects, and find your way back to the work.</p>
                  <div className="research-actions">
                    <Link className="btn primary" to={workspace}>
                      {workspaceLabel} <ArrowRight size={17} aria-hidden="true" />
                    </Link>
                    <a className="signature-explore" href="#instrument">
                      Follow the story <ArrowDown size={16} aria-hidden="true" />
                    </a>
                  </div>
                </div>
              </div>
              <div className="hero-poster specimen-field" aria-hidden="true">
                <ConstellationProjection stage={0} />
              </div>
            </div>
          </section>
          <ResearchConstellation stage={story.stage} pinned={story.pinned}
            mode={story.pinned && story.section === 'instrument' ? mode : 'projection'} choose={story.choose}
            rotate={(direction) => yaw.set(Math.max(-0.65, Math.min(0.65, yaw.get() + direction * 0.28)))} />
          <ResearchStory onInspect={setInspected} />
          <FeaturedProjects onPreview={setSample} onOpen={openSample} />
          <WorkspacePreview key={preview.visit} initialProject={preview.id} signedIn={!!user}
            eager={preview.visit > 0} />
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
              <button type="button" className="closing-return chapter-link" onClick={() => openSample(sampleInvestigation.id)}>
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
            <a href="#examples">Featured projects</a>
            <a href="#product">Product overview</a>
            <a href={repository}><Github size={16} aria-hidden="true" /> GitHub</a>
          </nav>
        </footer>
      </div>
      <SignatureEntry active={entry.active} skip={() => entry.finish(true)} onExit={entry.focusAfterEntry} />
    </MotionConfig>
  )
}
