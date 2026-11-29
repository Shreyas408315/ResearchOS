import { Button } from './ui/button'
import { useForm } from 'react-hook-form'
import { useMutation } from '@tanstack/react-query'
import { zodResolver } from '@hookform/resolvers/zod'
import { z } from 'zod'
import { Dialog, Field } from './UI'
import { api } from '../lib/session'
import type { Project, ProjectInput } from '../lib/api'

export type ProjectAction = { kind: 'create' } | { kind: 'edit' | 'delete'; project: Project }
const schema = z.object({
  name: z.string().trim().min(1, 'Enter a project name.').max(160),
  description: z.string().trim().max(4000),
})

export function ProjectDialog({
  action,
  close,
  saved,
}: {
  action: ProjectAction
  close: () => void
  saved: () => void
}) {
  const existing = 'project' in action ? action.project : undefined
  const {
    register,
    handleSubmit,
    formState: { errors },
  } = useForm<ProjectInput>({
    resolver: zodResolver(schema),
    defaultValues: { name: existing?.name || '', description: existing?.description || '' },
  })
  const mutation = useMutation({
    mutationFn: (values?: ProjectInput) => {
      if (action.kind === 'create') return api('/projects', 'POST', values)
      return api(
        '/projects/' + action.project.id,
        action.kind === 'edit' ? 'PATCH' : 'DELETE',
        values,
      )
    },
    onSuccess: saved,
  })
  const removing = action.kind === 'delete'
  const title = removing ? 'Delete project' : existing ? 'Edit project' : 'Create project'
  return (
    <Dialog title={title} close={close} busy={mutation.isPending}>
      <form
        noValidate
        onSubmit={
          removing
            ? (e) => {
                e.preventDefault()
                mutation.mutate(undefined)
              }
            : handleSubmit((values) => mutation.mutate(values))
        }
      >
        {removing ? (
          <p>
            Delete <strong>{existing?.name}</strong> from your workspace? This action is permanent.
          </p>
        ) : (
          <>
            <Field label="Project name" error={errors.name?.message}>
              {(id, hint) => (
                <input
                  data-initial-focus
                  id={id}
                  aria-describedby={hint}
                  aria-invalid={!!hint}
                  maxLength={160}
                  {...register('name')}
                />
              )}
            </Field>
            <Field label="Description (optional)" error={errors.description?.message}>
              {(id, hint) => (
                <textarea
                  id={id}
                  aria-describedby={hint}
                  rows={4}
                  maxLength={4000}
                  {...register('description')}
                />
              )}
            </Field>
          </>
        )}
        {mutation.error && (
          <p role="alert" className="error">
            {mutation.error.message}
          </p>
        )}
        <div className="actions justify-end">
          <Button
            data-initial-focus={removing || undefined}
            variant="outline"
            type="button"
            disabled={mutation.isPending}
            onClick={close}
          >
            Cancel
          </Button>
          <Button
            type="submit"
            variant={removing ? 'destructive' : 'default'}
            disabled={mutation.isPending}
          >
            {mutation.isPending ? 'Saving…' : existing && !removing ? 'Save changes' : title}
          </Button>
        </div>
      </form>
    </Dialog>
  )
}
