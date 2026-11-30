import { mkdir } from 'node:fs/promises'
import path from 'node:path'
import { test, expect, type Page } from '@playwright/test'

const viewports = [
  { width: 1920, height: 1080 },
  { width: 1440, height: 900 },
  { width: 1024, height: 768 },
  { width: 768, height: 1024 },
  { width: 390, height: 844 },
  { width: 360, height: 800 },
]

async function waitForHomepage(page: Page) {
  await expect(page.getByRole('heading', { name: 'Start with a question.' })).toBeVisible({
    timeout: 25000,
  })
  await expect(page.locator('.signature-entry')).toHaveCount(0)
}

test('a stalled application bundle keeps a visible reload option', async ({ page }, info) => {
  test.skip(info.project.name !== 'desktop-light', 'One HTML bootstrap fixture')
  const entryBundle = /\/assets\/index-.*\.js$/
  await page.route(entryBundle, (route) => route.abort())
  await page.goto('/')
  const shell = page.locator('#signature-bootstrap')
  await expect(shell.getByRole('status')).toHaveText('Starting ResearchOS…')
  await expect(shell.getByRole('status')).toContainText('taking longer to start', {
    timeout: 12000,
  })
  await expect(shell.getByRole('link', { name: 'Reload ResearchOS' })).toHaveAttribute('href', '/')
  await page.unroute(entryBundle)
  await shell.getByRole('link', { name: 'Reload ResearchOS' }).click()
  await waitForHomepage(page)
})

test('instrument initializes and responds to keyboard, pointer, and mathematical parameters', async ({
  page,
}, info) => {
  const failures: string[] = []
  page.on('pageerror', (error) => failures.push(error.message))
  page.on('console', (message) => {
    if (message.type() === 'error' && /shader error|VALIDATE_STATUS/i.test(message.text()))
      failures.push(message.text())
  })
  page.on('response', (response) => {
    if (response.status() >= 400 && response.request().resourceType() !== 'fetch')
      failures.push(response.url())
  })

  let openShell!: () => void
  const shell = new Promise<void>((resolve) => {
    openShell = resolve
  })
  await page.route(/\/assets\/index-.*\.js$/, async (route) => {
    await shell
    await route.continue()
  })
  let openScene!: () => void
  const blocked = new Promise<void>((resolve) => {
    openScene = resolve
  })
  await page.route(/\/assets\/KnotScene-.*\.js$/, async (route) => {
    await blocked
    await route.continue()
  })
  await page.goto('/', { waitUntil: 'commit' })
  await expect(page.locator('#signature-bootstrap')).toBeVisible()
  openShell()
  const instrument = page.locator('.instrument')
  const introduction = page.locator('.signature-entry')
  await expect(introduction.getByRole('status')).toHaveText('Opening ResearchOS…')
  if (process.env.LANDING_REVIEW_DIR && info.project.name === 'desktop-light') {
    const dir = path.resolve(process.env.LANDING_REVIEW_DIR)
    await mkdir(dir, { recursive: true })
    await page.screenshot({ path: path.join(dir, 'branded-introduction.png') })
  }
  await waitForHomepage(page)
  await expect(instrument.locator('canvas')).toHaveCount(0)
  await instrument.scrollIntoViewIfNeeded()
  await expect(instrument).toHaveAttribute('data-renderer', 'loading')
  await instrument.getByLabel('Parameter q').selectOption('5')
  await expect(instrument.getByText('K(2, 5)', { exact: true })).toBeVisible()
  await instrument.getByLabel('Parameter q').selectOption('3')
  openScene()
  await expect(instrument).toHaveAttribute('data-renderer', 'ready', { timeout: 25000 })
  const canvas = instrument.locator('canvas')
  await expect(canvas).toBeVisible()
  const still = await canvas.screenshot()
  await instrument.getByRole('button', { name: 'Wireframe' }).press('Enter')
  await expect(instrument.getByRole('button', { name: 'Wireframe' })).toHaveAttribute(
    'aria-pressed',
    'true',
  )
  expect((await canvas.screenshot()).equals(still)).toBe(false)
  await instrument.getByLabel('Parameter q').selectOption('5')
  await instrument.getByLabel('Parameter p').selectOption('3')
  await expect(instrument.getByText('K(3, 5)', { exact: true })).toBeVisible()
  await expect(instrument.locator('option[value="6"]')).toBeDisabled()
  await instrument.getByLabel('Camera perspective').selectOption('front')
  for (const label of ['Rotate left', 'Rotate right', 'Zoom in', 'Zoom out', 'Reset camera']) {
    await instrument.getByRole('button', { name: label }).press('Enter')
  }
  await expect(instrument.getByLabel('Camera perspective')).toHaveValue('angled')
  await instrument.getByRole('button', { name: 'Solid' }).click()
  const beforeDrag = await canvas.screenshot()
  const bounds = (await canvas.boundingBox())!
  await page.mouse.move(bounds.x + bounds.width * 0.48, bounds.y + bounds.height * 0.46)
  await page.mouse.down()
  await page.mouse.move(bounds.x + bounds.width * 0.62, bounds.y + bounds.height * 0.4, {
    steps: 6,
  })
  await page.mouse.up()
  expect((await canvas.screenshot()).equals(beforeDrag)).toBe(false)
  expect(failures).toEqual([])
  await page.reload()
  await waitForHomepage(page)
  expect(await page.evaluate(() => sessionStorage.getItem('researchos.entry.v2'))).toBe('seen')
})

