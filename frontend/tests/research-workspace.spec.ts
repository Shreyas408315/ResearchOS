import AxeBuilder from '@axe-core/playwright'
import { expect, test, type Page } from '@playwright/test'

const projectId = '77777777-5555-4444-8333-222222222222'
const documentId = '44444444-5555-4444-8333-222222222222'
const chunkId = '33333333-5555-4444-8333-222222222222'
const conflictChunkId = '33333333-5555-4444-8333-222222222223'
const projectPath = `/projects/${projectId}`
const user = {
  id: '22222222-5555-4444-8333-222222222222',
  full_name: 'Research QA', email: 'research@example.org', is_active: true,
  is_verified: true, created_at: '2026-01-02T08:00:00Z', updated_at: '2026-01-02T08:00:00Z',
}
const project = {
  id: projectId, owner_id: user.id, name: 'Estuary study', description: 'Compare spring sampling results.',
  created_at: user.created_at, updated_at: user.updated_at,
}
const ready = {
  id: documentId, filename: 'field-notes.pdf', title: 'Estuary field notes', author: 'Research team',
  page_count: 7, chunk_count: 12, size_bytes: 124000, status: 'ready',
  error_code: null, can_retry: false,
}
const passage = {
  reference: 1, document_id: documentId, title: ready.title, page: 4, chunk_id: chunkId,
  excerpt: 'The survey recorded salinity at six stations during spring sampling.',
}
const conflictingPassage = {
  ...passage, reference: 2, page: 6, chunk_id: conflictChunkId,
  excerpt: 'The appendix lists eight stations for spring sampling.',
}

async function workspaceMocks(page: Page, initial = 'empty') {
  let state = initial
  let listError = initial === 'failed'
  let firstList = true
  await page.route('**/api/v1/**', async (route) => {
    const path = new URL(route.request().url()).pathname
    const method = route.request().method()
    if (path.endsWith('/auth/refresh')) {
      return route.fulfill({ json: { access_token: 'browser-test-bearer', token_type: 'bearer', user } })
    }
    if (path.endsWith(projectPath)) return route.fulfill({ json: project })
    if (path.endsWith('/documents') && method === 'POST') {
      expect(route.request().headers()['content-type']).toBe('application/pdf')
      expect(route.request().headers()['x-document-name']).toBe('field-notes.pdf')
      state = 'processing'
      return route.fulfill({ status: 201, json: { ...ready, status: 'queued' } })
    }
    if (path.endsWith('/documents') && method === 'GET') {
      if (firstList) {
        firstList = false
        await new Promise(resolve => setTimeout(resolve, 450))
      }
      if (listError) {
        listError = false
        return route.fulfill({ status: 503, json: { detail: 'Unavailable' } })
      }
      if (state === 'processing') {
        state = 'ready'
        return route.fulfill({ json: [{ ...ready, status: 'processing', page_count: null }] })
      }
      return route.fulfill({ json: state === 'empty' ? [] : [
        state === 'failed' ? { ...ready, status: state, error_code: 'embedding_unavailable', can_retry: true } : ready,
      ] })
    }
    if (path.endsWith('/retry')) {
      state = 'ready'
      return route.fulfill({ status: 202, json: { ...ready, status: 'queued' } })
    }
    if (path.endsWith('/research/ask')) {
      const { question } = route.request().postDataJSON()
      if (question.includes('timeout')) {
        return route.fulfill({ status: 504, json: {
          request_id: 'browser-test-timeout',
          error: { code: 'ambiguous_timeout', message: 'The result is unknown. Gemini may already have processed the request.' },
        } })
      }
      if (question.includes('serial number')) {
        return route.fulfill({ json: {
          status: 'partially_answered', answer: 'The team sampled six stations. [1]',
          missing: 'The instrument serial number is not stated.', citations: [passage],
        } })
      }
      if (question.includes('conflict')) {
        return route.fulfill({ json: {
          status: 'conflicting_evidence',
          answer: 'The survey reports six stations. [1]\n\nThe appendix reports eight stations. [2]',
          citations: [passage, conflictingPassage],
        } })
      }
      const json = question.includes('temperature')
        ? { status: 'insufficient_evidence', answer: 'The documents contain no temperature evidence.', citations: [] }
        : { status: 'answered', answer: 'The team recorded salinity at six stations [1].', citations: [passage] }
      return route.fulfill({ json })
    }
    if (path.endsWith('/sources/' + chunkId)) return route.fulfill({ json: passage })
    if (path.endsWith('/sources/' + conflictChunkId)) return route.fulfill({ json: conflictingPassage })
    if (path.endsWith('/documents/' + documentId) && method === 'DELETE') {
      state = 'empty'
      return route.fulfill({ status: 204 })
    }
    return route.fulfill({ status: 404, json: { detail: 'Missing browser fixture.' } })
  })
}

