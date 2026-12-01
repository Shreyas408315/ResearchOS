const key = (owner: string) => 'researchos.recent-workspace.v1.' + owner

export function readRecentWorkspace(owner: string) {
  try {
    return localStorage.getItem(key(owner))
  } catch {
    return null
  }
}

export function rememberWorkspace(owner: string, project: string) {
  try {
    localStorage.setItem(key(owner), project)
  } catch {
    // Workspace navigation remains available without storage.
  }
}
