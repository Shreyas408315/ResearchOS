import { randomUUID, randomBytes } from 'node:crypto'
import AxeBuilder from '@axe-core/playwright'
import { test, expect, type Page, type APIRequestContext } from '@playwright/test'

const testPassword = () => randomBytes(24).toString('hex')
const testEmail = () => 'qa-' + randomUUID() + '@example.org'
const greeting = /Good (morning|afternoon|evening), ResearchOS/

async function accessible(page: Page) {
  const result = await new AxeBuilder({ page })
    .withTags(['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'wcag22a', 'wcag22aa'])
    .analyze()
  expect(
    result.violations.map((v) => ({
      rule: v.id,
      nodes: v.nodes.map((n) => [n.target, n.html, n.failureSummary]),
    })),
  ).toEqual([])
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true)
}

async function seedAccount(request: APIRequestContext, email: string, password: string) {
  expect(
    (
      await request.post('/api/v1/auth/register', {
        data: { email, password, full_name: 'ResearchOS QA' },
      })
    ).status(),
  ).toBe(201)
}

async function login(page: Page, email: string, password: string) {
  await page.getByLabel('Email address').fill(email)
  await page.getByLabel('Password', { exact: true }).fill(password)
  await page.getByRole('button', { name: 'Log in', exact: true }).click()
}

test('landing, theme switch and protected dashboard', async ({ page }) => {
  await page.goto('/')
  await expect(
    page.getByRole('heading', { name: /Start with a question.*Follow the thread/ }),
  ).toBeVisible()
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
})

test('register, resume setup, manage projects, and restore the session', async ({
  page,
  context,
  browser,
  request,
  baseURL,
}) => {
  const email = testEmail()
  const password = testPassword()
  const pageErrors: string[] = []
  page.on('pageerror', (e) => pageErrors.push(e.message))
  await page.goto('/')
  await expect(page.locator('.signature-entry')).toHaveCount(0)
  await page.locator('#top').getByRole('link', { name: 'Create workspace', exact: true }).click()
  await expect(page).toHaveURL(/\/register$/)
  await page.reload()
  await expect(page.getByRole('heading', { name: 'Create your workspace' })).toBeVisible()
  expect(await page.evaluate(() => performance.getEntriesByType('resource').some(({ name }) => /\/assets\/(three-|ConstellationScene-)/.test(name)))).toBe(false)
  await accessible(page)
  await page.getByLabel('Email address').fill(email)
  await page.getByRole('link', { name: 'Log in' }).click()
  await expect(page.getByLabel('Email address')).toHaveValue(email)
  await page.getByRole('link', { name: 'Create an account' }).click()
  await expect(page.getByLabel('Email address')).toHaveValue(email)
  await page.getByLabel('Full name').fill('ResearchOS QA')
  await page.getByLabel('Email address').fill(email)
  await page.getByLabel('Password', { exact: true }).fill(password)
  await page.getByLabel('Confirm password', { exact: true }).fill(password + 'x')
  await page.getByRole('button', { name: 'Show password', exact: true }).click()
  await expect(page.getByLabel('Password', { exact: true })).toHaveAttribute('type', 'text')
  await page.getByRole('button', { name: 'Hide password', exact: true }).click()
  await page.getByRole('button', { name: 'Create account' }).click()
  await expect(page.getByText('Passwords must match.')).toBeVisible()
  await expect(page.getByLabel('Email address')).toHaveValue(email)
  await page.getByLabel('Confirm password', { exact: true }).fill(password)
  await page.getByRole('button', { name: 'Create account' }).click()
  await expect(page.getByRole('status')).toContainText('Account created')
  await expect(page.getByLabel('Email address')).toHaveValue(email)
  await accessible(page)
  await login(page, email, password + 'wrong')
  await expect(page.getByRole('alert')).toHaveText('Incorrect email or password.')
  await expect(page.getByLabel('Email address')).toHaveValue(email)
  await login(page, email, password)
  await expect(page.getByRole('heading', { name: 'Welcome to ResearchOS' })).toBeVisible()
  await accessible(page)
  await page.getByRole('button', { name: 'Continue', exact: true }).click()
  await expect(page.getByRole('heading', { name: 'One question, one project' })).toBeFocused()
  await page.reload()
  await expect(page.getByRole('heading', { name: 'One question, one project' })).toBeVisible()
  await page.getByRole('button', { name: 'Try this example' }).click()
  await expect(page.getByLabel('Project name')).toHaveValue('Coastal sediment atlas')
  await page.getByRole('button', { name: 'Back', exact: true }).click()
  await page.getByRole('button', { name: 'Start a project' }).click()
  await expect(page.getByLabel('Project name')).toHaveValue('')
  await page.getByRole('button', { name: 'Create project' }).click()
  await expect(page.getByText('Enter a project name.')).toBeVisible()
  await page.getByLabel('Project name').fill('Spectral survey')
  await page.getByLabel('Description (optional)').fill('Initial observations')
  await page.getByRole('button', { name: 'Create project' }).click()
  await expect(page.getByRole('heading', { name: 'Spectral survey' })).toBeVisible()
  const projectURL = page.url()
  await accessible(page)
  await page.getByRole('button', { name: 'Edit project', exact: true }).click()
  const dialog = page.getByRole('dialog')
  await expect(dialog).toHaveAccessibleDescription(
    'Update the name or context for this investigation.',
  )
  await expect(dialog.getByLabel('Description (optional)')).toHaveValue('Initial observations')
  await dialog.getByLabel('Project name').fill('Spectral catalog')
  await dialog.getByRole('button', { name: 'Save changes' }).click()
  await expect(page.getByRole('heading', { name: 'Spectral catalog' })).toBeVisible()
  await page.goto('/dashboard')
  await expect(page.getByRole('heading', { name: greeting })).toBeVisible()
  await expect(page.getByRole('link', { name: 'Open project Spectral catalog' })).toBeVisible()
  await expect(page.getByRole('heading', { name: 'Research activity' })).toBeVisible()
  await expect(page.locator('.research-activity li').filter({ hasText: 'Spectral catalog' })).toContainText('Last saved')
  const finderTrigger = page.getByRole('button', { name: 'Find a project' })
  await page.keyboard.press('Control+k')
  const finder = page.getByRole('dialog', { name: 'Find a project' })
  await expect(finder.getByRole('searchbox')).toBeFocused()
  await finder.getByRole('searchbox').fill('Initial observations')
  const found = finder.getByRole('link', { name: /Spectral catalog/ })
  await expect(found).toBeVisible()
  await expect(found).toContainText('Initial observations')
  await accessible(page)
  await page.keyboard.press('ArrowDown')
  await expect(found).toBeFocused()
  await page.keyboard.press('ArrowUp')
  await expect(finder.getByRole('searchbox')).toBeFocused()
  await page.keyboard.press('Escape')
  await expect(finderTrigger).toBeFocused()
  await accessible(page)
  await page.getByRole('link', { name: 'View projects', exact: true }).click()
  await expect(page.getByRole('heading', { name: 'Project library', exact: true })).toBeVisible()
  await page.getByRole('searchbox').fill('unrelated')
  await expect(page.getByText('No matching projects')).toBeVisible()
  await page.getByRole('searchbox').fill('catalog')
  await page.getByLabel('Filter by last update').selectOption('7')
  await page.getByLabel('Sort projects').selectOption('name')
  await page.getByRole('link', { name: 'Spectral catalog', exact: true }).click()
  await expect(page.getByRole('heading', { name: 'Spectral catalog' })).toBeVisible()
  await expect(page.getByRole('complementary', { name: 'Project history' })).toContainText('Last saved')
  await expect(page.getByRole('navigation', { name: 'Breadcrumb' }).getByText('Spectral catalog')).toHaveAttribute('aria-current', 'page')
  await page
    .getByRole('navigation', { name: 'Breadcrumb' })
    .getByRole('link', { name: 'Project library' })
    .click()
  await expect(page.getByRole('searchbox')).toHaveValue('catalog')
  await expect(page.getByLabel('Filter by last update')).toHaveValue('7')
  await page.getByRole('button', { name: 'Remove last 7 days filter' }).click()
  await expect(page.getByLabel('Filter by last update')).toHaveValue('0')
  await expect(page.getByLabel('Sort projects')).toHaveValue('name')
  await accessible(page)

  await page.getByRole('button', { name: 'Create project', exact: true }).click()
  await expect(dialog).toBeVisible()
  await accessible(page)
  await page.keyboard.press('Escape')
  await expect(page.getByRole('button', { name: 'Create project', exact: true })).toBeFocused()
  await page.keyboard.press('Enter')
  await dialog.getByLabel('Project name').fill('Temporary study')
  await dialog.getByRole('button', { name: 'Create project' }).click()
  await expect(page.getByRole('heading', { name: 'Temporary study' })).toBeVisible()
  await page.goto('/projects')
  await page.getByRole('link', { name: 'Spectral catalog', exact: true }).click()
  await expect(page.getByRole('heading', { name: 'Spectral catalog' })).toBeVisible()
  await page.goto('/dashboard')
  await expect(page.getByRole('link', { name: 'Open project Spectral catalog' })).toBeVisible()
  await expect(page.getByText('Last opened', { exact: true })).toBeVisible()
  await page.getByRole('link', { name: 'View projects' }).click()
  const trigger = page.getByRole('button', { name: 'Actions for Temporary study' })
  await trigger.focus()
  await page.keyboard.press('ArrowDown')
  await page.getByRole('menuitem', { name: 'Delete project' }).press('Enter')
  await expect(dialog).toHaveAccessibleDescription(/Temporary study/)
  await expect(dialog.getByRole('button', { name: 'Cancel' })).toBeFocused()
  await accessible(page)
  await page.keyboard.press('Escape')
  await expect(trigger).toBeFocused()
  await trigger.click()
  await page.getByRole('menuitem', { name: 'Delete project' }).click()
  await dialog.getByRole('button', { name: 'Delete project' }).click()
  await expect(page.getByRole('link', { name: 'Temporary study' })).toHaveCount(0)

  const mobileNav = page.getByRole('button', { name: 'Toggle workspace navigation' })
  if (await mobileNav.isVisible()) {
    await mobileNav.click()
    await expect(page.getByRole('dialog', { name: 'Workspace' })).toBeVisible()
    await accessible(page)
    await page.getByRole('dialog').getByRole('link', { name: 'Account settings' }).click()
  } else {
    await page.getByRole('button', { name: /Account menu/ }).focus()
    await page.keyboard.press('ArrowDown')
    await page.getByRole('menuitem', { name: 'Account settings' }).press('Enter')
  }
  await expect(page.getByText(email, { exact: true })).toBeVisible()
  await page.getByRole('radio', { name: 'Dark' }).check()
  await page.emulateMedia({ colorScheme: 'light' })
  await page.reload()
  await expect(page.locator('html')).toHaveAttribute('data-theme', 'dark')
  await expect(page.getByRole('radio', { name: 'Dark' })).toBeChecked()
  await accessible(page)
  await page.getByRole('radio', { name: 'System' }).check()
  await expect(page.locator('html')).toHaveAttribute('data-theme', 'light')
  await page.emulateMedia({ colorScheme: 'dark' })
  await expect(page.locator('html')).toHaveAttribute('data-theme', 'dark')

  const otherTab = await context.newPage()
  await otherTab.goto('/dashboard')
  await expect(otherTab.getByRole('heading', { name: greeting })).toBeVisible()
  await page.getByRole('button', { name: 'Log out', exact: true }).click()
  await expect(page).toHaveURL(/\/login$/)
  await expect(otherTab).toHaveURL(/\/login$/)
  await page.goto(projectURL)
  await expect(page).toHaveURL(/\/login$/)
  await login(page, email, password)
  await expect(page).toHaveURL(projectURL)
  await expect(page.getByRole('heading', { name: 'Spectral catalog' })).toBeVisible()

  const outsider = await browser.newContext({ baseURL })
  try {
    const outsiderEmail = testEmail()
    await seedAccount(request, outsiderEmail, password)
    const guest = await outsider.newPage()
    await guest.goto(projectURL)
    await login(guest, outsiderEmail, password)
    await expect(guest.getByRole('heading', { name: 'Project not found' })).toBeVisible()
    await expect(guest.getByText('Spectral catalog')).toHaveCount(0)
  } finally {
    await outsider.close()
  }
  expect(pageErrors).toEqual([])
})

test('slow requests and server errors preserve form input and allow recovery', async ({
  page,
  request,
}) => {
  const email = testEmail()
  const password = testPassword()
  await seedAccount(request, email, password)
  let releaseList!: () => void
  const list = new Promise<void>((resolve) => {
    releaseList = resolve
  })
  let failed = false
  await page.route('**/api/v1/projects', async (route) => {
    if (route.request().method() !== 'GET' || failed) return route.continue()
    await list
    failed = true
    await route.fulfill({ status: 503, json: { detail: 'Internal exception' } })
  })
  await page.goto('/login')
  await login(page, email, password)
  await expect(page.getByRole('status').filter({ hasText: 'Loading dashboard…' })).toBeVisible()
  releaseList()
  await expect(page.getByRole('heading', { name: 'Couldn’t load your dashboard' })).toBeVisible()
  await expect(page.getByText('Internal exception')).toHaveCount(0)
  await page.getByRole('button', { name: 'Try again' }).click()
  await page.getByRole('button', { name: 'Skip setup' }).click()
  await expect(page.getByRole('heading', { name: 'Start with a question' })).toBeVisible()
  await expect(page.getByText('Projects created')).toHaveCount(0)
  await page.reload()
  await expect(page.getByRole('heading', { name: 'Start with a question' })).toBeVisible()
  await page.getByRole('button', { name: 'Create project' }).click()
  const dialog = page.getByRole('dialog')
  await dialog.getByLabel('Project name').fill('Pollen survey')
  let releaseSave!: () => void
  const save = new Promise<void>((resolve) => {
    releaseSave = resolve
  })
  let saves = 0
  await page.route('**/api/v1/projects', async (route) => {
    if (route.request().method() !== 'POST' || ++saves > 1) return route.fallback()
    await save
    await route.fulfill({ status: 500, json: { detail: 'Raw error' } })
  })
  await dialog.getByRole('button', { name: 'Create project' }).click()
  await expect(dialog.getByRole('button', { name: 'Saving project…' })).toBeDisabled()
  await page.keyboard.press('Escape')
  await page.keyboard.press('Enter')
  await expect(dialog).toBeVisible()
  expect(saves).toBe(1)
  releaseSave()
  await expect(dialog.getByRole('alert')).toContainText('Please try again.')
  await expect(dialog.getByLabel('Project name')).toHaveValue('Pollen survey')
  await dialog.getByRole('button', { name: 'Create project' }).click()
  await expect(page.getByRole('heading', { name: 'Pollen survey' })).toBeVisible()
})
