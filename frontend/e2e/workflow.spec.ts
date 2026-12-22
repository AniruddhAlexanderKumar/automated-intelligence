// Full acceptance workflow on the Free plan. Needs API, worker and PostgreSQL running, and
// FIXTURES pointing at the output of `python -m tests.samples.workflow_fixtures`.
import { chromium, expect, test } from '@playwright/test'
import { readFileSync, writeFileSync } from 'node:fs'

const dir = process.env.FIXTURES
test.skip(!dir, 'set FIXTURES to run the workflow test')
test.setTimeout(900_000)
const slow = expect.configure({ timeout: 45_000 }) // small test machines page heavily

const HEADER = ['invoice_number', 'invoice_date', 'due_date', 'supplier_name', 'customer_name', 'currency', 'subtotal', 'tax', 'total']
const title = (s: string) => (s.charAt(0).toUpperCase() + s.slice(1)).replace(/_/g, ' ')

test('register → org → 10 invoices → correct → approve → XLSX → search → isolation → quotas', async ({ playwright, baseURL }) => {
  const docs: { file: string; truth: any }[] = JSON.parse(readFileSync(`${dir}/truth.json`, 'utf8'))
  const stamp = Date.now()
  const report: any = { corrections: [], approvedWithOverride: 0 }
  // The browser is closed while documents are processed, so that OCR has the memory on small test machines.
  let browser = await chromium.launch()
  let page = await browser.newPage({ baseURL, viewport: { width: 1366, height: 900 } })
  const api = await playwright.request.newContext({ baseURL })

  await page.goto('/')
  await page.getByRole('button', { name: 'Create an account' }).click()
  await page.getByLabel('Your name').fill('Asha Kulkarni')
  await page.getByLabel('Work email').fill(`asha+${stamp}@example.com`)
  await page.getByLabel('Password').fill('a-very-long-password')
  await page.getByRole('button', { name: 'Create account' }).click()
  await page.getByLabel('Organisation name').fill('Kulkarni & Co')
  await page.getByRole('button', { name: 'Create workspace' }).click()

  for (const d of docs) {
    await page.getByLabel('Choose files').setInputFiles(`${dir}/${d.file}`)
    await slow(page.getByRole('cell', { name: d.file })).toBeVisible()
  }
  const token = await page.evaluate(() => sessionStorage.getItem('automated.session'))
  const auth = { Authorization: `Bearer ${token}` }
  const me = await (await api.get('/api/me', { headers: auth })).json()
  const org = me.organisations[0].id
  const workspace = me.organisations[0].workspaces[0].id
  const list = async (q = '') => (await (await api.get(`/api/orgs/${org}/documents?limit=500${q}`, { headers: auth })).json())
  await browser.close()
  await expect.poll(async () => (await list('&status=needs_review').catch(() => ({ total: -1 }))).total, { timeout: 600_000, intervals: [3000] }).toBe(10)

  browser = await chromium.launch()
  page = await browser.newPage({ baseURL, viewport: { width: 1366, height: 900 } })
  await page.goto('/')
  await page.getByLabel('Work email').fill(`asha+${stamp}@example.com`)
  await page.getByLabel('Password').fill('a-very-long-password')
  await page.getByRole('button', { name: 'Sign in', exact: true }).click()
  await slow(page.getByRole('link', { name: 'Documents', exact: true })).toBeVisible()

  const ids: Record<string, string> = Object.fromEntries((await list()).items.map((d: any) => [d.filename, d.id]))
  for (const d of docs) {
    await page.goto(`/#/review/${ids[d.file]}`)
    await slow(page.getByRole('heading', { name: d.file })).toBeVisible()
    await slow(page.getByRole('img', { name: 'Page 1' })).toBeVisible()
    let changed = 0
    for (const field of HEADER) {
      const want = d.truth[field] ?? ''
      const input = page.getByLabel(title(field), { exact: true })
      const got = await input.inputValue()
      if (got.toLowerCase() !== String(want).toLowerCase()) {
        report.corrections.push({ file: d.file, field, extracted: got, corrected: want })
        await input.fill(want)
        changed++
      }
    }
    if (changed) {
      await page.getByRole('button', { name: 'Save changes' }).click()
      await slow(page.getByText('Changes saved')).toBeVisible()
    }
    const reason = page.getByLabel('Override reason')
    if (await reason.count()) { await reason.fill('Checked against the original'); report.approvedWithOverride++ }
    await page.getByRole('button', { name: 'Approve', exact: true }).click()
    await slow(page.getByRole('button', { name: 'Approved ✓' })).toBeVisible()
  }

  await page.getByRole('link', { name: 'Documents', exact: true }).click()
  await slow(page.getByText('10 documents')).toBeVisible()
  await page.getByLabel('Select all').check()
  const [download] = await Promise.all([page.waitForEvent('download'), page.getByRole('button', { name: 'Export' }).click()])
  expect(download.suggestedFilename()).toMatch(/\.xlsx$/)
  await download.saveAs(`${dir}/export.xlsx`)

  const supplier = docs[0].truth.supplier_name
  const expected = docs.filter(d => d.truth.supplier_name === supplier).length
  await page.getByLabel('Supplier', { exact: true }).fill(supplier)
  await page.getByRole('button', { name: 'Search' }).click()
  await slow(page.getByText(`${expected} documents`)).toBeVisible()
  report.search = { supplier, found: expected }

  // Isolation: a second tenant must not reach anything belonging to the first.
  const other = await playwright.request.newContext({ baseURL })
  const email = `mallory+${stamp}@example.com`
  await other.post('/api/auth/register', { data: { email, name: 'Mallory', password: 'another-long-password' } })
  const t2 = (await (await other.post('/api/auth/login', { data: { email, password: 'another-long-password' } })).json()).token
  const h2 = { Authorization: `Bearer ${t2}` }
  const org2 = (await (await other.post('/api/orgs', { headers: h2, data: { name: 'Other Ltd' } })).json()).id
  const target = ids[docs[0].file]
  const probes: Record<string, number> = {}
  for (const path of [`/api/orgs/${org}/documents`, `/api/orgs/${org}/documents/${target}`, `/api/orgs/${org}/documents/${target}/original`,
    `/api/orgs/${org2}/documents/${target}`, `/api/orgs/${org2}/documents/${target}/pages/0`, `/api/orgs/${org}/audit`]) {
    const status = (await other.get(path, { headers: h2 })).status()
    probes[path.replace(org, 'A').replace(org2, 'B').replace(target, 'docA')] = status
    expect([403, 404]).toContain(status)
  }
  const stolen = await other.post(`/api/orgs/${org2}/exports`, { headers: h2, data: { document_ids: [target], format: 'csv' } })
  expect(stolen.ok()).toBeFalsy()
  probes['export docA from org B'] = stolen.status()
  report.isolation = probes

  // Quotas on the Free plan: no bulk, 20 documents a month, one user.
  const file = (name: string, n: number) => ({ name, mimeType: 'application/pdf', buffer: Buffer.concat([readFileSync(`${dir}/invoice-00.pdf`), Buffer.from(`\n%${n}`)]) })
  const send = (multipart: any) => page.request.post(`/api/orgs/${org}/documents`, { headers: auth, multipart })
  const form = new FormData()
  form.set('workspace_id', workspace)
  for (const n of [1, 2]) form.append('files', new Blob([file('b.pdf', n).buffer], { type: 'application/pdf' }), `b${n}.pdf`)
  const bulk = await send(form)
  report.quota = { bulk: bulk.status(), uploads: {} as Record<string, number> }
  expect(bulk.status()).toBe(402)
  for (let n = 11; n <= 21; n++) {
    const r = await send({ workspace_id: workspace, files: file(`q${n}.pdf`, n) })
    report.quota.uploads[n] = r.status()
    expect(r.status()).toBe(n <= 20 ? 201 : 402)
  }
  const invite = await page.request.post(`/api/orgs/${org}/invitations`, { headers: auth, data: { email: 'x@example.com', role: 'viewer' } })
  report.quota.secondUser = invite.status()
  expect(invite.status()).toBe(402)
  await other.dispose()
  await api.dispose()
  await browser.close()
  writeFileSync(`${dir}/report.json`, JSON.stringify(report, null, 2))
})
