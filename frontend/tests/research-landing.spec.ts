import { mkdir } from 'node:fs/promises'
import path from 'node:path'
import { test, expect } from '@playwright/test'

const viewports = [
  { width: 1920, height: 1080 },
  { width: 1440, height: 900 },
  { width: 1024, height: 768 },
  { width: 768, height: 1024 },
  { width: 390, height: 844 },
  { width: 360, height: 800 },
]

test('instrument initializes and responds to keyboard, pointer, and mathematical parameters', async ({
  page,
}) => {
  const failures: string[] = []
  page.on('pageerror', (error) => failures.push(error.message))
  page.on('response', (response) => {
    if (response.status() >= 400 && response.request().resourceType() !== 'fetch')
      failures.push(response.url())
  })

  let openScene!: () => void
  const blocked = new Promise<void>((resolve) => {
    openScene = resolve
  })
  await page.route(/\/assets\/KnotScene-.*\.js$/, async (route) => {
    await blocked
    await route.continue()
  })
  await page.goto('/', { waitUntil: 'domcontentloaded' })
  const instrument = page.locator('.instrument')
  await expect(page.getByRole('heading', { level: 1 })).toBeVisible()
  await expect(
    instrument.getByRole('status').filter({ hasText: 'Initializing 3D study' }),
  ).toBeVisible()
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
})

test('workspace preview, themes, anchors and mobile navigation', async ({ page }) => {
  await page.goto('/')
  const mobile = page.getByRole('button', { name: 'Open site navigation' })
  if (await mobile.isVisible()) {
    await mobile.press('Enter')
    const drawer = page.getByRole('dialog', { name: 'Explore ResearchOS' })
    await expect(drawer.getByRole('link', { name: 'Log in' })).toHaveAttribute('href', '/login')
    await expect(drawer.getByRole('link', { name: 'Create workspace' })).toHaveAttribute(
      'href',
      '/register',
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
  await page.keyboard.press('ArrowLeft')
  await expect(demo.getByRole('tabpanel', { name: 'Overview' })).toBeVisible()
  await demo.getByRole('button', { name: 'Browse projects' }).click()
  await expect(demo.getByRole('tabpanel', { name: 'Projects' })).toBeVisible()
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
  await page.goto('/')
  const instrument = page.locator('.instrument')
  await expect(instrument).toHaveAttribute('data-renderer', 'projection')
  await expect(instrument.locator('.knot-projection')).toBeVisible()
  const first = await instrument.locator('.knot-projection path').first().getAttribute('d')
  await instrument.getByLabel('Parameter q').selectOption('5')
  await expect(instrument.locator('.knot-projection path').first()).not.toHaveAttribute('d', first!)
  const diagram = page.getByRole('img', { name: /Concept diagram/ })
  await expect(diagram).toBeVisible()
  expect(
    await diagram.locator('.network-project').evaluate((element: SVGGraphicsElement) => ({
      x: Math.round(element.getCTM()!.e),
      y: Math.round(element.getCTM()!.f),
    })),
  ).not.toEqual({ x: 0, y: 0 })
  await page.locator('.research-intro').getByRole('link', { name: 'Create workspace' }).click()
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
    await page.goto('/')
    const instrument = page.locator('.instrument')
    await expect(instrument).toHaveAttribute('data-renderer', 'ready', { timeout: 25000 })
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
      await expect(capture.locator('.instrument')).toHaveAttribute('data-renderer', 'ready', {
        timeout: 25000,
      })
      const dashboardImage = capture.locator('.research-return img')
      await dashboardImage.scrollIntoViewIfNeeded()
      await expect
        .poll(() => dashboardImage.evaluate((img: HTMLImageElement) => img.naturalWidth))
        .toBe(838)
      await capture.evaluate(() => window.scrollTo(0, 0))
      expect(await capture.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(
        true,
      )
      await capture.evaluate(() => document.fonts.ready)
      const size = viewport.width + 'x' + viewport.height
      await capture.screenshot({ path: path.join(dir, size + '.png'), animations: 'disabled' })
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
  await page.goto('/')
  await expect(page.locator('.instrument')).toHaveAttribute('data-renderer', 'ready', {
    timeout: 25000,
  })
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
})
