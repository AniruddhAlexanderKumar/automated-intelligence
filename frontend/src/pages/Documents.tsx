import { useState, type DragEvent, type FormEvent } from 'react'
import { api, ApiError, saveBlob, session } from '../api'
import { can, useApp } from '../context'
import { Alert, Badge, Button, Card, cx, Input, label, money, Select, Table, useAction, useLoad, when } from '../ui'

function uploadWithProgress(url: string, body: FormData, onProgress: (p: number) => void): Promise<any> {
  return new Promise((resolve, reject) => {
    const x = new XMLHttpRequest()
    x.open('POST', url)
    x.setRequestHeader('Authorization', `Bearer ${session.get()}`)
    x.upload.onprogress = e => e.lengthComputable && onProgress(Math.round((100 * e.loaded) / e.total))
    x.onload = () => {
      let data: any = {}
      try { data = JSON.parse(x.responseText) } catch { /* non-JSON error */ }
      if (x.status < 300) resolve(data); else reject(new ApiError(x.status, data.detail ?? 'Upload failed'))
    }
    x.onerror = () => reject(new Error('Network error'))
    x.send(body)
  })
}

export function Upload() {
  const { org, workspace, go } = useApp()
  const [over, setOver] = useState(false)
  const [progress, setProgress] = useState<number | null>(null)
  const [result, setResult] = useState<any>()
  const { busy, run, messages } = useAction()
  const send = (files: FileList | null) => {
    if (!files?.length) return
    const body = new FormData()
    body.set('workspace_id', workspace)
    for (const f of files) body.append('files', f)
    run(async () => { setResult(undefined); setProgress(0); try { setResult(await uploadWithProgress(`/api/orgs/${org.id}/documents`, body, setProgress)) } finally { setProgress(null) } })
  }
  const drop = (e: DragEvent) => { e.preventDefault(); setOver(false); send(e.dataTransfer.files) }
  return (
    <div className="mx-auto max-w-2xl space-y-4">
      <h1 className="text-xl font-bold">Upload documents</h1>
      {!can(org, 'editor') && <Alert tone="info">Your role cannot upload documents.</Alert>}
      <label onDragOver={e => { e.preventDefault(); setOver(true) }} onDragLeave={() => setOver(false)} onDrop={drop}
        className={cx('flex cursor-pointer flex-col items-center rounded-xl border-2 border-dashed p-12 text-center', over ? 'border-indigo-500 bg-indigo-50' : 'border-slate-300 bg-white')}>
        <span className="font-medium">Drag invoices, receipts or purchase orders here</span>
        <span className="text-sm text-slate-500">or click to choose — PDF, PNG, JPG, DOCX, XLSX</span>
        <input type="file" multiple className="sr-only" aria-label="Choose files" accept=".pdf,.png,.jpg,.jpeg,.docx,.xlsx" disabled={busy} onChange={e => { send(e.target.files); e.target.value = '' }} />
      </label>
      {progress !== null && <progress className="w-full" max={100} value={progress}>{progress}%</progress>}
      {messages}
      {result && (
        <Card title={`${result.documents.length} accepted, ${result.rejected.length} rejected`} actions={<Button onClick={() => go('queue')}>Track processing</Button>}>
          <Table head={['File', 'Result']} rows={[
            ...result.documents.map((d: any) => [d.filename, d.duplicate_of ? 'Queued — identical file uploaded before' : 'Queued']),
            ...result.rejected.map((d: any) => [d.filename, <span className="text-red-700">{d.error}</span>])]} />
        </Card>
      )}
    </div>
  )
}

