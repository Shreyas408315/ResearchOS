import { useRef, useState } from 'react'
import { Link, Navigate, useLocation, useNavigate } from 'react-router-dom'
import { useForm, useWatch } from 'react-hook-form'
import { z } from 'zod'
import { zodResolver } from '@hookform/resolvers/zod'
import { ArrowRight, ArrowUpRight, Eye, EyeOff, Folder } from 'lucide-react'
import { toast } from 'sonner'
import { Button } from '../components/ui/button'
import { Brand, Field, ThemeToggle } from '../components/UI'
import { ApiError, request } from '../lib/api'
import { signIn, useSession } from '../lib/session'
import { sampleInvestigation } from '../features/workspace-preview/samples'
import { readQuestion } from '../lib/projectQuestion'

function authSchema(registerMode: boolean) {
  return z
    .object({
      email: z.string().trim().pipe(z.email('Enter a valid email address.').max(254)),
      password: z
        .string()
        .min(
          registerMode ? 12 : 1,
          registerMode ? 'Use at least 12 characters.' : 'Enter your password.',
        )
        .max(128, 'Use 128 characters or fewer.'),
      full_name: registerMode
        ? z.string().trim().min(1, 'Enter your full name.').max(120, 'Use 120 characters or fewer.')
        : z.string().optional(),
      confirm: z.string().optional(),
    })
    .refine((values) => !registerMode || values.password === values.confirm, {
      path: ['confirm'],
      message: 'Passwords must match.',
    })
}

type FormField = {
  name: 'full_name' | 'email' | 'password' | 'confirm'
  label: string
  type: string
  auto: string
}

const safeDestination = /^\/(dashboard|profile|projects(?:\/(?:new|[0-9a-f-]{36}))?)$/i

