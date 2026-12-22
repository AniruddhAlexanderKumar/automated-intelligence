import { useState, type FormEvent } from 'react'
import { api, saveBlob } from '../api'
import { can, useApp } from '../context'
import { Alert, Badge, Button, Card, Input, label, money, Select, Table, useAction, useLoad, when } from '../ui'

const Stat = ({ name, value }: { name: string; value: any }) => <Card><div className="text-sm text-slate-500">{name}</div><div className="text-2xl font-bold">{value}</div></Card>
const useStats = () => { const { org } = useApp(); return useLoad<any>(() => api(`/orgs/${org.id}/analytics`), [org.id]) }

export function Overview() {
  const { go } = useApp()
  const { data: d, error } = useStats()
  if (!d) return error ? <Alert>{error}</Alert> : <p>Loading…</p>
  const s = d.statuses
  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between"><h1 className="text-xl font-bold">Overview</h1><Button onClick={() => go('upload')}>Upload documents</Button></div>
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-5">
        <Stat name="Documents processed" value={(s.needs_review ?? 0) + (s.approved ?? 0)} />
        <Stat name="Awaiting review" value={s.needs_review ?? 0} />
        <Stat name="Successful jobs" value={d.jobs.done ?? 0} />
        <Stat name="Failed jobs" value={d.jobs.failed ?? 0} />
        <Stat name="Monthly usage" value={`${d.usage.used} / ${d.usage.limit}`} />
      </div>
      <Card title="Recent uploads"><Table empty="No uploads yet." head={['File', 'Status', 'Uploaded']} rows={d.recent_uploads.map((u: any) => [<button className="text-indigo-700 underline" onClick={() => go(`review/${u.id}`)}>{u.filename}</button>, <Badge value={u.status} />, when(u.created_at)])} /></Card>
      <Card title="Recent exports"><Table empty="No exports yet." head={['File', 'Created']} rows={d.recent_exports.map((e: any) => [e.filename, when(e.created_at)])} /></Card>
    </div>
  )
}

export function Analytics() {
  const { data: d, error } = useStats()
  if (!d) return error ? <Alert>{error}</Alert> : <p>Loading…</p>
  const review = d.average_review_seconds
  return (
    <div className="space-y-4">
      <h1 className="text-xl font-bold">Analytics</h1>
      <p className="text-sm text-slate-500">Money figures include approved invoices only. Currencies are never added together.</p>
      <div className="grid gap-3 sm:grid-cols-3">
        {Object.entries(d.invoice_value).map(([c, v]) => <Stat key={c} name={`Total invoice value (${c})`} value={money(v as string, c)} />)}
        <Stat name="Processing failure rate" value={d.failure_rate === null ? '—' : `${(d.failure_rate * 100).toFixed(1)}%`} />
        <Stat name="Documents you corrected" value={d.corrected_documents} />
        <Stat name="Average time to approval" value={review === null ? '—' : review < 3600 ? `${Math.round(review / 60)} min` : `${(review / 3600).toFixed(1)} h`} />
      </div>
      <Card title="Due in the next 14 days"><Table head={['Supplier', 'Due', 'Total']} rows={d.due_soon.map((x: any) => [x.supplier, x.due_date, money(x.total, x.currency)])} /></Card>
      <Card title="Spend by supplier"><Table head={['Supplier', 'Total']} rows={d.spend_by_supplier.map((x: any) => [x.supplier, money(x.total, x.currency)])} /></Card>
      <Card title="Documents per month"><Table head={['Month', 'Documents']} rows={Object.entries(d.monthly_volume).map(([k, v]) => [k, v as number])} /></Card>
      <Card title="Most corrected fields"><Table head={['Field', 'Corrections']} rows={d.common_corrections.map((x: any) => [label(x.field), x.count])} /></Card>
    </div>
  )
}

