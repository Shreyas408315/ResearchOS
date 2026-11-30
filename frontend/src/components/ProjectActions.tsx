import { useState, type RefObject } from 'react'
import { useNavigate } from 'react-router-dom'
import { toast } from 'sonner'
import { useProjectCache } from '../lib/projects'
import { useSession } from '../lib/session'
import { saveOnboarding } from '../lib/onboarding'
import { ProjectDialog, type ProjectAction } from './ProjectDialog'

export function useProjectActions(onDelete?: () => void) {
  const navigate = useNavigate()
  const owner = useSession().user!.id
  const updateCache = useProjectCache()
  const [selected, setSelected] = useState<{ action: ProjectAction; opener?: HTMLElement | null }>()
  const open = (action: ProjectAction, opener?: RefObject<HTMLButtonElement | null>) => {
    setSelected({ action, opener: opener?.current })
  }
  const dialog = selected && (
    <ProjectDialog
      action={selected.action}
      returnFocus={selected.opener}
      close={() => setSelected(undefined)}
      saved={async (project) => {
        const action = selected.action
        await updateCache(project?.id ?? ('project' in action ? action.project.id : ''), project)
        setSelected(undefined)
        if (action.kind === 'create' && project) {
          saveOnboarding(owner, 'complete')
          toast.success('Project created.')
          navigate('/projects/' + project.id)
        } else if (action.kind === 'edit') {
          toast.success('Changes saved.')
        } else if (action.kind === 'delete') {
          toast.success('Project deleted.')
          onDelete?.()
        }
      }}
    />
  )
  return { open, dialog }
}
