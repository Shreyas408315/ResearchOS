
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

const stages = ['Question', 'Project', 'Context', 'Library', 'Return']

async function waitForHomepage(page: Page) {
  await expect(
    page.getByRole('heading', { name: /Start with a question.*Follow the thread/ }),
  ).toBeVisible({ timeout: 25000 })
  await expect(page.locator('.signature-entry')).toHaveCount(0)
}

async function goToStage(page: Page, stage: number) {
  const chapter = page.locator('#instrument')
  if (await chapter.getAttribute('data-pinned') === 'true') {
    await chapter.evaluate((element, index) => {
      const bounds = element.getBoundingClientRect()
      const sticky = element.firstElementChild!
      const top = Number.parseFloat(getComputedStyle(sticky).top)
      const travel = bounds.height - sticky.getBoundingClientRect().height
      window.scrollTo({ top: window.scrollY + bounds.top - top + travel * index / 4, behavior: 'instant' })
    }, stage)
  } else {
    await chapter.getByRole('button', { name: stages[stage], exact: true }).click()
  }
  await expect(chapter).toHaveAttribute('data-stage', stages[stage])
  await expect(chapter.getByRole('button', { name: stages[stage], exact: true })).toHaveAttribute('aria-current', 'step')
}

test('a stalled application bundle keeps a visible reload option', async ({ page }, info) => {
  test.skip(info.project.name !== 'desktop-light', 'One HTML bootstrap fixture')
  const entryBundle = /\/assets\/index-.*\.js$/
  await page.route(entryBundle, (route) => route.abort())
  await page.goto('/')
  const shell = page.locator('#signature-bootstrap')
  await expect(shell.getByRole('status')).toHaveText('Starting ResearchOS…')
  await expect(shell.getByRole('status')).toContainText('taking longer to start', { timeout: 12000 })
  await expect(shell.getByRole('link', { name: 'Reload ResearchOS' })).toHaveAttribute('href', '/')
  await page.unroute(entryBundle)
  await shell.getByRole('link', { name: 'Reload ResearchOS' }).click()
  await waitForHomepage(page)
})

