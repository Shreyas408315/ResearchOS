import { useQuery, useQueryClient } from '@tanstack/react-query'
import type { Project, ProjectInput } from './api'
import { saveOnboarding } from './onboarding'
import { api, useSession } from './session'

const listKey = (owner: string) => ['projects', owner] as const
const detailKey = (owner: string, id: string) => ['project', owner, id] as const

export function useCreateProject() {
  const owner = useSession().user!.id
  const updateCache = useProjectCache()
  return async (values: ProjectInput) => {
    const project = await api<Project>('/projects', 'POST', values)
    await updateCache(project.id, project)
    saveOnboarding(owner, 'complete')
    return project
  }
}

export function useProjects() {
  const owner = useSession().user!.id
  return useQuery({ queryKey: listKey(owner), queryFn: () => api<Project[]>('/projects') })
}

export function useProject(id: string, enabled: boolean) {
  const owner = useSession().user!.id
  return useQuery({
    queryKey: detailKey(owner, id),
    queryFn: () => api<Project | null>('/projects/' + id),
    enabled,
  })
}

export function useProjectCache() {
  const owner = useSession().user!.id
  const client = useQueryClient()
  return async (id: string, project?: Project) => {
    const list = listKey(owner)
    const detail = detailKey(owner, id)
    await Promise.all([
      client.cancelQueries({ queryKey: list, exact: true }),
      client.cancelQueries({ queryKey: detail, exact: true }),
    ])
    client.setQueryData(detail, project ?? null)
    client.setQueryData<Project[]>(list, (previous) => {
      if (!previous) return previous
      const others = previous.filter((item) => item.id !== id)
      return project ? [project, ...others] : others
    })
    void client.invalidateQueries({ queryKey: list })
    if (!project) void client.invalidateQueries({ queryKey: detail, refetchType: 'none' })
  }
}
