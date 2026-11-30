import { useEffect, useRef, useState } from 'react'
import { Link, useLocation, useNavigate } from 'react-router-dom'
import { ArrowDown, ArrowRight, Compass, Github, Network, PenLine } from 'lucide-react'
import { MotionConfig, useScroll } from 'motion/react'
import { Brand, Field } from '../components/UI'
import { Button } from '../components/ui/button'
import { LandingNav, repository } from '../features/landing/LandingNav'
import { ResearchStory } from '../features/landing/ResearchStory'
import { SignatureEntry, useSignatureEntry } from '../features/landing/SignatureEntry'
import { ResearchInstrument } from '../features/visualization/ResearchInstrument'
import { WorkspacePreview } from '../features/workspace-preview/WorkspacePreview'
import { sampleInvestigation } from '../features/workspace-preview/samples'
import { questionLimit, readQuestion } from '../lib/projectQuestion'
import { useSession } from '../lib/session'
import '../features/landing/landing.css'
import '../features/landing/signature.css'
import '../features/landing/field-journal.css'

const chapters = [
  { href: '#start', label: 'Bring your own question', Icon: PenLine },
  { href: '#features', label: 'Explore the research map', Icon: Network },
  { href: '#instrument', label: 'Use the 3D instrument', Icon: Compass },
]

export default function Landing() {
  const { user } = useSession()
  const entry = useSignatureEntry()
  const { hash } = useLocation()
  const navigate = useNavigate()
  const field = useRef<HTMLElement>(null)
  const { scrollYProgress } = useScroll({ target: field, offset: ['start end', 'end start'] })
  const workspace = user ? '/dashboard' : '/register'
  const workspaceLabel = user ? 'Open workspace' : 'Create workspace'
  const [previewRun, setPreviewRun] = useState(0)

  useEffect(() => {
    const section = hash.slice(1)
    if (['instrument', 'features', 'product', 'start'].includes(section)) {
      document.getElementById(section)?.scrollIntoView()
    }
  }, [hash])

  function openSample() {
    setPreviewRun((run) => run + 1)
    requestAnimationFrame(() => {
      document.getElementById('sample-workspace-title')?.focus({ preventScroll: true })
      document.getElementById('product')?.scrollIntoView()
    })
  }

  return (
    <MotionConfig reducedMotion="user">
      <div className="research-landing signature-landing field-journal" inert={entry.active}>
        <LandingNav signedIn={!!user} />
        <main id="main" tabIndex={-1}>
          <section className="research-bound journal-hero">
            <div className="signature-editorial journal-intro">
              <p className="research-kicker">Personal research workspace</p>
              <h1>
                Start with
                <br /> <em>a question.</em>
              </h1>
              <p className="journal-lede">
                Give each investigation a home. Keep the question, what you find, and what comes
                next together.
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
            <figure className="journal-cover">
              <img
                src="/coastal-field-study.webp"
                width="1440"
                height="960"
                alt="Waves breaking against a mist-covered, forested coastline"
                fetchPriority="high"
              />
              <figcaption className="field-theme">
                <div>
                  <p>Sample investigation</p>
                  <strong>{sampleInvestigation.question}</strong>
                </div>
                <button className="icon-btn" type="button" onClick={openSample}>
                  <ArrowRight size={18} aria-hidden="true" />
                  <span className="sr-only">Explore this project</span>
                </button>
              </figcaption>
            </figure>
            <nav className="journal-index" aria-label="Explore ResearchOS">
              {chapters.map(({ href, label, Icon }) => (
                <a key={href} href={href}>
                  <Icon size={17} aria-hidden="true" />
                  {label}
                  <ArrowDown size={15} aria-hidden="true" />
                </a>
              ))}
            </nav>
          </section>
          <WorkspacePreview key={previewRun} signedIn={!!user} />
          <ResearchStory />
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
                  Change one thing.
                  <br /> See what follows.
                </h2>
                <p>
                  Try the method on a torus knot. Change one winding count, hold the other steady,
                  and compare the shape.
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
          <section
            className="research-bound closing-layout journal-invitation"
            id="start"
            aria-labelledby="question-heading"
          >
            <div>
              <h2 id="question-heading">What are you curious about?</h2>
              <p>
                Bring a question into your workspace. You can name the project and add context
                before saving it.
              </p>
            </div>
            <form
              onSubmit={(event) => {
                event.preventDefault()
                const question = readQuestion(new FormData(event.currentTarget).get('question'))
                navigate(user ? '/projects/new' : '/register', {
                  state: { from: '/projects/new', question },
                })
              }}
            >
              <Field label="Research question (optional)">
                {(id) => (
                  <textarea
                    id={id}
                    name="question"
                    rows={3}
                    maxLength={questionLimit}
                    placeholder="What do you want to find out?"
                  />
                )}
              </Field>
              <Button type="submit">
                Start an investigation <ArrowRight size={17} aria-hidden="true" />
              </Button>
            </form>
          </section>
        </main>
        <footer className="journal-footer">
          <div className="research-bound research-footer">
            <Brand />
            <nav aria-label="Footer navigation">
              <a href="#product">Product overview</a>
              <a href="#features">Research map</a>
              <a href="#instrument">Instrument</a>
              <a href={repository}>
                <Github size={16} aria-hidden="true" /> GitHub
              </a>
            </nav>
          </div>
        </footer>
      </div>
      <SignatureEntry
        active={entry.active}
        skip={() => entry.finish(true)}
        onExit={entry.focusAfterEntry}
      />
    </MotionConfig>
  )
}