test('a stalled scene can be skipped and internal navigation keeps the intro dismissed', async ({
  page,
}) => {
  let release!: () => void
  const paused = new Promise<void>((resolve) => {
    release = resolve
  })
  await page.route(/\/assets\/KnotScene-.*\.js$/, async (route) => {
    await paused
    await route.continue()
  })
  await page.goto('/', { waitUntil: 'domcontentloaded' })
  await page.getByRole('button', { name: 'Skip introduction' }).press('Enter')
  await waitForHomepage(page)
  await expect(page.locator('main')).toBeFocused()
  release()
  await page.locator('.signature-editorial').getByRole('link', { name: 'Create workspace' }).click()
  await expect(page).toHaveURL(/\/register$/)
  await expect(page.locator('.signature-entry')).toHaveCount(0)
  await expect(page.getByRole('heading', { name: 'Create your workspace' })).toBeVisible()
  await page.getByRole('banner').getByRole('link', { name: 'ResearchOS home' }).click()
  await waitForHomepage(page)
})

test('research map connects neighbours and reveals project context', async ({ page }) => {
  await page.goto('/#features')
  await waitForHomepage(page)
  const map = page.getByRole('group', { name: 'Research relationships' })
  expect(
    await map.evaluate((plot) => {
      const bounds = plot.getBoundingClientRect()
      return [...plot.querySelectorAll('button')].every((button) => {
        const rect = button.getBoundingClientRect()
        return (
          rect.left >= bounds.left &&
          rect.right <= bounds.right &&
          rect.top >= bounds.top &&
          rect.bottom <= bounds.bottom
        )
      })
    }),
  ).toBe(true)
  const sources = map.getByRole('button', { name: 'Sources' })
  await sources.hover()
  await expect(map.getByRole('button', { name: 'Question' })).toHaveAttribute(
    'data-related',
    'true',
  )
  await expect(map.getByRole('button', { name: 'Next steps' })).not.toHaveAttribute(
    'data-related',
    'true',
  )
  await sources.press('Enter')
  await expect(sources).toHaveAttribute('aria-pressed', 'true')
  const detail = page.getByRole('complementary', { name: 'Selected relationship' })
  await expect(detail.getByRole('heading', { name: 'Sources' })).toBeVisible()
  await expect(detail.getByText('Project description', { exact: true })).toBeVisible()
  await detail.getByRole('button', { name: 'Observations' }).click()
  await expect(detail.getByRole('heading', { name: 'Observations' })).toBeVisible()
})