export function Exports() {
  const { org } = useApp()
  const { data, error, reload } = useLoad<any[]>(() => api(`/orgs/${org.id}/exports`), [org.id])
  return (
    <div className="space-y-4">
      <h1 className="text-xl font-bold">Exports</h1>
      <p className="text-sm text-slate-500">Create exports from the Documents page. Download links expire after a few minutes.</p>
      <Alert>{error}</Alert>
      <Card><Table empty="No exports yet." head={['File', 'Documents', 'Created', '']} rows={(data ?? []).map(e => [e.filename, e.document_count, when(e.created_at), <Button variant="outline" onClick={async () => { await reload(); const fresh = await api(`/orgs/${org.id}/exports`); const r = fresh.find((x: any) => x.id === e.id); await saveBlob(r.url, r.filename) }}>Download</Button>])} /></Card>
    </div>
  )
}

export function Integrations() {
  const { org } = useApp()
  const keys = useLoad<any[]>(() => (can(org, 'admin') ? api(`/orgs/${org.id}/api-keys`) : Promise.resolve([])), [org.id])
  const [secret, setSecret] = useState('')
  const { run, messages } = useAction()
  return (
    <div className="space-y-4">
      <h1 className="text-xl font-bold">Integrations</h1>
      <Card title="Available now"><p className="text-sm">Excel (.xlsx), CSV, JSON and ZIP exports, plus a REST API (Professional: limited rate; Business: full). API reference: <a className="text-indigo-700 underline" href="/api/docs" target="_blank" rel="noreferrer">/api/docs</a></p></Card>
      <Card title="Not yet available"><p className="text-sm text-slate-500">Google Sheets, accounting software, ERP connectors and webhooks are planned but not built.</p></Card>
      {can(org, 'admin') && (
        <Card title="API keys" actions={<Button onClick={() => { const name = window.prompt('Key name'); if (name) run(async () => { setSecret((await api(`/orgs/${org.id}/api-keys`, 'POST', { name })).key); await keys.reload() }) }}>Create key</Button>}>
          {messages}
          {secret && <Alert tone="info">Copy this now, it is shown once: <code className="break-all">{secret}</code></Alert>}
          <Table empty="No keys." head={['Name', 'Created', '']} rows={(keys.data ?? []).map(k => [k.name, when(k.created_at), <Button variant="danger" onClick={() => run(async () => { await api(`/orgs/${org.id}/api-keys/${k.id}`, 'DELETE'); await keys.reload() })}>Revoke</Button>])} />
        </Card>
      )}
    </div>
  )
}

export function Team() {
  const { org, user } = useApp()
  const { data, error, reload } = useLoad<any>(() => api(`/orgs/${org.id}/team`), [org.id])
  const [link, setLink] = useState('')
  const { run, messages } = useAction()
  const invite = (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault()
    const body = Object.fromEntries(new FormData(e.currentTarget))
    run(async () => { setLink((await api(`/orgs/${org.id}/invitations`, 'POST', body)).link); await reload(); return 'Invitation created.' })
  }
  return (
    <div className="space-y-4">
      <h1 className="text-xl font-bold">Team</h1>
      <Alert>{error}</Alert>{messages}
      {link && <Alert tone="info">Invitation link (valid 7 days): <code className="break-all">{link}</code></Alert>}
      <Card title={`Members (${data?.members.length ?? 0} of ${data?.seats ?? '…'} seats)`}>
        <Table head={['Name', 'Email', 'Role', '']} rows={(data?.members ?? []).map((m: any) => [m.name, m.email,
          can(org, 'owner') && m.email !== user.email ? <Select aria-label={`Role of ${m.email}`} value={m.role} onChange={e => run(async () => { await api(`/orgs/${org.id}/members/${m.id}`, 'PATCH', { role: e.target.value }); await reload() })}>{['owner', 'admin', 'editor', 'reviewer', 'viewer'].map(r => <option key={r}>{r}</option>)}</Select> : m.role,
          can(org, 'admin') && m.role !== 'owner' && <Button variant="danger" onClick={() => run(async () => { await api(`/orgs/${org.id}/members/${m.id}`, 'DELETE'); await reload() })}>Remove</Button>])} />
      </Card>
      {can(org, 'admin') && (
        <Card title="Invite a colleague">
          <form onSubmit={invite} className="flex flex-wrap gap-2">
            <Input name="email" type="email" placeholder="Email" aria-label="Invite email" required />
            <Select name="role" aria-label="Invite role" defaultValue="reviewer">{['admin', 'editor', 'reviewer', 'viewer'].map(r => <option key={r}>{r}</option>)}</Select>
            <Button type="submit">Invite</Button>
          </form>
        </Card>
      )}
    </div>
  )
}