export default function Auth({ registerMode = false }: { registerMode?: boolean }) {
  const navigate = useNavigate()
  const location = useLocation()
  const { user } = useSession()
  const locked = useRef(false)
  const [busy, setBusy] = useState(false)
  const [shown, setShown] = useState({ password: false, confirm: false })
  const [error, setError] = useState('')
  const next =
    typeof location.state?.from === 'string' && safeDestination.test(location.state.from)
      ? location.state.from
      : '/dashboard'
  const carriedEmail = location.state?.registeredEmail ?? location.state?.emailDraft
  const question = next === '/projects/new' ? readQuestion(location.state?.question) : ''
  const {
    register,
    control,
    handleSubmit,
    setError: setFieldError,
    formState: { errors },
  } = useForm({
    resolver: zodResolver(authSchema(registerMode)),
    defaultValues: {
      email: typeof carriedEmail === 'string' ? carriedEmail : '',
    },
  })
  const emailDraft = useWatch({ control, name: 'email' })
  if (user) return <Navigate to={next} state={question ? { question } : undefined} replace />
  const fields: FormField[] = [
    ...(registerMode
      ? [{ name: 'full_name' as const, label: 'Full name', type: 'text', auto: 'name' }]
      : []),
    { name: 'email', label: 'Email address', type: 'email', auto: 'email' },
    {
      name: 'password',
      label: 'Password',
      type: 'password',
      auto: registerMode ? 'new-password' : 'current-password',
    },
    ...(registerMode
      ? [
          {
            name: 'confirm' as const,
            label: 'Confirm password',
            type: 'password',
            auto: 'new-password',
          },
        ]
      : []),
  ]
  return (
    <div className="auth-page">
      <header className="public-nav wrap">
        <Brand />
        <ThemeToggle />
      </header>
      <main id="main" className="auth-layout" tabIndex={-1}>
        <div className="auth-card">
          <h1>{registerMode ? 'Create your workspace' : 'Welcome back'}</h1>
          <p>
            {question
              ? 'Your question will be waiting in the project draft.'
              : registerMode
                ? 'Set up an account for your research projects.'
                : 'Log in to pick up your research where you left off.'}
          </p>
          {location.state?.registeredEmail && (
            <output className="notice">Account created. Log in to open your workspace.</output>
          )}
          <form
            noValidate
            onSubmit={handleSubmit(
              async (values) => {
                if (locked.current) return
                locked.current = true
                setBusy(true)
                setError('')
                try {
                  if (registerMode) {
                    await request('/auth/register', 'POST', {
                      full_name: values.full_name,
                      email: values.email,
                      password: values.password,
                    })
                    try {
                      await signIn(values.email, values.password)
                      toast.success('Your workspace is ready.')
                    } catch {
                      navigate('/login', {
                        replace: true,
                        state: { registeredEmail: values.email, from: next, question },
                      })
                    }
                  } else {
                    await signIn(values.email, values.password)
                    toast.success('You’re logged in.')
                  }
                } catch (error) {
                  if (registerMode && error instanceof ApiError && error.status === 409) {
                    setFieldError('email', { message: error.message })
                    document.querySelector<HTMLInputElement>('input[name="email"]')?.focus()
                  } else {
                    setError((error as Error).message)
                  }
                } finally {
                  locked.current = false
                  setBusy(false)
                }
              },
              () => setError(''),
            )}
          >
            {fields.map(({ name, label, type, auto }) => {
              const secret = name === 'password' || name === 'confirm' ? name : null
              return (
                <Field
                  key={name}
                  label={label}
                  error={errors[name]?.message}
                  help={
                    registerMode && name === 'password' ? 'Use 12 to 128 characters.' : undefined
                  }
                >
                  {(id, hint) => {
                    const input = (
                      <input
                        id={id}
                        type={secret && shown[secret] ? 'text' : type}
                        autoComplete={auto}
                        spellCheck={false}
                        autoCapitalize={name === 'full_name' ? 'words' : 'none'}
                        aria-invalid={!!errors[name]}
                        aria-describedby={hint}
                        readOnly={busy}
                        {...register(name)}
                      />
                    )
                    return secret ? (
                      <div className="password-input">
                        {input}
                        <button
                          type="button"
                          className="icon-btn"
                          aria-controls={id}
                          aria-label={(shown[secret] ? 'Hide ' : 'Show ') + label.toLowerCase()}
                          onClick={() => setShown({ ...shown, [secret]: !shown[secret] })}
                        >
                          {shown[secret] ? (
                            <EyeOff aria-hidden="true" />
                          ) : (
                            <Eye aria-hidden="true" />
                          )}
                        </button>
                      </div>
                    ) : (
                      input
                    )
                  }}
                </Field>
              )
            })}
            {error && (
              <p role="alert" className="error form-error">
                {error}
              </p>
            )}
            <Button type="submit" className="full" disabled={busy}>
              {busy
                ? registerMode
                  ? 'Creating account…'
                  : 'Logging in…'
                : registerMode
                  ? 'Create account'
                  : 'Log in'}
              {!busy && <ArrowRight size={17} aria-hidden="true" />}
            </Button>
          </form>
          <p className="auth-switch">
            {registerMode ? 'Already have an account?' : 'New to ResearchOS?'}{' '}
            <Link
              state={{ from: next, emailDraft, question }}
              to={registerMode ? '/login' : '/register'}
            >
              {registerMode ? 'Log in' : 'Create an account'}
            </Link>
          </p>
        </div>
        <aside className="auth-context field-theme auth-field-study">
          <img
            className="auth-field-image"
            src="/coastal-field-study.webp"
            alt=""
            width="1440"
            height="960"
          />
          <div>
            <p className="auth-context-label">Research workspace</p>
            <h2>{registerMode ? 'Start with one question.' : 'Return to your investigations.'}</h2>
          </div>
          {registerMode ? (
            <figure className="auth-example">
              <figcaption>
                <Folder size={18} aria-hidden="true" /> Example project
              </figcaption>
              <strong>{sampleInvestigation.name}</strong>
              <p>{sampleInvestigation.question}</p>
            </figure>
          ) : (
            <div className="auth-visit">
              <p>Your projects and research context are saved to your account.</p>
              <Link to="/#product">
                Explore the sample workspace <ArrowUpRight size={16} aria-hidden="true" />
              </Link>
            </div>
          )}
        </aside>
      </main>
    </div>
  )
}
