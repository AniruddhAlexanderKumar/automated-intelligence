// Needs the API and worker running (see docs/DEPLOYMENT.md). Uses a synthetic invoice with a wrong total.
import { expect, test } from '@playwright/test'
import { readFileSync, statSync } from 'node:fs'
import { fileURLToPath } from 'node:url'

test('register → upload → correct → approve → download Excel', async ({ page }) => {
  const shot = (name: string) => process.env.SHOTS ? page.screenshot({ path: `${process.env.SHOTS}/${name}.png` }) : undefined
  await page.goto('/')
  await page.getByRole('button', { name: 'Create an account' }).click()
  await page.getByLabel('Your name').fill('Asha Kulkarni')
  await page.getByLabel('Work email').fill(`asha+${Date.now()}@example.com`)
  await page.getByLabel('Password').fill('a-very-long-password')
  await page.getByRole('button', { name: 'Create account' }).click()
  await page.getByLabel('Organisation name').fill('Kulkarni & Co')
  await page.getByRole('button', { name: 'Create workspace' }).click()

  await page.getByLabel('Choose files').setInputFiles(fileURLToPath(new URL('./fixtures/invoice.pdf', import.meta.url)))
  await expect(page.getByText('1 accepted, 0 rejected')).toBeVisible()
  await page.getByRole('button', { name: 'Track processing' }).click()
  await expect(page.getByText('1 of 1 finished')).toBeVisible({ timeout: 120_000 })
  await page.getByRole('button', { name: 'Open' }).click()

  await expect(page.getByRole('img', { name: 'Page 1' })).toBeVisible()
  await expect(page.getByLabel('Invoice number')).toHaveValue('INV-2026-1003')
  await expect(page.getByText(/does not equal total/)).toBeVisible()
  await expect(page.getByRole('button', { name: 'Approve' })).toBeDisabled()
  await shot('review')

  const sub = Number(await page.getByLabel('Subtotal').inputValue())
  const tax = Number(await page.getByLabel('Tax', { exact: true }).inputValue())
  const total = (sub + tax).toFixed(2)
  await page.getByLabel('Total', { exact: true }).fill(total)
  await page.getByRole('button', { name: 'Save changes' }).click()
  await expect(page.getByText('Changes saved')).toBeVisible()
  await page.getByRole('button', { name: 'Approve' }).click()
  await expect(page.getByRole('button', { name: 'Approved ✓' })).toBeVisible()

  await page.getByRole('link', { name: 'Documents', exact: true }).click()
  await page.getByLabel('Select all').check()
  const [download] = await Promise.all([page.waitForEvent('download'), page.getByRole('button', { name: 'Export' }).click()])
  const path = await download.path()
  expect(download.suggestedFilename()).toMatch(/\.xlsx$/)
  expect(statSync(path).size).toBeGreaterThan(4000)
  expect(readFileSync(path).subarray(0, 2).toString()).toBe('PK')
  if (process.env.SHOTS) await download.saveAs(`${process.env.SHOTS}/export.xlsx`)
  await shot('documents')
  await page.getByRole('link', { name: 'Overview' }).click()
  await expect(page.getByText('1 / 20')).toBeVisible()
  await shot('overview')
})
