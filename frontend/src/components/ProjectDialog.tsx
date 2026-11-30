import { useRef, useState } from 'react'
import { Button } from './ui/button'
import { Dialog } from './UI'
import { ProjectForm } from './ProjectForm'
import { api } from '../lib/session'
import type { Project } from '../lib/api'

export type ProjectAction = { kind: 'create' } | { kind: 'edit' | 'delete'; project: Project }

export function ProjectDialog({
  action,
  close,
  saved,
  returnFocus,
}: {
  action: ProjectAction
  close: () => void
  saved: (project: Project | undefined) => Promise<void>
  returnFocus?: HTMLElement | null
}) {
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const locked = useRef(false)
  const title =
    action.kind === 'delete'
      ? 'Delete project'
      : action.kind === 'edit'
        ? 'Edit project'
        : 'Create project'
  const description =
    action.kind === 'delete'
      ? '“' + action.project.name + '” will be permanently removed from your workspace.'
      : action.kind === 'edit'
        ? 'Update the name or context for this investigation.'
        : 'Give your investigation a name you’ll recognize later.'
  const cancel = (
    <Button
      data-initial-focus={action.kind === 'delete' || undefined}
      variant="outline"
      type="button"
      disabled={busy}
      onClick={close}
    >
      Cancel
    </Button>
  )
  return (
    <Dialog
      title={title}
      description={description}
      close={close}
      busy={busy}
      returnFocus={returnFocus}
    >
      {action.kind === 'delete' ? (
        <form
          onSubmit={async (event) => {
            event.preventDefault()
            if (locked.current) return
            locked.current = true
            setBusy(true)
            setError('')
            try {
              await api('/projects/' + action.project.id, 'DELETE')
              await saved(undefined)
            } catch (error) {
              setError((error as Error).message)
            } finally {
              locked.current = false
              setBusy(false)
            }
          }}
        >
          {error && (
            <p role="alert" className="error form-error">
              {error}
            </p>
          )}
          <div className="actions form-actions">
            {cancel}
            <Button type="submit" variant="destructive" disabled={busy}>
              {busy ? 'Deleting project…' : title}
            </Button>
          </div>
        </form>
      ) : (
        <ProjectForm
          initial={action.kind === 'edit' ? action.project : undefined}
          label={action.kind === 'edit' ? 'Save changes' : title}
          cancel={cancel}
          pendingChanged={setBusy}
          submit={async (values) => {
            const project =
              action.kind === 'edit'
                ? await api<Project>('/projects/' + action.project.id, 'PATCH', values)
                : await api<Project>('/projects', 'POST', values)
            await saved(project)
          }}
        />
      )}
    </Dialog>
  )
}
