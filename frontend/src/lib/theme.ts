import { useSyncExternalStore } from 'react'

type Theme = 'light' | 'dark' | 'system'
const key = 'researchos-theme'
const media = window.matchMedia?.('(prefers-color-scheme: dark)')
const listeners = new Set<() => void>()

function read(): Theme {
  try {
    const value = localStorage.getItem(key)
    if (value === 'light' || value === 'dark') return value
  } catch {
    // System is the default if storage is unavailable.
  }
  return 'system'
}

let preference = read()
export function activeTheme(theme: Theme) {
  return theme === 'system' ? (media?.matches ? 'dark' : 'light') : theme
}

function apply() {
  document.documentElement.dataset.theme = activeTheme(preference)
  for (const listener of listeners) listener()
}

apply()
media?.addEventListener('change', apply)
window.addEventListener('storage', (event) => {
  if (event.key !== key && event.key !== null) return
  preference = read()
  apply()
})

export function setTheme(theme: Theme) {
  preference = theme
  try {
    localStorage.setItem(key, theme)
  } catch {
    // Preserve the selection during this visit.
  }
  apply()
}

function subscribe(listener: () => void) {
  listeners.add(listener)
  return () => {
    listeners.delete(listener)
  }
}

export function useThemePreference() {
  return useSyncExternalStore(subscribe, () => preference)
}

export function useActiveTheme() {
  return useSyncExternalStore(subscribe, () => activeTheme(preference))
}
