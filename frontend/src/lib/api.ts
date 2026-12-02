export interface User {
  id: string
  full_name: string
  email: string
  is_active: boolean
  is_verified: boolean
  created_at: string
  updated_at: string
}

export interface Project {
  id: string
  name: string
  description: string
  owner_id: string
  created_at: string
  updated_at: string
}

export type ProjectInput = Pick<Project, 'name' | 'description'>
export type LoginResult = { access_token: string; user: User; token_type: 'bearer' }

export class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
    public code?: string,
    public requestId?: string,
  ) {
    super(message)
  }
}

export async function request<T>(
  path: string,
  method = 'GET',
  data?: unknown,
  token?: string,
): Promise<T> {
  let response: Response
  try {
    response = await fetch('/api/v1' + path, {
      method,
      credentials: 'same-origin',
      cache: 'no-store',
      headers: {
        'X-ResearchOS-Request': '1',
        ...(data === undefined ? {} : { 'Content-Type': 'application/json' }),
        ...(token ? { Authorization: 'Bearer ' + token } : {}),
      },
      body: data === undefined ? undefined : JSON.stringify(data),
    })
  } catch {
    throw new ApiError(0, 'Connection lost. Check your connection and try again.')
  }
  if (!response.ok) {
    if (path === '/ai/generate' || /^\/projects\/[^/]+\/research\/ask$/.test(path)) {
      const body = await response.clone().json().catch(() => null)
      if (typeof body?.request_id === 'string' && typeof body.error?.code === 'string' &&
          typeof body.error?.message === 'string') {
        throw new ApiError(response.status, body.error.message, body.error.code, body.request_id)
      }
    }
    if (response.status >= 500) {
      throw new ApiError(
        response.status,
        'The server could not complete your request. Please try again.',
      )
    }
    const body = await response.json().catch(() => ({}))
    const detail = body.detail
    const message =
      typeof detail === 'string'
        ? detail
        : Array.isArray(detail)
          ? 'Some of the information was invalid. Check your entries and try again.'
          : 'The server could not complete your request. Please try again.'
    throw new ApiError(response.status, message)
  }
  return response.status === 204 ? (undefined as T) : (response.json() as Promise<T>)
}
