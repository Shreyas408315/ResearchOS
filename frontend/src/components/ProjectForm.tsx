import { useRef, useState, type ReactNode } from 'react'
import { useForm } from 'react-hook-form'
import { zodResolver } from '@hookform/resolvers/zod'
import { z } from 'zod'
import { Button } from './ui/button'
import { Field } from './UI'
import type { ProjectInput } from '../lib/api'

const schema = z.object({
  name: z.string().trim().min(1, 'Enter a project name.').max(160),
  description: z.string().trim().max(4000),
})

export function ProjectForm({
  initial,
  submit,
  cancel,
  pendingChanged,
  label = 'Create project',
}: {
  initial?: ProjectInput
  submit: (values: ProjectInput) => Promise<void>
  cancel?: ReactNode
  pendingChanged?: (pending: boolean) => void
  label?: string
}) {
  const locked = useRef(false)
  const [error, setError] = useState('')
  const {
    register,
    handleSubmit,
    formState: { errors },
  } = useForm<ProjectInput>({
    resolver: zodResolver(schema),
    defaultValues: { name: initial?.name ?? '', description: initial?.description ?? '' },
  })
  const [busy, setBusy] = useState(false)
  return (
    <form
      className="project-form"
      noValidate
      onSubmit={handleSubmit(async (values) => {
        if (locked.current) return
        locked.current = true
        setBusy(true)
        pendingChanged?.(true)
        setError('')
        try {
          await submit(values)
        } catch (error) {
          setError((error as Error).message)
        } finally {
          locked.current = false
          setBusy(false)
          pendingChanged?.(false)
        }
      })}
    >
      <Field label="Project name" error={errors.name?.message}>
        {(id, hint) => (
          <input
            id={id}
            data-initial-focus
            aria-describedby={hint}
            aria-invalid={!!errors.name}
            required
            maxLength={160}
            autoComplete="off"
            readOnly={busy}
            {...register('name')}
          />
        )}
      </Field>
      <Field
        label="Description (optional)"
        error={errors.description?.message}
        help="Keep the question and the context you’ll need when you return."
      >
        {(id, hint) => (
          <textarea
            id={id}
            aria-describedby={hint}
            aria-invalid={!!errors.description}
            rows={5}
            placeholder="What are you trying to understand?"
            maxLength={4000}
            readOnly={busy}
            {...register('description')}
          />
        )}
      </Field>
      {error && (
        <p role="alert" className="error form-error">
          {error}
        </p>
      )}
      <div className="actions form-actions">
        {cancel}
        <Button type="submit" disabled={busy}>
          {busy ? 'Saving project…' : label}
        </Button>
      </div>
    </form>
  )
}
