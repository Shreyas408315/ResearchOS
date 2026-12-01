import { useRef, useState } from 'react'
import { ArrowRight, Check, Folder, ScanSearch } from 'lucide-react'
import { useNavigate } from 'react-router-dom'
import { toast } from 'sonner'
import { api } from '../lib/session'
import { useProjectCache } from '../lib/projects'
import { saveOnboarding, type OnboardingStep } from '../lib/onboarding'
import type { Project } from '../lib/api'
import { Button } from './ui/button'
import { ProjectForm } from './ProjectForm'
import { sampleInvestigation } from '../features/workspace-preview/samples'

const steps = ['Welcome', 'Projects', 'First project']
const copy = {
  welcome: {
    title: 'Welcome to ResearchOS',
    description:
      'Give each investigation a home. Keep the question and its context together so you can pick up where you left off.',
  },
  concept: {
    title: 'One question, one project',
    description:
      'A project starts with a name and a description. Use the description to capture what you’re looking into and what you want to find out.',
  },
  project: {
    title: 'Create your first project',
    description: 'Start with a question you want to explore. You can refine the details anytime.',
  },
}

export function Onboarding({
  owner,
  step,
  setStep,
}: {
  owner: string
  step: Exclude<OnboardingStep, 'complete'>
  setStep: (step: OnboardingStep) => void
}) {
  const navigate = useNavigate()
  const cache = useProjectCache()
  const heading = useRef<HTMLHeadingElement>(null)
  const [busy, setBusy] = useState(false)
  const [useExample, setUseExample] = useState(false)
  const index = step === 'welcome' ? 0 : step === 'concept' ? 1 : 2
  const change = (next: OnboardingStep) => {
    saveOnboarding(owner, next)
    setStep(next)
    requestAnimationFrame(() => {
      if (heading.current) heading.current.focus()
      else document.getElementById('main')?.focus()
    })
  }
  return (
    <section className="onboarding" aria-labelledby="onboarding-title">
      <div className="onboarding-rail research-cover field-theme">
        <p className="workspace-kicker">Workspace setup</p>
        <ol aria-label="Workspace setup progress">
          {steps.map((label, i) => (
            <li key={label} aria-current={i === index ? 'step' : undefined}>
              <span className="step-dot" aria-hidden="true">
                {i < index ? <Check size={13} /> : i + 1}
              </span>
              <span>{label}</span>
            </li>
          ))}
        </ol>
      </div>
      <div className="onboarding-content">
        <p className="step-caption">
          Step {index + 1} of {steps.length}
        </p>
        <div className="onboarding-step-copy" key={step}>
          <h1 id="onboarding-title" ref={heading} tabIndex={-1}>
            {copy[step].title}
          </h1>
          <p>{copy[step].description}</p>
        </div>
        {step === 'welcome' && (
          <div className="onboarding-value">
            <span className="project-symbol"><ScanSearch size={18} aria-hidden="true" /></span>
            <p>Start with a research question. You’ll be able to find the project by name or by what you wrote about it.</p>
          </div>
        )}
        {step === 'concept' && (
          <div className="onboarding-example">
            <span className="project-symbol">
              <Folder size={18} aria-hidden="true" />
            </span>
            <div>
              <strong>{sampleInvestigation.name}</strong>
              <p>{sampleInvestigation.question}</p>
              <button type="button" className="text-button" onClick={() => {
                setUseExample(true)
                change('project')
              }}>Try this example</button>
            </div>
          </div>
        )}
        {step === 'project' ? (
          <ProjectForm
            initial={useExample ? { name: sampleInvestigation.name, description: sampleInvestigation.description } : undefined}
            pendingChanged={setBusy}
            cancel={
              <Button
                variant="outline"
                type="button"
                disabled={busy}
                onClick={() => change('concept')}
              >
                Back
              </Button>
            }
            submit={async (values) => {
              const project = await api<Project>('/projects', 'POST', values)
              await cache(project.id, project)
              saveOnboarding(owner, 'complete')
              toast.success('Your first project is ready.')
              navigate('/projects/' + project.id, { replace: true })
            }}
          />
        ) : (
          <div className="actions onboarding-actions">
            <Button onClick={() => {
              setUseExample(false)
              change(step === 'welcome' ? 'concept' : 'project')
            }}>
              {step === 'welcome' ? 'Continue' : 'Start a project'}{' '}
              <ArrowRight size={16} aria-hidden="true" />
            </Button>
            {step === 'welcome' && (
              <Button variant="outline" onClick={() => change('project')}>
                Go to project setup
              </Button>
            )}
            {step === 'concept' && (
              <Button variant="outline" onClick={() => change('welcome')}>Back</Button>
            )}
          </div>
        )}
        <button
          className="text-button skip-setup"
          type="button"
          disabled={busy}
          onClick={() => change('complete')}
        >
          Skip setup
        </button>
      </div>
    </section>
  )
}