function loadCheckout() {
  return new Promise<void>((resolve, reject) => {
    if ((window as any).Razorpay) return resolve()
    const s = document.createElement('script')
    s.src = 'https://checkout.razorpay.com/v1/checkout.js'
    s.onload = () => resolve()
    s.onerror = () => reject(new Error('Could not load Razorpay checkout'))
    document.body.appendChild(s)
  })
}

export function Billing() {
  const { org, reloadMe } = useApp()
  const plans = useLoad<any>(() => api('/plans'), [])
  const billing = useLoad<any>(() => (can(org, 'admin') ? api(`/orgs/${org.id}/billing`) : Promise.resolve(null)), [org.id])
  const { busy, run, messages } = useAction()
  const subscribe = (plan: string) => run(async () => {
    const r = await api(`/orgs/${org.id}/billing/checkout`, 'POST', { plan })
    await loadCheckout()
    new (window as any).Razorpay({
      key: r.key_id, subscription_id: r.subscription_id, name: 'Automated (TEST MODE)',
      handler: (response: any) => run(async () => { await api(`/orgs/${org.id}/billing/verify`, 'POST', response); await reloadMe(); await billing.reload(); return 'Subscription active.' }),
    }).open()
  })
  return (
    <div className="space-y-4">
      <h1 className="text-xl font-bold">Billing</h1>
      <Alert tone="info">Test mode: no real money is charged. Prices are provisional.</Alert>
      {messages}<Alert>{plans.error || billing.error}</Alert>
      <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
        {Object.entries<any>(plans.data ?? {}).map(([key, p]) => (
          <Card key={key} title={p.name}>
            <div className="text-2xl font-bold">₹{(p.price_paise / 100).toLocaleString('en-IN')}<span className="text-sm font-normal text-slate-500">/month</span></div>
            <ul className="my-3 space-y-1 text-sm">
              <li>{p.documents_per_month.toLocaleString('en-IN')} documents / month</li><li>{p.users} user{p.users > 1 && 's'}</li>
              <li>{p.bulk_upload ? `Bulk upload (up to ${p.max_batch})` : 'Single uploads'}</li>
              <li>{p.xlsx_max_documents ? `Excel export up to ${p.xlsx_max_documents} docs` : 'Excel export'}</li><li>API: {p.api_access}</li>
            </ul>
            {org.plan === key ? <Badge value="approved" /> : p.price_paise > 0 && <Button disabled={busy || !p.purchasable || !can(org, 'owner')} onClick={() => subscribe(key)}>{p.purchasable ? 'Subscribe' : 'Payments not configured'}</Button>}
            {org.plan === key && <span className="ml-2 text-sm">Current plan</span>}
          </Card>
        ))}
      </div>
      {billing.data && (
        <Card title="Subscription and history" actions={billing.data.subscriptions.some((s: any) => ['created', 'active', 'pending', 'authenticated'].includes(s.status)) && can(org, 'owner') &&
          <Button variant="danger" onClick={() => window.confirm('Cancel subscription?') && run(async () => { await api(`/orgs/${org.id}/billing/cancel`, 'POST'); await billing.reload(); await reloadMe(); return 'Cancellation requested.' })}>Cancel subscription</Button>}>
          <Table empty="No subscriptions." head={['Plan', 'Status', 'Renews / ends']} rows={billing.data.subscriptions.map((s: any) => [label(s.plan), s.status + (s.cancel_at_period_end ? ' (ends at period end)' : ''), when(s.current_end)])} />
          <Table empty="No billing events." head={['When', 'Event', 'Status', 'Amount']} rows={billing.data.history.map((h: any) => [when(h.at), h.event, h.status ?? '', h.amount_paise ? money(String(h.amount_paise / 100), 'INR') : ''])} />
        </Card>
      )}
    </div>
  )
}