test('the constellation follows page scroll and exposes equivalent keyboard controls', async ({ page }) => {
  const failures: string[] = []
  page.on('pageerror', (error) => failures.push(error.message))
  page.on('console', (message) => {
    if (message.type() === 'error' && /shader error|VALIDATE_STATUS/i.test(message.text())) {
      failures.push(message.text())
    }
  })
  await page.goto('/#instrument')
  await waitForHomepage(page)
  const chapter = page.locator('#instrument')
  const viewport = page.locator('.constellation-viewport')
  const pinned = (page.viewportSize()?.width ?? 0) >= 900
  await expect(viewport).toHaveAttribute('data-renderer', pinned ? 'ready' : 'projection', { timeout: 25000 })
  await expect(chapter).toHaveAttribute('data-pinned', String(pinned))
  await expect(chapter.getByRole('button', { name: 'Previous stage' })).toBeDisabled()
  await expect(chapter.getByRole('heading', { name: 'A question takes shape.' })).toBeVisible()
  const model = pinned ? viewport.locator('canvas') : chapter.locator('.constellation-inline .constellation-projection')
  const initialModel = await model.screenshot()
  await chapter.getByRole('button', { name: 'Next stage' }).press('Enter')
  await expect(chapter).toHaveAttribute('data-stage', 'Project')
  await expect(chapter.getByRole('heading', { name: 'Give the investigation a name.' })).toBeVisible()
  await expect.poll(async () => (await model.screenshot()).equals(initialModel)).toBe(false)
  await chapter.getByRole('button', { name: 'Context', exact: true }).click()
  await expect(chapter).toHaveAttribute('data-stage', 'Context')
  await expect(chapter.getByText('Name and description', { exact: true })).toBeVisible()

  await goToStage(page, 3)
  await expect(chapter.getByRole('heading', { name: 'Find the right work among your projects.' })).toBeVisible()
  if (pinned) {
    expect(Math.round((await chapter.locator('.constellation-sticky').boundingBox())!.y)).toBe(70)
    const beforeRotate = await model.screenshot()
    await chapter.getByRole('button', { name: 'Rotate model right' }).press('Enter')
    await expect.poll(async () => (await model.screenshot()).equals(beforeRotate)).toBe(false)
  } else {
    await expect(viewport.locator('canvas')).toHaveCount(0)
  }
  await goToStage(page, 4)
  await expect(chapter.getByRole('heading', { name: 'Pick up where you left off.' })).toBeVisible()
  await expect(chapter.getByRole('link', { name: 'Open the sample workspace' })).toHaveAttribute('href', '#product')
  await expect(chapter.getByRole('button', { name: 'Next stage' })).toBeDisabled()
  await chapter.getByRole('link', { name: 'Inspect the map' }).click()
  await expect(page).toHaveURL(/#features$/)
  await expect(page.getByRole('group', { name: 'Research relationships' })).toBeInViewport()
  expect(failures).toEqual([])
})

test('one scene follows featured selection, menu and demo; a lost context restores the poster', async ({ page }, info) => {
  test.skip(info.project.name !== 'desktop-light', 'One browser fixture for persistent desktop WebGL')
  await page.goto('/#instrument')
  await waitForHomepage(page)
  const field = page.locator('.constellation-viewport')
  await expect(field).toHaveAttribute('data-renderer', 'ready', { timeout: 25000 })
  const canvas = await field.locator('canvas').elementHandle()
  expect(canvas).toBeTruthy()
  const sameCanvas = () => canvas!.evaluate((node) => node === document.querySelector('.constellation-viewport canvas'))
  await page.locator('#features').evaluate((element) => element.scrollIntoView({ behavior: 'instant' }))
  await expect(field).toHaveAttribute('data-composition', 'map')
  expect(await sameCanvas()).toBe(true)
  const featured = page.locator('#examples')
  await featured.evaluate((element) => element.scrollIntoView({ behavior: 'instant' }))
  await expect(field).toHaveAttribute('data-composition', 'coasts')
  await featured.getByRole('button', { name: 'Canopy temperature study' }).hover()
  await expect(field).toHaveAttribute('data-composition', 'canopy')
  await expect(featured.getByRole('heading', { name: /How much cooler/ })).toBeVisible()
  const citations = featured.getByRole('button', { name: 'Citation networks' })
  await citations.focus()
  await expect(citations).toHaveAttribute('aria-pressed', 'true')
  await expect(field).toHaveAttribute('data-composition', 'citations')
  await expect(featured.getByRole('article', { name: 'Selected project preview' })
    .getByText(/Review the references in a reading list/)).toBeVisible()
  expect(await sameCanvas()).toBe(true)

  const menu = page.getByRole('button', { name: 'Open site navigation' })
  await menu.press('Enter')
  const overlay = page.getByRole('dialog', { name: 'Explore ResearchOS' })
  await expect(overlay.getByRole('button', { name: 'Close site navigation' })).toBeFocused()
  await expect(overlay.getByRole('link', { name: /^Featured projects/ })).toHaveAttribute('aria-current', 'location')
  await expect(field).toHaveAttribute('data-composition', 'menu')
  expect(await sameCanvas()).toBe(true)
  await page.keyboard.press('Escape')
  await expect(menu).toBeFocused()
  await expect(field).toHaveAttribute('data-composition', 'citations')
  await featured.getByRole('link', { name: 'Open in sample workspace' }).click()
  await expect(page.locator('#product').getByRole('heading', { name: 'Citation networks' })).toBeVisible()
  await expect(page.getByRole('heading', { name: 'Open an investigation.' })).toBeFocused()
  await expect(field).toHaveAttribute('data-visible', 'false')
  expect(await sameCanvas()).toBe(true)

  await page.locator('#instrument').evaluate((element) => element.scrollIntoView({ behavior: 'instant' }))
  await canvas!.evaluate((node) => { node.dispatchEvent(new Event('webglcontextlost', { cancelable: true })) })
  await expect(field).toHaveAttribute('data-renderer', 'projection')
  await expect(field.locator('.projection-seed')).toBeVisible()
  await page.locator('#instrument').getByRole('button', { name: 'Context', exact: true }).press('Enter')
  await expect(page.locator('#instrument')).toHaveAttribute('data-stage', 'Context')
})

test('the introduction stays dismissible before the 3D bundle loads', async ({ page }) => {
  let release!: () => void
  const paused = new Promise<void>((resolve) => { release = resolve })
  await page.route(/\/assets\/ConstellationScene-.*\.js$/, async (route) => {
    await paused
    await route.continue()
  })
  await page.route(/\/assets\/geist-.*\.woff2$/, async (route) => {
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
  await expect(page.getByRole('heading', { name: 'Create your workspace' })).toBeVisible()
  await page.getByRole('banner').getByRole('link', { name: 'ResearchOS home' }).click()
  await waitForHomepage(page)
  await page.reload({ waitUntil: 'domcontentloaded' })
  await expect(page.locator('html')).not.toHaveAttribute('data-signature-entry', 'pending')
  await waitForHomepage(page)
})

test('the map reveals the fields saved on the sample project', async ({ page }) => {
  await page.goto('/#features')
  await waitForHomepage(page)
  const map = page.getByRole('group', { name: 'Research relationships' })
  expect(await map.evaluate((plot) => {
    const bounds = plot.getBoundingClientRect()
    return [...plot.querySelectorAll('button')].every((button) => {
      const rect = button.getBoundingClientRect()
      return rect.left >= bounds.left && rect.right <= bounds.right &&
        rect.top >= bounds.top && rect.bottom <= bounds.bottom
    })
  })).toBe(true)

  const description = map.getByRole('button', { name: 'Description' })
  await description.hover()
  await expect(map.getByRole('button', { name: 'Project' })).toHaveAttribute('data-related', 'true')
  await expect(map.getByRole('button', { name: 'Return' })).not.toHaveAttribute('data-related', 'true')
  await description.press('Enter')
  await expect(description).toHaveAttribute('aria-pressed', 'true')
  const detail = page.getByRole('complementary', { name: 'Selected relationship' })
  await expect(detail.getByRole('heading', { name: 'Description' })).toBeVisible()
  await expect(detail.getByText(/Catalog sediment samples from three transects/)).toBeVisible()
  await map.getByRole('button', { name: 'Name', exact: true }).click()
  await expect(detail.getByText(/Coastal sediment atlas/)).toBeVisible()
  await page.getByRole('button', { name: 'Research context', exact: true }).click()
  await map.getByRole('button', { name: 'Field notes', exact: true }).press('Enter')
  await expect(detail.getByRole('heading', { name: 'Field notes' })).toBeVisible()
  await expect(detail.getByText(/writing prompts for the project description/)).toBeVisible()
  await page.getByRole('button', { name: 'Saved record', exact: true }).press('Enter')
  await detail.getByRole('link', { name: 'Open the sample workspace' }).click()
  await expect(page).toHaveURL(/#product$/)
})

test('the sample workspace works through the menu, search, filters, tabs, and return link', async ({ page }) => {
  await page.goto('/')
  await waitForHomepage(page)
  await expect(page.locator('#product')).toBeAttached()
  await expect(page.locator('#product').getByRole('tablist')).toHaveCount(0)
  await page.keyboard.press('Tab')
  const skip = page.getByRole('link', { name: 'Skip to content' })
  await expect(skip).toBeFocused()
  expect(await skip.evaluate((link) => {
    const { x, y, width, height } = link.getBoundingClientRect()
    return document.elementFromPoint(x + width / 2, y + height / 2) === link
  })).toBe(true)
  await page.getByRole('link', { name: 'Follow the story' }).click()
  await expect(page).toHaveURL(/#instrument$/)
  const mobile = page.getByRole('button', { name: 'Open site navigation' })
  if (await mobile.isVisible()) {
    await mobile.press('Enter')
    const drawer = page.getByRole('dialog', { name: 'Explore ResearchOS' })
    await expect(drawer.getByRole('link', { name: 'Log in' })).toHaveAttribute('href', '/login')
    await expect(drawer.getByRole('link', { name: 'Create workspace' })).toHaveAttribute('href', '/register')
    await expect(drawer.getByRole('link', { name: /^Constellation/ })).toHaveAttribute('href', '#instrument')
    await drawer.getByRole('link', { name: 'Product overview' }).click()
    await expect(drawer).toBeHidden()
  } else {
    const nav = page.getByRole('navigation', { name: 'Main navigation', exact: true })
    await nav.getByRole('link', { name: 'Product overview' }).click()
    await expect(nav.getByRole('link', { name: 'Product overview' })).toHaveAttribute('aria-current', 'location')
  }
  await expect(page).toHaveURL(/#product$/)
  const demo = page.locator('#product')
  await expect(demo.getByText('Sample data', { exact: true })).toBeVisible()
  await demo.getByLabel('Filter sample projects').selectOption('7')
  await expect(demo.getByRole('button', { name: /Microscopy methods/ })).toHaveCount(0)
  await demo.getByRole('button', { name: /Canopy temperature study/ }).click()
  await expect(demo.getByRole('heading', { name: 'Canopy temperature study' })).toBeVisible()
  await demo.getByRole('searchbox').fill('no matches')
  await expect(demo.getByText('No matching projects')).toBeVisible()
  await demo.getByRole('button', { name: 'Clear filters' }).click()
  await demo.getByRole('tab', { name: 'Projects' }).press('ArrowRight')
  await expect(demo.getByRole('tabpanel', { name: 'Overview' })).toBeVisible()
  await expect(demo.getByText('3 projects created in the last 7 days')).toBeVisible()
  await demo.getByRole('button', { name: /Citation networks/ }).click()
  await expect(demo.getByRole('heading', { name: 'Citation networks' })).toBeVisible()
  await page.getByRole('button', { name: 'Reopen the sample project' }).press('Enter')
  await expect(demo.getByRole('heading', { name: 'Open an investigation.' })).toBeFocused()
  await expect(demo.getByRole('heading', { name: 'Coastal sediment atlas' })).toBeVisible()
  await expect(page.getByRole('navigation', { name: 'Footer navigation' }).getByRole('link', { name: 'GitHub' }))
    .toHaveAttribute('href', 'https://github.com/Shreyas408315/ResearchOS')
  await page.reload()
  await expect(demo.getByRole('tab', { name: 'Projects' })).toBeInViewport()
})

test('reduced motion and unavailable WebGL preserve fully operable stages', async ({ page }) => {
  await page.emulateMedia({ reducedMotion: 'reduce' })
  await page.addInitScript(() => {
    const original = HTMLCanvasElement.prototype.getContext
    HTMLCanvasElement.prototype.getContext = function (kind: string, options?: unknown) {
      if (kind.startsWith('webgl')) return null
      return original.call(this, kind as '2d', options)
    } as typeof original
  })
  await page.goto('/#instrument')
  await waitForHomepage(page)
  const chapter = page.locator('#instrument')
  const wide = (page.viewportSize()?.width ?? 0) >= 900
  const poster = wide ? page.locator('.constellation-viewport') : chapter.locator('.constellation-inline')
  await expect(chapter).toHaveAttribute('data-pinned', 'false')
  await expect(page.locator('.constellation-viewport')).toHaveAttribute('data-renderer', 'projection')
  await expect(page.locator('canvas')).toHaveCount(0)
  await expect(poster.locator('.projection-seed')).toBeVisible()
  const last = chapter.getByRole('button', { name: 'Return', exact: true })
  await last.scrollIntoViewIfNeeded()
  const before = await page.evaluate(() => scrollY)
  await last.press('Enter')
  await expect(poster.locator('.projection-return')).toBeVisible()
  expect(await page.evaluate(() => scrollY)).toBe(before)
})

test('touch over the model scrolls the document', async ({ browser }, info) => {
  test.skip(info.project.name !== 'mobile-dark', 'One Chromium touch fixture')
  const context = await browser.newContext({
    baseURL: info.project.use.baseURL,
    viewport: { width: 390, height: 844 },
    hasTouch: true,
    isMobile: true,
  })
  try {
    const page = await context.newPage()
    await page.goto('/#instrument')
    await waitForHomepage(page)
    const viewport = page.locator('.constellation-inline')
    await viewport.scrollIntoViewIfNeeded()
    await expect(page.locator('.constellation-viewport')).toHaveAttribute('data-renderer', 'projection')
    const before = await page.evaluate(() => scrollY)
    const bounds = (await viewport.boundingBox())!
    const x = bounds.x + bounds.width / 2
    const y = bounds.y + bounds.height / 2
    const cdp = await context.newCDPSession(page)
    await cdp.send('Input.dispatchTouchEvent', { type: 'touchStart', touchPoints: [{ x, y }] })
    for (const travel of [24, 55, 95, 140]) {
      await cdp.send('Input.dispatchTouchEvent', { type: 'touchMove', touchPoints: [{ x, y: y - travel }] })
    }
    await cdp.send('Input.dispatchTouchEvent', { type: 'touchEnd', touchPoints: [] })
    await expect.poll(() => page.evaluate(() => scrollY)).toBeGreaterThan(before + 45)
  } finally {
    await context.close()
  }
})

test('capture the public story and product at the six release viewports', async ({ browser }, info) => {
  test.skip(!process.env.LANDING_REVIEW_DIR || info.project.name !== 'desktop-light', 'Optional screenshot pass')
  test.setTimeout(180000)
  const dir = path.resolve(process.env.LANDING_REVIEW_DIR!)
  await mkdir(dir, { recursive: true })
  const captureSectionStyle = '.research-nav, .skip { visibility: hidden }'
  for (const viewport of viewports) {
    const phone = viewport.width <= 390
    const context = await browser.newContext({
      baseURL: info.project.use.baseURL,
      viewport,
      isMobile: phone,
      hasTouch: phone,
      colorScheme: phone || viewport.width === 1024 ? 'dark' : 'light',
      deviceScaleFactor: 1,
    })
    try {
      const capture = await context.newPage()
      await capture.goto('/#instrument')
      await waitForHomepage(capture)
      await expect(capture.locator('.constellation-viewport'))
        .toHaveAttribute('data-renderer', viewport.width >= 900 ? 'ready' : 'projection', { timeout: 25000 })
      await capture.evaluate(async () => { await document.fonts.ready })
      expect(await capture.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true)
      const size = viewport.width + 'x' + viewport.height
      await capture.evaluate(() => window.scrollTo({ top: 0, behavior: 'instant' }))
      await expect(capture.locator('.constellation-viewport')).toHaveAttribute('data-composition', 'opening')
      if (viewport.width >= 900) {
        await capture.locator('.constellation-viewport').evaluate(async (field) => {
          // Flush the new pose's style before collecting its running compositor transitions.
          getComputedStyle(field).translate
          await Promise.allSettled(field.getAnimations().map((animation) => animation.finished))
        })
      }
      if (phone) {
        await expect(capture.locator('.hero-poster')).toBeInViewport({ ratio: 0.85 })
        await expect(capture.locator('.signature-editorial').getByRole('link', { name: 'Create workspace' })).toBeInViewport()
      }
      await capture.screenshot({ path: path.join(dir, size + '.png') })
      for (const index of stages.keys()) {
        await goToStage(capture, index)
        await capture.waitForTimeout(420)
        const file = path.join(dir, size + '-' + stages[index].toLowerCase() + '.png')
        if (viewport.width < 900) {
          await capture.locator('#instrument').screenshot({ path: file, style: captureSectionStyle })
        } else {
          await capture.screenshot({ path: file })
        }
      }
      await capture.locator('#features').evaluate((element) => element.scrollIntoView({ behavior: 'instant' }))
      await expect(capture.locator('.constellation-viewport')).toHaveAttribute('data-composition', 'map')
      await capture.waitForTimeout(420)
      await capture.screenshot({ path: path.join(dir, size + '-map.png') })
      await capture.locator('#examples').evaluate((element) => element.scrollIntoView({ behavior: 'instant' }))
      await expect(capture.locator('.constellation-viewport')).toHaveAttribute('data-composition', 'coasts')
      await capture.waitForTimeout(420)
      await capture.screenshot({ path: path.join(dir, size + '-featured.png') })
      if (viewport.width === 1440) {
        for (const [name, pose] of [['Canopy temperature study', 'canopy'], ['Citation networks', 'citations']]) {
          await capture.locator('#examples').getByRole('button', { name }).focus()
          await expect(capture.locator('.constellation-viewport')).toHaveAttribute('data-composition', pose)
          await capture.waitForTimeout(420)
          await capture.screenshot({ path: path.join(dir, size + '-' + pose + '.png') })
        }
      }
      await capture.getByRole('button', { name: 'Open site navigation' }).click()
      await expect(capture.getByRole('dialog', { name: 'Explore ResearchOS' })).toBeVisible()
      await capture.waitForTimeout(420)
      await capture.screenshot({ path: path.join(dir, size + '-navigation.png') })
      await capture.keyboard.press('Escape')
      await expect(capture.getByRole('dialog', { name: 'Explore ResearchOS' })).toBeHidden()
      const product = capture.locator('#product')
      await product.evaluate((element) => element.scrollIntoView({ behavior: 'instant' }))
      await expect(capture.locator('.constellation-viewport')).toHaveAttribute('data-visible', 'false')
      await expect(product.getByRole('tab', { name: 'Projects' })).toBeVisible()
      await product.screenshot({ path: path.join(dir, size + '-workspace.png'), style: captureSectionStyle })
      if (viewport.width === 1440) {
        await capture.getByRole('tab', { name: 'Overview' }).click()
        await product.screenshot({ path: path.join(dir, size + '-dashboard.png'), style: captureSectionStyle })
      }
    } finally {
      await context.close()
    }
  }
})
