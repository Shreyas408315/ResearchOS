import { render, screen, cleanup } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, expect, it, vi } from 'vitest'
import Auth from './Auth'

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

it('rejects mismatched passwords before sending registration', async () => {
  const fetch = vi.fn()
  vi.stubGlobal('fetch', fetch)
  const user = userEvent.setup()
  render(
    <MemoryRouter>
      <Auth registerMode />
    </MemoryRouter>,
  )
  await user.type(screen.getByLabelText('Full name'), 'Researcher')
  await user.type(screen.getByLabelText('Email address'), 'unit@example.org')
  await user.type(screen.getByLabelText('Password', { exact: true }), 'unit test password')
  await user.type(screen.getByLabelText('Confirm password'), 'different value')
  await user.click(screen.getByRole('button', { name: 'Create account' }))
  expect(await screen.findByText('Passwords must match.')).toBeDefined()
  expect(fetch).not.toHaveBeenCalled()
})

it('displays a failed login response', async () => {
  vi.stubGlobal(
    'fetch',
    vi
      .fn()
      .mockResolvedValue(
        new Response(JSON.stringify({ detail: 'Incorrect email or password.' }), { status: 401 }),
      ),
  )
  const user = userEvent.setup()
  render(
    <MemoryRouter>
      <Auth />
    </MemoryRouter>,
  )
  await user.type(screen.getByLabelText('Email address'), 'unit@example.org')
  await user.type(screen.getByLabelText('Password'), 'example')
  await user.click(screen.getByRole('button', { name: 'Log in' }))
  expect((await screen.findByRole('alert')).textContent).toBe('Incorrect email or password.')
})
