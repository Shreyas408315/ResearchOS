import { afterEach, expect, test, vi } from 'vitest'
import { request } from './api'

afterEach(() => vi.unstubAllGlobals())

test('AI errors retain sanitized gateway details and the request ID', async () => {
  const fetch = vi.fn(async () => Response.json({
    request_id: 'request-fixture',
    error: { code: 'provider_unavailable', message: 'Gemini is unavailable for this task.' },
  }, { status: 503 }))
  vi.stubGlobal('fetch', fetch)

  await expect(request('/ai/generate', 'POST', { task: 'general', input: 'fixture' }, 'token'))
    .rejects.toMatchObject({
      status: 503,
      code: 'provider_unavailable',
      requestId: 'request-fixture',
      message: 'Gemini is unavailable for this task.',
    })
  expect(fetch).toHaveBeenCalledTimes(1)
})

test('existing routes still show the generic message for server failures', async () => {
  vi.stubGlobal('fetch', async () => Response.json({
    detail: 'private server error',
  }, { status: 500 }))
  await expect(request('/projects')).rejects.toMatchObject({
    status: 500,
    message: 'The server could not complete your request. Please try again.',
  })
})
