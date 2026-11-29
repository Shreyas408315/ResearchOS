import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { api, signIn, signOut } from './session'

const user = { id: 'unit-user', full_name: 'Test User' }
const response = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })

describe('session recovery', () => {
  const fetch = vi.fn()
  beforeEach(() => {
    fetch.mockReset()
    vi.stubGlobal('fetch', fetch)
  })
  afterEach(() => {
    vi.unstubAllGlobals()
  })

  it('shares one rotation between simultaneous expired requests', async () => {
    const paths: string[] = []
    fetch.mockImplementation(async (path: string, init: RequestInit) => {
      paths.push(path)
      if (path.endsWith('/login')) return response({ access_token: 'old', user })
      if (path.endsWith('/refresh')) return response({ access_token: 'current', user })
      return new Headers(init.headers).get('Authorization') === 'Bearer old'
        ? response({}, 401)
        : response([])
    })
    await signIn('unit@example.org', 'example')
    await Promise.all([api('/projects'), api('/projects')])
    expect(paths.filter((p) => p.endsWith('/refresh'))).toHaveLength(1)
    expect(paths.filter((p) => p.endsWith('/projects'))).toHaveLength(4)
  })

  it('preserves the session when logout cannot reach the server', async () => {
    fetch.mockResolvedValueOnce(response({ access_token: 'existing', user }))
    await signIn('unit@example.org', 'example')
    fetch.mockRejectedValueOnce(new TypeError('Offline'))
    await expect(signOut()).rejects.toThrow('Connection lost')
    fetch.mockResolvedValueOnce(response([]))
    await api('/projects')
    expect(fetch.mock.lastCall?.[1].headers.Authorization).toBe('Bearer existing')
  })
})