test('workspace preview, themes, anchors and mobile navigation', async ({ page }) => {
  await page.goto('/')
  await waitForHomepage(page)
  await page.getByRole('link', { name: 'See a sample project' }).click()
  await expect(page).toHaveURL(/#product$/)
  const mobile = page.getByRole('button', { name: 'Open site navigation' })
  if (await mobile.isVisible()) {
    await mobile.press('Enter')
    const drawer = page.getByRole('dialog', { name: 'Explore ResearchOS' })
    await expect(drawer.getByRole('link', { name: 'Log in' })).toHaveAttribute('href', '/login')
    await expect(drawer.getByRole('link', { name: 'Create workspace' })).toHaveAttribute(
      'href',
      '/register',
    )
    await expect(drawer.getByRole('link', { name: 'Instrument' })).toHaveAttribute(
      'href',
      '#instrument',
    )
    await drawer.getByRole('link', { name: 'Product overview' }).click()
    await expect(drawer).toBeHidden()
  } else {
    const nav = page.getByRole('navigation', { name: 'Main navigation', exact: true })
    await nav.getByRole('link', { name: 'Product overview' }).click()
    await expect(nav.getByRole('link', { name: 'Product overview' })).toHaveAttribute(
      'aria-current',
      'location',
    )
  }
  await expect(page).toHaveURL(/#product$/)
  const demo = page.locator('#product')
  await expect(demo.getByText('Sample data', { exact: true })).toBeVisible()
  await demo.getByLabel('Filter sample projects').selectOption('Literature')
  await expect(demo.getByRole('button', { name: /Coastal sediment atlas/ })).toHaveCount(0)
  await demo.getByRole('button', { name: /Microscopy methods/ }).click()
  await expect(demo.getByRole('heading', { name: 'Microscopy methods' })).toBeVisible()
  await demo.getByRole('searchbox').fill('no matches')
  await expect(demo.getByText('No matching projects')).toBeVisible()
  await demo.getByRole('button', { name: 'Clear filters' }).click()
  await demo.getByRole('tab', { name: 'Projects' }).focus()
  await page.keyboard.press('ArrowRight')
  await expect(demo.getByRole('tabpanel', { name: 'Overview' })).toBeVisible()
  await expect(demo.getByText('4 projects created in the last 7 days')).toBeVisible()
  await demo.getByRole('button', { name: /Citation networks/ }).click()
  await expect(demo.getByRole('heading', { name: 'Citation networks' })).toBeVisible()
  await demo.getByRole('tab', { name: 'Overview' }).click()
  await demo.getByRole('button', { name: 'Browse projects' }).click()
  await expect(demo.getByRole('tabpanel', { name: 'Projects' })).toBeVisible()
  await page.getByRole('button', { name: 'Explore this project' }).press('Enter')
  await expect(demo.getByRole('heading', { name: 'Open an investigation.' })).toBeFocused()
  await expect(demo.getByRole('heading', { name: 'Coastal sediment atlas' })).toBeVisible()
  await expect(
    page
      .getByRole('navigation', { name: 'Footer navigation' })
      .getByRole('link', { name: 'GitHub' }),
  ).toHaveAttribute('href', 'https://github.com/Shreyas408315/ResearchOS')
})

test('reduced motion and unavailable WebGL preserve the experience', async ({ page }) => {
  await page.emulateMedia({ reducedMotion: 'reduce' })
  await page.addInitScript(() => {
    const original = HTMLCanvasElement.prototype.getContext
    HTMLCanvasElement.prototype.getContext = function (kind: string, options?: unknown) {
      if (kind.startsWith('webgl')) return null
      return original.call(this, kind as '2d', options)
    } as typeof original
  })
  await page.goto('/#instrument')
  const instrument = page.locator('.instrument')
  await instrument.scrollIntoViewIfNeeded()
  await expect(instrument).toHaveAttribute('data-renderer', 'projection')
  await waitForHomepage(page)
  await expect(instrument.locator('.knot-projection')).toBeVisible()
  const first = await instrument.locator('.knot-projection path').first().getAttribute('d')
  await instrument.getByLabel('Parameter q').selectOption('5')
  await expect(instrument.locator('.knot-projection path').first()).not.toHaveAttribute('d', first!)
  await expect(page.getByRole('group', { name: 'Research relationships' })).toBeVisible()
  await page.locator('.signature-editorial').getByRole('link', { name: 'Create workspace' }).click()
  await expect(page).toHaveURL(/\/register$/)
})

test('touch orbit opts in without taking over page scrolling', async ({ browser }, info) => {
  test.skip(info.project.name !== 'mobile-dark', 'One Chromium touch fixture')
  const context = await browser.newContext({
    baseURL: info.project.use.baseURL,
    viewport: { width: 390, height: 844 },
    hasTouch: true,
    isMobile: true,
    deviceScaleFactor: 1,
  })
  try {
    const page = await context.newPage()
    await page.goto('/#instrument')
    const instrument = page.locator('.instrument')
    await instrument.scrollIntoViewIfNeeded()
    await expect(instrument).toHaveAttribute('data-renderer', 'ready', { timeout: 25000 })
    await waitForHomepage(page)
    const toggle = instrument.getByRole('button', { name: 'Touch orbit' })
    await expect(toggle).toHaveAttribute('aria-pressed', 'false')
    await expect(instrument.locator('.scope-graphics')).toHaveCSS('pointer-events', 'none')
    await toggle.tap()
    await expect(toggle).toHaveAttribute('aria-pressed', 'true')
    const canvas = instrument.locator('canvas')
    await canvas.scrollIntoViewIfNeeded()
    const initial = await canvas.screenshot()
    const bounds = (await canvas.boundingBox())!
    const x = bounds.x + bounds.width / 2
    const y = bounds.y + bounds.height / 2
    const cdp = await context.newCDPSession(page)
    await cdp.send('Input.dispatchTouchEvent', { type: 'touchStart', touchPoints: [{ x, y }] })
    await cdp.send('Input.dispatchTouchEvent', {
      type: 'touchMove',
      touchPoints: [{ x: x + 60, y: y - 35 }],
    })
    await cdp.send('Input.dispatchTouchEvent', { type: 'touchEnd', touchPoints: [] })
    expect((await canvas.screenshot()).equals(initial)).toBe(false)
  } finally {
    await context.close()
  }
})

test('capture homepage at the six release viewports', async ({ page, browser }, info) => {
  test.skip(
    !process.env.LANDING_REVIEW_DIR || info.project.name !== 'desktop-light',
    'Optional screenshot pass',
  )
  const dir = path.resolve(process.env.LANDING_REVIEW_DIR!)
  await mkdir(dir, { recursive: true })
  for (const viewport of viewports) {
    const phone = viewport.width <= 390
    const context = await browser.newContext({
      baseURL: info.project.use.baseURL,
      viewport,
      isMobile: phone,
      hasTouch: phone,
      colorScheme: phone ? 'dark' : 'light',
      reducedMotion: 'reduce',
    })
    try {
      const capture = await context.newPage()
      await capture.goto('/')
      await waitForHomepage(capture)
      expect(await capture.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(
        true,
      )
      expect(
        await capture.locator('.nav-inner').evaluate((header) => {
          const bounds = header.getBoundingClientRect()
          const groups = Array.from(header.children, (item) => item.getBoundingClientRect()).filter(
            (box) => box.width > 0,
          )
          return groups.every(
            (box, index) =>
              box.left >= (groups[index - 1]?.right ?? bounds.left) - 1 &&
              box.right <= bounds.right + 1,
          )
        }),
      ).toBe(true)
      await capture.evaluate(() => document.fonts.ready)
      const size = viewport.width + 'x' + viewport.height
      await capture.screenshot({ path: path.join(dir, size + '.png'), animations: 'disabled' })
      const instrument = capture.locator('.instrument')
      await instrument.scrollIntoViewIfNeeded()
      await expect(instrument).toHaveAttribute('data-renderer', 'ready', { timeout: 25000 })
      await capture.screenshot({
        path: path.join(dir, size + '-page.png'),
        fullPage: true,
        animations: 'disabled',
      })
    } finally {
      await context.close()
    }
  }
  await page.setViewportSize({ width: 1440, height: 900 })
  await page.emulateMedia({ colorScheme: 'dark', reducedMotion: 'reduce' })
  await page.goto('/#instrument')
  await page.locator('.instrument').scrollIntoViewIfNeeded()
  await expect(page.locator('.instrument')).toHaveAttribute('data-renderer', 'ready', {
    timeout: 25000,
  })
  await waitForHomepage(page)
  await page.getByRole('button', { name: 'Wireframe' }).press('Enter')
  await page.screenshot({ path: path.join(dir, 'wireframe.png'), animations: 'disabled' })
  await page.locator('#features').scrollIntoViewIfNeeded()
  await page
    .locator('#features')
    .screenshot({ path: path.join(dir, 'research-story.png'), animations: 'disabled' })
  await page.locator('#product').scrollIntoViewIfNeeded()
  await page
    .locator('.demo-shell')
    .screenshot({ path: path.join(dir, 'workspace-preview.png'), animations: 'disabled' })
  await page.getByRole('tab', { name: 'Overview' }).click()
  await page
    .locator('.demo-shell')
    .screenshot({ path: path.join(dir, 'dashboard-preview.png'), animations: 'disabled' })
})
