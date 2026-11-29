import { useState } from 'react'
import { Link, Navigate, useLocation, useNavigate } from 'react-router-dom'
import { useForm } from 'react-hook-form'
import { z } from 'zod'
import { zodResolver } from '@hookform/resolvers/zod'
import { Button } from '../components/ui/button'
import { KeyRound } from 'lucide-react'
import { motion, useReducedMotion } from 'motion/react'
import { Brand, Field, ThemeToggle } from '../components/UI'
import { request } from '../lib/api'
import { signIn, useSession } from '../lib/session'

function authSchema(registerMode: boolean) {
  return z
    .object({
      email: z.email('Enter a valid email address.').max(254),
      password: z
        .string()
        .min(
          registerMode ? 12 : 1,
          registerMode ? 'Use at least 12 characters.' : 'Enter your password.',
        )
        .max(128),
      full_name: registerMode
        ? z.string().trim().min(1, 'Enter your full name.').max(120)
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

export default function Auth({ registerMode = false }: { registerMode?: boolean }) {
  const reduced = useReducedMotion()
  const navigate = useNavigate()
  const location = useLocation()
  const { user } = useSession()
  const [error, setError] = useState('')
  const {
    register,
    handleSubmit,
    formState: { errors, isSubmitting },
  } = useForm({
    resolver: zodResolver(authSchema(registerMode)),
  })
  const next = ['/projects', '/profile', '/dashboard'].includes(location.state?.from)
    ? location.state.from
    : '/dashboard'
  if (user) return <Navigate to={next} replace />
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
      <motion.main
        id="main"
        className="auth-card"
        initial={reduced ? false : { opacity: 0.9, y: 4 }}
        animate={{ opacity: 1, y: 0 }}
        transition={{ duration: 0.16 }}
      >
        <span className="feature-icon">
          <KeyRound />
        </span>
        <h1>{registerMode ? 'Create your workspace' : 'Welcome back'}</h1>
        <p>
          {registerMode
            ? 'Start with an account for your research projects.'
            : 'Log in to your ResearchOS workspace.'}
        </p>
        {location.state?.registered && (
          <p role="status" className="notice">
            Account created. Log in to open your workspace.
          </p>
        )}
        <form
          noValidate
          onSubmit={handleSubmit(async (values) => {
            setError('')
            try {
              if (registerMode) {
                await request('/auth/register', 'POST', {
                  full_name: values.full_name,
                  email: values.email,
                  password: values.password,
                })
                navigate('/login', { replace: true, state: { registered: true, from: next } })
              } else {
                await signIn(values.email, values.password)
                navigate(next, { replace: true })
              }
            } catch (err) {
              setError((err as Error).message)
            }
          })}
        >
          {fields.map((field) => {
            const name = field.name
            const message = errors[name]?.message
            return (
              <Field key={name} label={field.label} error={message}>
                {(id, hint) => (
                  <input
                    id={id}
                    type={field.type}
                    autoComplete={field.auto}
                    aria-invalid={!!message}
                    aria-describedby={hint}
                    placeholder={
                      field.name === 'password' && registerMode
                        ? 'At least 12 characters'
                        : undefined
                    }
                    {...register(name)}
                  />
                )}
              </Field>
            )
          })}
          {error && (
            <p role="alert" className="error">
              {error}
            </p>
          )}
          <Button type="submit" className="full" disabled={isSubmitting}>
            {isSubmitting ? 'Please wait…' : registerMode ? 'Create account' : 'Log in'}
          </Button>
        </form>
        <p className="auth-switch">
          {registerMode ? 'Already have an account?' : 'New to ResearchOS?'}{' '}
          <Link state={{ from: next }} to={registerMode ? '/login' : '/register'}>
            {registerMode ? 'Log in' : 'Create an account'}
          </Link>
        </p>
      </motion.main>
    </div>
  )
}
