import { randomBytes } from 'node:crypto'
import { mkdir } from 'node:fs/promises'
import path from 'node:path'
import { test, expect } from '@playwright/test'

test('capture the workspace at the release viewports', async ({ page, request }) => {
  test.skip(!process.env.REVIEW_DIR, 'Set REVIEW_DIR to capture the design review.')
  const size = page.viewportSize()!
  const dir = path.resolve(process.env.REVIEW_DIR!, size.width + 'x' + size.height)
  await mkdir(dir, { recursive: true })
  const capture = async (name: string) => {
    await page.evaluate(() => document.fonts.ready)
    expect(
      await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth),
      name,
    ).toBe(true)
    await page.screenshot({
      path: path.join(dir, name + '.png'),
      fullPage: true,
      animations: 'disabled',
    })
  }

  const email = 'review-' + randomBytes(6).toString('hex') + '@example.org'
  const password = randomBytes(24).toString('hex')
  await page.goto('/login')
  await expect(page.getByRole('heading', { name: 'Welcome back' })).toBeVisible()
  await capture('03-login')
  await page.goto('/register')
  await expect(page.getByRole('heading', { name: 'Create your workspace' })).toBeVisible()
  await capture('01-registration')
  await page.getByRole('button', { name: 'Create account' }).click()
  await expect(page.getByText('Enter your full name.')).toBeVisible()
  await capture('02-registration-validation')
  await page.getByLabel('Full name').fill('Mira Shah')
  await page.getByLabel('Email address').fill(email)
  await page.getByLabel('Password', { exact: true }).fill(password)
  await page.getByLabel('Confirm password', { exact: true }).fill(password)
  await page.getByRole('button', { name: 'Create account' }).click()
  await expect(page.getByRole('heading', { name: 'Welcome to ResearchOS' })).toBeVisible()
  await capture('04-onboarding-welcome')
  await page.getByRole('button', { name: 'Continue', exact: true }).click()
  await capture('05-onboarding-concept')
  await page.getByRole('button', { name: 'Start a project' }).click()
  await capture('06-onboarding-first-project')
  await page.getByRole('button', { name: 'Skip setup' }).click()
  await expect(page.getByText('Start with a question')).toBeVisible()
  await capture('07-dashboard-empty')

  const login = await request.post('/api/v1/auth/login', {
    data: { email, password },
    headers: { 'X-ResearchOS-Request': '1' },
  })
  const { access_token } = await login.json()
  for (const [name, description] of [
    [
      'Seasonal changes in estuary salinity across upstream and coastal sampling sites',
      'Track seasonal changes in salinity across sampling sites.',
    ],
    ['Canopy temperature study', 'Compare temperature readings across shaded and exposed plots.'],
    [
      'Coastal sediment atlas',
      'Map how grain size varies along the coastline. Compare samples from each transect with local tide records.',
    ],
  ]) {
    const created = await request.post('/api/v1/projects', {
      headers: { Authorization: 'Bearer ' + access_token },
      data: { name, description },
    })
    expect(created.status()).toBe(201)
  }
  await page.reload()
  await expect(
    page.getByRole('link', { name: 'Open project Coastal sediment atlas' }),
  ).toBeVisible()
  await capture('08-dashboard')
  await page.getByRole('link', { name: 'View projects', exact: true }).click()
  const project = page
    .getByRole('region', { name: 'Project library' })
    .getByRole('link', { name: 'Coastal sediment atlas', exact: true })
  await project.waitFor()
  await capture('09-library')
  await page.getByRole('searchbox').fill('unmatched search')
  await expect(page.getByText('No matching projects')).toBeVisible()
  await capture('10-library-no-results')
  await page.getByRole('button', { name: 'Clear filters' }).click()
  await page.getByRole('button', { name: 'Create project', exact: true }).click()
  await page.getByRole('dialog').waitFor()
  await capture('11-project-create')
  await page.keyboard.press('Escape')
  await project.click()
  await expect(
    page.getByRole('heading', { name: 'Coastal sediment atlas', exact: true }),
  ).toBeVisible()
  await capture('12-project-workspace')
  await page.getByRole('button', { name: 'Edit project', exact: true }).click()
  await page.getByRole('dialog', { name: 'Edit project' }).waitFor()
  await capture('13-project-edit')
  await page.getByRole('button', { name: 'Cancel', exact: true }).click()
  await page.getByRole('button', { name: 'Actions for Coastal sediment atlas' }).click()
  await expect(page.getByRole('menuitem', { name: 'Delete project' })).toBeVisible()
  await capture('14-project-menu')
  await page.getByRole('menuitem', { name: 'Delete project' }).click()
  await page.getByRole('dialog', { name: 'Delete project' }).waitFor()
  await capture('15-project-delete')

  await page.goto('/profile')
  await expect(page.getByText(email, { exact: true })).toBeVisible()
  await capture('16-account-settings')
  await page.getByRole('button', { name: /Account menu/ }).click()
  await expect(page.getByRole('menuitem', { name: 'Account settings' })).toBeVisible()
  await capture('17-account-menu')
  await page.keyboard.press('Escape')
  const mobileNav = page.getByRole('button', { name: 'Toggle workspace navigation' })
  if (await mobileNav.isVisible()) {
    await mobileNav.click()
    await page.getByRole('dialog').waitFor()
    await capture('18-mobile-navigation')
  }
  await page.goto('/#start')
  await page
    .getByLabel('Research question (optional)')
    .fill('Do winter storms change the grain size on this beach?')
  await page.getByRole('button', { name: 'Start an investigation' }).click()
  await expect(page.getByLabel('Description (optional)')).toHaveValue(
    'Do winter storms change the grain size on this beach?',
  )
  await capture('19-question-draft')
})
