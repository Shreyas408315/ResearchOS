import { randomBytes } from 'node:crypto'
import { mkdir } from 'node:fs/promises'
import path from 'node:path'
import { test, expect } from '@playwright/test'

test('capture the six pages and their primary overlays', async ({ page, request }, info) => {
  test.skip(!process.env.REVIEW_DIR, 'Set REVIEW_DIR to capture the design review.')
  const dir = path.resolve(process.env.REVIEW_DIR!, info.project.name)
  await mkdir(dir, { recursive: true })
  const capture = async (name: string) => {
    await page.evaluate(() => document.fonts.ready)
    await page.screenshot({
      path: path.join(dir, name + '.png'),
      fullPage: true,
      animations: 'disabled',
    })
  }
  const email = 'review-' + randomBytes(6).toString('hex') + '@example.org'
  const password = randomBytes(24).toString('hex')
  const auth = { full_name: 'Mira Shah', email, password }
  const account = await request.post('/api/v1/auth/register', { data: auth })
  expect(account.status()).toBe(201)
  await page.goto('/')
  await expect(page.getByRole('heading', { level: 1 })).toBeVisible()
  await capture('landing')
  await page.goto('/register')
  await expect(page.getByRole('heading', { name: 'Create your workspace' })).toBeVisible()
  await capture('registration')
  await page.getByRole('button', { name: 'Create account' }).click()
  await expect(page.getByText('Enter your full name.')).toBeVisible()
  await capture('registration-validation')
  await page.goto('/login')
  await expect(page.getByRole('heading', { name: 'Welcome back' })).toBeVisible()
  await capture('login')
  await page.getByLabel('Email address').fill(email)
  await page.getByLabel('Password', { exact: true }).fill(password)
  await page.getByRole('button', { name: 'Log in' }).click()
  await expect(page.getByText('Your library is ready')).toBeVisible()
  await capture('dashboard-empty')
  const login = await request.post('/api/v1/auth/login', {
    data: { email, password },
    headers: { 'X-ResearchOS-Request': '1' },
  })
  const { access_token } = await login.json()
  for (const [name, description] of [
    ['Estuary field notes', 'Track seasonal changes in salinity across sampling sites.'],
    ['Canopy temperature study', 'Compare temperature readings across shaded and exposed plots.'],
    ['Coastal sediment atlas', 'Catalog grain size and sediment distribution along the coastline.'],
  ]) {
    const created = await request.post('/api/v1/projects', {
      headers: { Authorization: 'Bearer ' + access_token },
      data: { name, description },
    })
    expect(created.status()).toBe(201)
  }
  await page.reload()
  await expect(
    page.getByRole('button', { name: 'Coastal sediment atlas', exact: true }),
  ).toBeVisible()
  await capture('dashboard')
  await page.goto('/projects')
  await page.getByRole('button', { name: 'Coastal sediment atlas', exact: true }).waitFor()
  await capture('projects')
  await page.getByRole('searchbox').fill('unmatched search')
  await expect(page.getByText('No matching projects')).toBeVisible()
  await capture('projects-no-results')
  await page.getByRole('button', { name: 'Clear filters' }).click()
  await page.getByRole('button', { name: 'Create project', exact: true }).click()
  await page.getByRole('dialog').waitFor()
  await capture('project-dialog')
  await page.keyboard.press('Escape')
  await page.getByRole('button', { name: 'Actions for Coastal sediment atlas' }).click()
  await expect(page.getByRole('menuitem', { name: 'Delete project' })).toBeVisible()
  await capture('project-menu')
  await page.getByRole('menuitem', { name: 'Delete project' }).click()
  await page.getByRole('dialog').waitFor()
  await capture('delete-confirmation')
  await page.getByRole('button', { name: 'Cancel', exact: true }).click()
  await page.goto('/profile')
  await expect(page.getByText(email, { exact: true })).toBeVisible()
  await capture('profile')
  await page.getByLabel(/Account menu/i).click()
  await expect(page.getByRole('menuitem', { name: 'Profile' })).toBeVisible()
  await capture('account-menu')
  await page.keyboard.press('Escape')
  const mobileNav = page.getByRole('button', { name: 'Toggle workspace navigation' })
  if (await mobileNav.isVisible()) {
    await mobileNav.click()
    await page.getByRole('dialog').waitFor()
    await capture('mobile-navigation')
  }
})