export function Queue() {
  const { org, go } = useApp()
  const { data, error, reload } = useLoad<any[]>(() => api(`/orgs/${org.id}/batches`), [org.id], d => d.some(b => b.counts.queued || b.counts.processing))
  const action = useAction()
  const post = (url: string) => action.run(async () => { await api(url, 'POST'); await reload() })
  return (
    <div className="space-y-4">
      <h1 className="text-xl font-bold">Processing queue</h1>
      <Alert>{error}</Alert>{action.messages}
      {data?.length === 0 && <p className="text-slate-500">No batches yet.</p>}
      {data?.map(b => {
        const done = b.documents.filter((d: any) => !['queued', 'processing'].includes(d.status)).length
        const running = done < b.documents.length
        return (
          <Card key={b.id} title={`Batch · ${when(b.created_at)}`} actions={running && can(org, 'editor') && <Button variant="danger" onClick={() => post(`/orgs/${org.id}/batches/${b.id}/cancel`)}>Cancel batch</Button>}>
            <div className="mb-2 flex items-center gap-3 text-sm"><progress className="flex-1" max={b.documents.length || 1} value={done} />{done} of {b.documents.length} finished</div>
            <Table head={['File', 'Status', 'Latest log', '']} rows={b.documents.map((d: any) => [d.filename, <Badge value={d.status} />, <span className="text-slate-500">{d.log.at(-1)?.message}</span>,
              ['failed', 'cancelled'].includes(d.status) ? <Button variant="outline" onClick={() => post(`/orgs/${org.id}/documents/${d.id}/retry`)}>Retry</Button>
                : <Button variant="ghost" onClick={() => go(`review/${d.id}`)}>Open</Button>])} />
          </Card>
        )
      })}
    </div>
  )
}

const FILTERS = ['q', 'supplier', 'doc_type', 'status', 'tag', 'date_from', 'date_to', 'min_total', 'max_total']
const COLUMNS = ['filename', 'doc_type', 'supplier_name', 'merchant', 'customer_name', 'invoice_number', 'po_number', 'invoice_date', 'date', 'due_date', 'currency', 'subtotal', 'tax', 'total', 'payment_terms', 'approved_at']

