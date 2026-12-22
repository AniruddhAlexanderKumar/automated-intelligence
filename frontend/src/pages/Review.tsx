import { useEffect, useState } from 'react'
import { api, raw, saveBlob } from '../api'
import { can, useApp } from '../context'
import { Alert, Badge, Button, Card, cx, Input, label, Select, Table, useAction, useLoad, when } from '../ui'

const ITEM_KEYS = ['description', 'quantity', 'unit_price', 'line_total'] as const

export default function Review({ id }: { id?: string }) {
  return id ? <Detail id={id} /> : <ReviewList />
}

function ReviewList() {
  const { org, go } = useApp()
  const { data, error } = useLoad<any>(() => api(`/orgs/${org.id}/documents?status=needs_review&limit=500`), [org.id])
  return (
    <div className="space-y-4">
      <h1 className="text-xl font-bold">Review centre</h1>
      <Alert>{error}</Alert>
      <Card title={`${data?.total ?? 0} awaiting review`} actions={data?.items.length ? <Button onClick={() => go(`review/${data.items[0].id}`)}>Start reviewing</Button> : null}>
        <Table empty="Nothing to review." head={['File', 'Supplier', 'Total', 'Errors', 'Warnings', '']} rows={(data?.items ?? []).map((d: any) => [
          d.filename, d.supplier ?? '—', d.total ?? '—', d.errors || '', d.issues - d.errors || '', <Button variant="outline" onClick={() => go(`review/${d.id}`)}>Review</Button>])} />
      </Card>
    </div>
  )
}

function Preview({ url, pages, text }: { url: string; pages: number; text: string }) {
  const [images, setImages] = useState<string[]>([])
  useEffect(() => {
    let live = true
    const made: string[] = []
    Promise.all(Array.from({ length: pages }, async (_, n) => URL.createObjectURL(await (await raw(`${url}/pages/${n}`)).blob())))
      .then(list => { made.push(...list); if (live) setImages(list); else list.forEach(URL.revokeObjectURL) }, () => {})
    return () => { live = false; made.forEach(URL.revokeObjectURL) }
  }, [url, pages])
  if (!pages) return <pre className="whitespace-pre-wrap text-xs">{text || 'No preview available yet.'}</pre>
  return <div className="space-y-2">{images.map((src, i) => <img key={src} src={src} alt={`Page ${i + 1}`} className="w-full border border-slate-200" />)}</div>
}

