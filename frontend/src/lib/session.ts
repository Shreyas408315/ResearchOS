import { useSyncExternalStore } from 'react'
import { QueryClient } from '@tanstack/react-query'
import { ApiError, request, type LoginResult, type User } from './api'

export const queryClient = new QueryClient({
  defaultOptions: { queries: { staleTime: 15000, retry: false }, mutations: { retry: false } },
})
type State = { user: User | null; status: 'loading' | 'ready' | 'error' }
let state: State = { user: null, status: 'loading' }
let token: string | undefined
let inflight: Promise<void> | undefined
const listeners = new Set<() => void>()
const channel =
  typeof BroadcastChannel === 'function' ? new BroadcastChannel('researchos-session') : null

function publish(result?: LoginResult, status: State['status'] = 'ready') {
  if (state.user?.id !== result?.user.id) queryClient.clear()
  token = result?.access_token
  state = { user: result?.user ?? null, status }
  listeners.forEach((listener) => listener())
}

function subscribe(listener: () => void) {
  listeners.add(listener)
  return () => {
    listeners.delete(listener)
  }
}
export function useSession() {
  return useSyncExternalStore(subscribe, () => state)
}

async function sessionLock(work: () => Promise<void>): Promise<void> {
  if (navigator.locks) await navigator.locks.request('researchos-auth', work)
  else await work()
}

export function restore(): Promise<void> {
  if (!inflight) {
    inflight = sessionLock(async () => {
      try {
        publish(await request<LoginResult>('/auth/refresh', 'POST'))
      } catch (error) {
        if (error instanceof ApiError && error.status === 401) publish()
        else {
          publish(undefined, 'error')
          throw error
        }
      }
    }).finally(() => {
      inflight = undefined
    })
  }
  return inflight
}

if (channel)
  channel.onmessage = () => {
    publish(undefined, 'loading')
    void restore().catch(() => {})
  }

export async function signIn(email: string, password: string) {
  await sessionLock(async () => {
    publish(await request<LoginResult>('/auth/login', 'POST', { email, password }))
    channel?.postMessage('changed')
  })
}

export async function signOut() {
  await sessionLock(async () => {
    await request('/auth/logout', 'POST')
    publish()
    channel?.postMessage('changed')
  })
}

export async function withAccess<T>(send: (accessToken?: string) => Promise<T>): Promise<T> {
  const previous = token
  const userId = state.user?.id
  try {
    return await send(previous)
  } catch (error) {
    if (!(error instanceof ApiError) || error.status !== 401) throw error
    if (token === previous) await restore()
    if (!token || state.user?.id !== userId) throw error
    return send(token)
  }
}

export function api<T>(path: string, method = 'GET', data?: unknown): Promise<T> {
  return withAccess((accessToken) => request<T>(path, method, data, accessToken))
}
