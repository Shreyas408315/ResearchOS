import { randomUUID, randomBytes } from 'node:crypto'
import AxeBuilder from '@axe-core/playwright'
import { test, expect, type Page } from '@playwright/test'

async function accessible(page: Page) {
  const result = await new AxeBuilder({ page })
    .withTags(['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'wcag22a', 'wcag22aa'])
    .analyze()
  expect(
    result.violations.map((v) => ({
      rule: v.id,
      nodes: v.nodes.map((n) => [n.target, n.failureSummary]),
    })),
  ).toEqual([])
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true)
}

test('landing, theme switch and protected dashboard', async ({ page }) => {
  await page.goto('/')
  await expect(page.getByRole('heading', { name: 'Follow the thread.' })).toBeVisible()
  await expect(page.locator('.signature-entry')).toHaveCount(0)
  await accessible(page)
  const initial = await page.locator('html').getAttribute('data-theme')
  await page.getByRole('button', { name: /Switch to .* theme/ }).click()
  await expect(page.locator('html')).not.toHaveAttribute('data-theme', initial!)
  await page.reload()
  await expect(page.locator('html')).not.toHaveAttribute('data-theme', initial!)
  await accessible(page)
  await page.goto('/dashboard')
  await expect(page).toHaveURL(/\/login$/)
  await page.setViewportSize({ width: 320, height: 680 })
  await page.goto('/')
  await expect(
    page.locator('.signature-editorial').getByRole('link', { name: 'Create workspace' }),
  ).toBeVisible()
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true)
})

test('register, log in, restore session, manage a project, and log out', async ({
  page,
  context,
}) => {
  const email = 'qa-' + randomUUID() + '@example.org'
  const password = randomBytes(24).toString('hex')
  const pageErrors: string[] = []
  page.on('pageerror', (e) => pageErrors.push(e.message))
  await page.goto('/register')
  await expect(page.getByRole('heading', { name: 'Create your workspace' })).toBeVisible()
  await accessible(page)
  await page.getByLabel('Full name').fill('ResearchOS QA')
  await page.getByLabel('Email address').fill(email)
  await page.getByLabel('Password', { exact: true }).fill(password)
  await page.getByLabel('Confirm password').fill(password)
  await page.getByRole('button', { name: 'Create account' }).click()
  await expect(page.getByRole('status')).toContainText('Account created')
  await accessible(page)
  await page.getByLabel('Email address').fill(email)
  await page.getByLabel('Password', { exact: true }).fill(password)
  await page.getByRole('button', { name: 'Log in' }).click()
  await expect(page.getByRole('heading', { name: 'Welcome, ResearchOS' })).toBeVisible()
  await page.reload()
  await expect(page.getByText('Your library is ready')).toBeVisible()
  await accessible(page)
  await page.getByRole('button', { name: 'Create project' }).click()
  const dialog = page.getByRole('dialog')
  await accessible(page)
  await page.keyboard.press('Escape')
  await expect(page.getByRole('button', { name: 'Create project', exact: true })).toBeFocused()
  await page.keyboard.press('Enter')
  await dialog.getByLabel('Project name').fill('Spectral survey')
  await dialog.getByLabel('Description (optional)').fill('Initial observations')
  await dialog.getByRole('button', { name: 'Create project' }).click()
  await expect(page.getByText('Project created.', { exact: true })).toBeVisible()
  await expect(page.getByRole('button', { name: 'Spectral survey', exact: true })).toBeVisible()
  await page.getByRole('link', { name: 'View projects', exact: true }).click()
  await page.getByRole('button', { name: 'Actions for Spectral survey' }).focus()
  await page.keyboard.press('ArrowDown')
  await page.getByRole('menuitem', { name: 'Edit project' }).press('Enter')
  await dialog.getByLabel('Project name').fill('Spectral catalog')
  await dialog.getByRole('button', { name: 'Save changes' }).click()
  await page.getByRole('searchbox').fill('unrelated')
  await expect(page.getByText('No matching projects')).toBeVisible()
  await page.getByRole('searchbox').fill('catalog')
  await expect(page.getByRole('button', { name: 'Spectral catalog', exact: true })).toBeVisible()
  await accessible(page)
  await page.getByLabel('Filter by last update').selectOption('7')
  await expect(page.getByRole('button', { name: 'Spectral catalog', exact: true })).toBeVisible()
  await page.getByRole('button', { name: 'Actions for Spectral catalog' }).click()
  await expect(page.getByRole('menuitem', { name: 'Delete project' })).toBeVisible()
  await accessible(page)
  await page.getByRole('menuitem', { name: 'Delete project' }).click()
  await expect(dialog.getByRole('button', { name: 'Cancel' })).toBeFocused()
  await accessible(page)
  await dialog.getByRole('button', { name: 'Cancel' }).click()
  await expect(page.getByRole('button', { name: 'Spectral catalog', exact: true })).toBeVisible()
  await page.getByRole('button', { name: 'Actions for Spectral catalog' }).click()
  await page.getByRole('menuitem', { name: 'Delete project' }).click()
  await dialog.getByRole('button', { name: 'Delete project' }).click()
  await page.getByLabel('Filter by last update').selectOption('0')
  await page.getByRole('searchbox').fill('')
  await expect(page.getByText('Your library is ready')).toBeVisible()
  if (await page.getByRole('button', { name: 'Toggle workspace navigation' }).isVisible()) {
    await page.getByRole('button', { name: 'Toggle workspace navigation' }).click()
    await expect(page.getByRole('dialog', { name: 'Workspace' })).toBeVisible()
    await accessible(page)
  }
  await page
    .getByRole('navigation', { name: 'Workspace navigation' })
    .getByRole('link', { name: 'Profile' })
    .click()
  await expect(page.getByText(email, { exact: true })).toBeVisible()
  await accessible(page)
  await page.getByRole('button', { name: /Account menu/ }).focus()
  await page.keyboard.press('ArrowDown')
  await expect(page.getByRole('menuitem', { name: 'Log out' })).toBeVisible()
  await accessible(page)
  await page.keyboard.press('Escape')
  await expect(page.getByRole('button', { name: /Account menu/ })).toBeFocused()
  const other = await context.newPage()
  await other.goto('/dashboard')
  await expect(other.getByRole('heading', { name: 'Welcome, ResearchOS' })).toBeVisible()
  await page.getByRole('button', { name: 'Log out', exact: true }).click()
  await expect(page).toHaveURL(/\/login$/)
  await expect(other).toHaveURL(/\/login$/)
  await page.goto('/projects')
  await expect(page).toHaveURL(/\/login$/)
  expect(pageErrors).toEqual([])
})