export default function Documents() {
  const { org, workspace, go } = useApp()
  const [filters, setFilters] = useState<Record<string, string>>({})
  const [selected, setSelected] = useState<string[]>([])
  const [format, setFormat] = useState('xlsx')
  const [columns, setColumns] = useState<string[]>([])
  const [draft, setDraft] = useState(false)
  const query = new URLSearchParams({ ...filters, workspace_id: workspace, limit: '500' }).toString()
  const { data, error, reload } = useLoad<any>(() => api(`/orgs/${org.id}/documents?${query}`), [org.id, query])
  const saved = useLoad<any[]>(() => api(`/orgs/${org.id}/saved?kind=filter`), [org.id])
  const templates = useLoad<any[]>(() => api(`/orgs/${org.id}/saved?kind=template`), [org.id])
  const { busy, run, messages } = useAction()
  const items: any[] = data?.items ?? []

  const search = (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault()
    setSelected([])
    setFilters(Object.fromEntries([...new FormData(e.currentTarget)].filter(([, v]) => v).map(([k, v]) => [k, String(v)])))
  }
  const save = (kind: string, value: unknown, after: () => void) => {
    const name = window.prompt(`Name this ${kind}`)
    if (name) run(async () => { await api(`/orgs/${org.id}/saved`, 'POST', { kind, name, data: value }); after(); return 'Saved.' })
  }
  const exportSelected = () => run(async () => {
    const r = await api(`/orgs/${org.id}/exports`, 'POST', { document_ids: selected, format, columns, include_unapproved: draft })
    await saveBlob(r.url, r.filename)
    return `Exported ${r.document_count} document(s).${r.skipped ? ` ${r.skipped} skipped because not approved.` : ''}`
  })
  const remove = () => window.confirm(`Permanently delete ${selected.length} document(s)?`) && run(async () => { await api(`/orgs/${org.id}/documents/delete`, 'POST', { document_ids: selected }); setSelected([]); await reload() })

  return (
    <div className="space-y-4">
      <h1 className="text-xl font-bold">Documents</h1>
      <Card>
        <form key={JSON.stringify(filters)} onSubmit={search} className="flex flex-wrap gap-2">
          <Input name="q" placeholder="Search text" aria-label="Search text" defaultValue={filters.q} />
          <Input name="supplier" placeholder="Supplier" aria-label="Supplier" defaultValue={filters.supplier} />
          <Select name="doc_type" aria-label="Type" defaultValue={filters.doc_type ?? ''}><option value="">Any type</option>{['invoice', 'receipt', 'purchase_order', 'quotation', 'delivery_note', 'unknown'].map(v => <option key={v} value={v}>{label(v)}</option>)}</Select>
          <Select name="status" aria-label="Status" defaultValue={filters.status ?? ''}><option value="">Any status</option>{['queued', 'processing', 'needs_review', 'approved', 'failed', 'cancelled'].map(v => <option key={v} value={v}>{label(v)}</option>)}</Select>
          <Input name="tag" placeholder="Tag" aria-label="Tag" className="w-28" defaultValue={filters.tag} />
          <Input name="date_from" type="date" aria-label="From date" defaultValue={filters.date_from} />
          <Input name="date_to" type="date" aria-label="To date" defaultValue={filters.date_to} />
          <Input name="min_total" type="number" step="0.01" placeholder="Min ₹" aria-label="Minimum amount" className="w-28" defaultValue={filters.min_total} />
          <Input name="max_total" type="number" step="0.01" placeholder="Max ₹" aria-label="Maximum amount" className="w-28" defaultValue={filters.max_total} />
          <Button type="submit">Search</Button>
          <Button variant="ghost" onClick={() => setFilters({})}>Clear</Button>
          <Button variant="ghost" onClick={() => save('filter', Object.fromEntries(FILTERS.filter(k => filters[k]).map(k => [k, filters[k]])), saved.reload)}>Save filter</Button>
          {!!saved.data?.length && <Select aria-label="Saved filters" value="" onChange={e => setFilters(saved.data!.find(s => s.id === e.target.value)?.data ?? {})}><option value="">Saved filters…</option>{saved.data.map(s => <option key={s.id} value={s.id}>{s.name}</option>)}</Select>}
        </form>
      </Card>
      <Alert>{error}</Alert>{messages}
      <Card title={`${data?.total ?? 0} documents`} actions={
        <div className="flex flex-wrap items-center gap-2 text-sm">
          <span>{selected.length} selected</span>
          <Select aria-label="Export format" value={format} onChange={e => setFormat(e.target.value)}>
            <option value="xlsx">Excel (.xlsx)</option><option value="csv">CSV</option><option value="line_items_csv">Line items CSV</option><option value="json">JSON</option><option value="zip">ZIP bundle</option>
          </Select>
          <label className="flex items-center gap-1"><input type="checkbox" checked={draft} onChange={e => setDraft(e.target.checked)} />include unapproved</label>
          <Button disabled={!selected.length || busy || !can(org, 'reviewer')} onClick={exportSelected}>Export</Button>
          {can(org, 'admin') && <Button variant="danger" disabled={!selected.length} onClick={remove}>Delete</Button>}
        </div>}>
        <details className="mb-3 text-sm">
          <summary className="cursor-pointer text-slate-500">Columns {columns.length ? `(${columns.length} chosen)` : '(automatic)'}</summary>
          <div className="mt-2 flex flex-wrap gap-3">{COLUMNS.map(c => <label key={c} className="flex items-center gap-1"><input type="checkbox" checked={columns.includes(c)} onChange={e => setColumns(e.target.checked ? [...columns, c] : columns.filter(x => x !== c))} />{label(c)}</label>)}</div>
          <div className="mt-2 flex gap-2">
            <Button variant="outline" disabled={!columns.length} onClick={() => save('template', { columns }, templates.reload)}>Save template</Button>
            {!!templates.data?.length && <Select aria-label="Templates" value="" onChange={e => setColumns(templates.data!.find(t => t.id === e.target.value)?.data.columns ?? [])}><option value="">Use template…</option>{templates.data.map(t => <option key={t.id} value={t.id}>{t.name}</option>)}</Select>}
          </div>
        </details>
        <Table head={[<input type="checkbox" aria-label="Select all" checked={!!items.length && selected.length === items.length} onChange={e => setSelected(e.target.checked ? items.map(d => d.id) : [])} />, 'File', 'Type', 'Supplier', 'Number', 'Date', 'Total', 'Status', 'Issues']}
          rows={items.map(d => [
            <input type="checkbox" aria-label={`Select ${d.filename}`} checked={selected.includes(d.id)} onChange={e => setSelected(e.target.checked ? [...selected, d.id] : selected.filter(x => x !== d.id))} />,
            <button className="text-left text-indigo-700 underline" onClick={() => go(`review/${d.id}`)}>{d.filename}</button>,
            label(d.doc_type), d.supplier ?? '—', d.number ?? '—', d.date ?? '—', money(d.total, d.currency), <Badge value={d.status} />, d.issues || ''])} />
      </Card>
    </div>
  )
}
