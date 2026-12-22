import { defineConfig } from '@playwright/test'

export default defineConfig({
  testDir: './e2e',
  timeout: 180_000,
  use: { baseURL: process.env.BASE_URL ?? 'http://127.0.0.1:8000', screenshot: 'only-on-failure', viewport: { width: 1366, height: 900 } },
})