function AccountCard() {
  const { user, reloadMe } = useApp()
  const { busy, run, messages } = useAction()
  const save = (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault()
    const form = e.currentTarget
    const body = Object.fromEntries([...new FormData(form)].filter(([, v]) => v))
    run(async () => { await api('/auth/account', 'PATCH', body); await reloadMe(); form.reset(); return body.new_password ? 'Saved. Other sessions were signed out.' : 'Saved.' })
  }
  return (
    <Card title="Your account">
      <form onSubmit={save} className="flex flex-wrap items-end gap-2 text-sm">
        <label>Name<br /><Input name="name" defaultValue={user.name} /></label>
        <label>Current password<br /><Input name="current_password" type="password" autoComplete="current-password" /></label>
        <label>New password<br /><Input name="new_password" type="password" minLength={10} autoComplete="new-password" /></label>
        <Button type="submit" disabled={busy}>Update account</Button>
      </form>
      <div className="mt-2">{messages}</div>
    </Card>
  )
}

export function Settings() {
  const { org, reloadMe, go } = useApp()
  const validation = org.settings.validation ?? {}
  const audit = useLoad<any[]>(() => (can(org, 'admin') ? api(`/orgs/${org.id}/audit`) : Promise.resolve([])), [org.id])
  const { run, messages } = useAction()
  const save = (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault()
    const f = new FormData(e.currentTarget)
    run(async () => {
      await api(`/orgs/${org.id}/settings`, 'PUT', { retention_days: f.get('retention') ? Number(f.get('retention')) : null, amount_tolerance: f.get('tolerance'), disabled_checks: f.getAll('disabled') })
      await reloadMe(); return 'Settings saved.'
    })
  }
  if (!can(org, 'admin')) return <div className="space-y-4"><h1 className="text-xl font-bold">Settings</h1><AccountCard /></div>
  return (
    <div className="space-y-4">
      <h1 className="text-xl font-bold">Settings</h1>
      {messages}
      <AccountCard />
      <Card title="Validation and retention">
        <form onSubmit={save} className="space-y-3 text-sm">
          <label className="block">Rounding tolerance for amount checks<br /><Input name="tolerance" defaultValue={validation.amount_tolerance ?? '1.00'} /></label>
          <label className="block">Delete documents after (days, blank = keep)<br /><Input name="retention" type="number" min={1} defaultValue={org.settings.retention_days ?? ''} /></label>
          <fieldset><legend>Turn off checks</legend>{['ambiguous_date', 'guessed_value', 'possible_duplicate', 'po_mismatch', 'tax_rate', 'no_line_items'].map(c => <label key={c} className="mr-3 inline-flex items-center gap-1"><input type="checkbox" name="disabled" value={c} defaultChecked={validation.disabled_checks?.includes(c)} />{label(c)}</label>)}</fieldset>
          <Button type="submit">Save</Button>
        </form>
      </Card>
      <Card title="Workspaces" actions={<Button variant="outline" onClick={() => { const name = window.prompt('Workspace name'); if (name) run(async () => { await api(`/orgs/${org.id}/workspaces`, 'POST', { name }); await reloadMe() }) }}>Add workspace</Button>}>
        <ul className="text-sm">{org.workspaces.map(w => <li key={w.id}>{w.name}</li>)}</ul>
      </Card>
      <Card title="Audit log"><Table head={['When', 'Action', 'Target']} rows={(audit.data ?? []).map(a => [when(a.at), a.action, a.target ?? ''])} /></Card>
      {can(org, 'owner') && <Card title="Danger zone"><Button variant="danger" onClick={() => window.prompt(`Type "${org.name}" to permanently delete the organisation and all its documents`) === org.name && run(async () => { await api(`/orgs/${org.id}`, 'DELETE'); await reloadMe(); go('overview') })}>Delete organisation</Button></Card>}
    </div>
  )
}
