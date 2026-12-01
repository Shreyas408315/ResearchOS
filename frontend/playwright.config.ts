import { defineConfig } from '@playwright/test'

export default defineConfig({
  testDir: './tests',
  timeout: 90000,
  workers: 1,
  use: {
    baseURL: process.env.E2E_BASE_URL || 'http://127.0.0.1:8080',
    channel: process.env.PW_CHANNEL || undefined,
    screenshot: 'only-on-failure',
  },
  projects: [
    {
      name: 'desktop-light',
      use: { viewport: { width: 1440, height: 900 }, colorScheme: 'light' },
    },
    { name: 'tablet-light', use: { viewport: { width: 768, height: 1024 }, colorScheme: 'light' } },
    { name: 'mobile-dark', use: { viewport: { width: 390, height: 844 }, colorScheme: 'dark' } },
    {
      name: 'wide-review',
      testMatch: 'design-review.spec.ts',
      use: { viewport: { width: 1920, height: 1080 }, colorScheme: 'light' },
    },
    {
      name: 'laptop-review',
      testMatch: 'design-review.spec.ts',
      use: { viewport: { width: 1024, height: 768 }, colorScheme: 'dark' },
    },
    {
      name: 'small-phone-review',
      testMatch: 'design-review.spec.ts',
      use: { viewport: { width: 360, height: 800 }, colorScheme: 'light' },
    },
  ],
})