function Detail({ id }: { id: string }) {
  const { org, go } = useApp()
  const url = `/orgs/${org.id}/documents/${id}`
  const { data: doc, error, reload } = useLoad<any>(() => api(url), [url], d => ['queued', 'processing'].includes(d.status))
  const [fields, setFields] = useState<Record<string, string>>({})
  const [items, setItems] = useState<any[]>([])
  const [tags, setTags] = useState('')
  const [reason, setReason] = useState('')
  const [dirty, setDirty] = useState(false)
  const { busy, run, messages } = useAction()

  useEffect(() => {
    if (!doc) return
    setFields(Object.fromEntries(Object.entries(doc.fields).map(([k, v]) => [k, (v as string) ?? ''])))
    setItems(doc.line_items); setTags(doc.tags.join(', ')); setDirty(false)
  }, [doc])

  if (error) return <Alert>{error}</Alert>
  if (!doc) return <p className="text-slate-500">Loading…</p>
  const editable = can(org, 'reviewer') && ['needs_review', 'approved'].includes(doc.status)
  const names: string[] = [...new Set<string>([...doc.field_order, ...Object.keys(doc.fields)])]
  const errors = doc.issues.filter((i: any) => i.severity === 'error')
  const edit = (change: () => void) => { change(); setDirty(true) }

  const save = () => run(async () => {
    const changed = Object.fromEntries(Object.entries(fields).filter(([k, v]) => v !== (doc.fields[k] ?? '')))
    await api(url, 'PATCH', { version: doc.version, fields: changed, line_items: items.map(i => Object.fromEntries(ITEM_KEYS.map(k => [k, i[k] || null]))), tags: tags.split(',') })
    await reload(); return 'Changes saved and re-checked.'
  })
  const approve = () => run(async () => {
    await api(`${url}/approve`, 'POST', { version: doc.version, override_reason: reason || null })
    await reload(); return 'Approved.'
  })
  const next = () => run(async () => {
    const list = await api(`/orgs/${org.id}/documents?status=needs_review&limit=500`)
    const other = list.items.find((d: any) => d.id !== id)
    if (!other) return 'No more documents waiting.'
    go(`review/${other.id}`)
  })
  const setType = (t: string) => run(async () => { await api(url, 'PATCH', { version: doc.version, doc_type: t }); await reload() })

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center gap-2">
        <Button variant="ghost" onClick={() => go('review')}>← Review centre</Button>
        <h1 className="min-w-0 truncate text-lg font-bold">{doc.filename}</h1>
        <Badge value={doc.status} />
        <span className="flex-1" />
        <Button variant="outline" onClick={() => saveBlob(`${url}/original`, doc.filename)}>Original</Button>
        <Button variant="outline" onClick={next}>Next document</Button>
      </div>
      {messages}
      <div className="grid gap-4 lg:grid-cols-2">
        <Card title="Original document" className="lg:max-h-[80vh] lg:overflow-auto"><Preview url={url} pages={doc.previews} text={doc.text} /></Card>
        <div className="space-y-4 lg:max-h-[80vh] lg:overflow-auto">
          {doc.issues.length > 0 && (
            <Card title={`Checks to review (${doc.issues.length})`}>
              <ul className="space-y-1 text-sm">{doc.issues.map((i: any, n: number) => <li key={n} className={i.severity === 'error' ? 'text-red-700' : 'text-amber-700'}>{i.severity === 'error' ? '✖' : '⚠'} {i.message}</li>)}</ul>
            </Card>
          )}
          <Card title="Extracted fields" actions={<Select aria-label="Document type" value={doc.doc_type} disabled={!editable} onChange={e => setType(e.target.value)}>{['invoice', 'receipt', 'purchase_order', 'quotation', 'delivery_note', 'unknown'].map(t => <option key={t} value={t}>{label(t)}</option>)}</Select>}>
            <div className="grid gap-2 sm:grid-cols-2">
              {names.map(name => {
                const flagged = doc.issues.filter((i: any) => i.field === name)
                const source = doc.meta[name]?.source
                return (
                  <label key={name} className="text-sm">
                    <span className="flex justify-between text-slate-500"><span>{label(name)}</span>
                      <span className={cx('text-xs', flagged.length || !doc.fields[name] ? 'text-amber-700' : 'text-slate-400')}>
                        {source === 'human' ? 'edited' : !doc.fields[name] ? 'not found' : flagged.length || source === 'heuristic' ? 'needs review' : doc.meta[name]?.ocr_confidence ? 'read from scan' : ''}</span></span>
                    <Input aria-label={label(name)} className={cx('w-full', flagged.some((i: any) => i.severity === 'error') ? 'border-red-400' : flagged.length > 0 && 'border-amber-400')}
                      value={fields[name] ?? ''} disabled={!editable} onChange={e => edit(() => setFields({ ...fields, [name]: e.target.value }))} />
                  </label>
                )
              })}
            </div>
            <label className="mt-2 block text-sm text-slate-500">Tags (comma separated)<Input className="w-full" aria-label="Tags" value={tags} disabled={!editable} onChange={e => edit(() => setTags(e.target.value))} /></label>
          </Card>
          <Card title="Line items" actions={editable && <Button variant="outline" onClick={() => edit(() => setItems([...items, {}]))}>Add line</Button>}>
            <Table empty="No line items found." head={['Description', 'Qty', 'Unit price', 'Total', '']} rows={items.map((item, n) => [
              ...ITEM_KEYS.map(k => <Input key={k} aria-label={`Line ${n + 1} ${label(k)}`} className={k === 'description' ? 'w-full min-w-40' : 'w-24'} value={item[k] ?? ''} disabled={!editable}
                onChange={e => edit(() => setItems(items.map((x, i) => (i === n ? { ...x, [k]: e.target.value } : x))))} />),
              editable && <Button variant="ghost" aria-label={`Remove line ${n + 1}`} onClick={() => edit(() => setItems(items.filter((_, i) => i !== n)))}>✕</Button>])} />
          </Card>
          {editable && (
            <div className="sticky bottom-0 flex flex-wrap gap-2 rounded-xl border border-slate-200 bg-white p-3">
              <Button variant="outline" disabled={!dirty || busy} onClick={save}>Save changes</Button>
              {errors.length > 0 && <Input className="flex-1" aria-label="Override reason" placeholder="Reason to approve despite errors" value={reason} onChange={e => setReason(e.target.value)} />}
              <Button disabled={busy || dirty || doc.status === 'approved' || (errors.length > 0 && !reason.trim())} onClick={approve}>{doc.status === 'approved' ? 'Approved ✓' : 'Approve'}</Button>
            </div>
          )}
          {doc.changes.length > 0 && <Card title="Change history"><Table head={['When', 'Who', 'Field', 'From', 'To']} rows={doc.changes.map((c: any) => [when(c.at), c.by, label(c.field), c.field === 'line_items' ? '(previous lines)' : c.old ?? '—', c.field === 'line_items' ? '(updated lines)' : c.new ?? '—'])} /></Card>}
        </div>
      </div>
    </div>
  )
}