test('uploads a PDF, reads cited evidence, and confirms deletion', async ({ page }, testInfo) => {
  await workspaceMocks(page)
  await page.goto(projectPath)
  await expect(page.getByRole('status', { name: 'Loading documents' })).toBeVisible()
  await expect(page.getByText('No documents yet')).toBeVisible()
  await page.getByLabel('Choose a PDF').setInputFiles({
    name: 'field-notes.pdf', mimeType: 'application/pdf', buffer: Buffer.from('%PDF-1.7\n%%EOF'),
  })
  await expect(page.getByText('Processing', { exact: true })).toBeVisible()
  await expect(page.getByText('Indexed', { exact: true })).toBeVisible()
  const question = page.getByRole('textbox', { name: 'Research question' })
  await question.fill('What did the team measure?')
  await page.getByRole('button', { name: 'Ask question' }).click()
  await expect(page.getByRole('heading', { name: 'Answer', exact: true })).toBeVisible()
  await expect(page.getByText(/team recorded salinity/)).toBeVisible()
  await page.screenshot({ path: testInfo.outputPath('research-answer.png'), fullPage: true })
  await page.getByRole('button', { name: 'Source 1, Estuary field notes, page 4' }).click()
  const source = page.getByRole('dialog', { name: 'Source passage' })
  await expect(source.getByText('Estuary field notes · Page 4')).toBeVisible()
  await expect(source.getByText(passage.excerpt)).toBeVisible()
  await source.screenshot({ path: testInfo.outputPath('source-passage.png') })
  await source.getByRole('button', { name: 'Close', exact: true }).click()
  await expect(page.getByRole('button', { name: 'Source 1, Estuary field notes, page 4' })).toBeFocused()
  const accessibility = await new AxeBuilder({ page }).include('.research-workspace')
    .withTags(['wcag2a', 'wcag2aa', 'wcag21aa']).analyze()
  expect(accessibility.violations.map(({ id }) => id)).toEqual([])
  expect(await page.locator('.research-workspace').evaluate(element => element.scrollWidth <= element.clientWidth)).toBe(true)

  await question.fill('What was the temperature?')
  await page.getByRole('button', { name: 'Ask question' }).click()
  await expect(page.getByRole('heading', { name: 'Insufficient evidence' })).toBeVisible()
  await page.getByRole('button', { name: 'Delete Estuary field notes' }).click()
  const dialog = page.getByRole('dialog', { name: 'Delete document' })
  await dialog.getByRole('button', { name: 'Cancel' }).click()
  await expect(page.getByText('Indexed', { exact: true })).toBeVisible()
  await page.getByRole('button', { name: 'Delete Estuary field notes' }).click()
  await dialog.getByRole('button', { name: 'Delete document' }).click()
  await expect(page.getByText('No documents yet')).toBeVisible()
})

test('recovers from a library error and retries indexing', async ({ page }) => {
  await workspaceMocks(page, 'failed')
  await page.goto(projectPath)
  await expect(page.getByText('Couldn’t load the documents.')).toBeVisible()
  await page.getByRole('button', { name: 'Try again' }).click()
  await expect(page.getByText('Needs attention')).toBeVisible()
  await expect(page.getByText('Indexing couldn’t reach the embedding service. Try again.')).toBeVisible()
  await page.getByRole('button', { name: 'Retry indexing Estuary field notes' }).click()
  await expect(page.getByText('Indexed', { exact: true })).toBeVisible()
})

test('shows partial answers, conflicts, and uncertain provider outcomes separately', async ({ page }) => {
  await workspaceMocks(page, 'ready')
  await page.goto(projectPath)
  const question = page.getByRole('textbox', { name: 'Research question' })
  const ask = page.getByRole('button', { name: 'Ask question' })
  await question.fill('How many stations and what instrument serial number?')
  await ask.click()
  await expect(page.getByRole('heading', { name: 'Partial answer' })).toBeVisible()
  await expect(page.getByText('What the sources don’t establish')).toBeVisible()
  await expect(page.getByText('The instrument serial number is not stated.', { exact: true })).toBeVisible()

  await question.fill('Do the station counts conflict?')
  await ask.click()
  await expect(page.getByRole('heading', { name: 'Conflicting evidence' })).toBeVisible()
  await page.getByRole('button', { name: 'Source 2, Estuary field notes, page 6' }).click()
  const dialog = page.getByRole('dialog', { name: 'Source passage' })
  await expect(dialog.getByText(conflictingPassage.excerpt)).toBeVisible()
  await dialog.getByRole('button', { name: 'Close', exact: true }).click()

  await question.fill('Simulate a provider timeout')
  await ask.click()
  await expect(page.getByRole('alert')).toContainText('The result is unknown.')
  await expect(page.getByRole('heading', { name: 'Insufficient evidence' })).toHaveCount(0)
})
