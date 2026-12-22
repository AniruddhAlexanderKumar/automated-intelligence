/* Small shadcn-style primitives (hand-written, no runtime dependency). */
import { useCallback, useEffect, useState, type ButtonHTMLAttributes, type InputHTMLAttributes, type ReactNode, type SelectHTMLAttributes } from 'react'

export const cx = (...c: (string | false | null | undefined)[]) => c.filter(Boolean).join(' ')

export function Button({ variant = 'primary', className, ...p }: ButtonHTMLAttributes<HTMLButtonElement> & { variant?: 'primary' | 'outline' | 'danger' | 'ghost' }) {
  const styles = {
    primary: 'bg-indigo-600 text-white hover:bg-indigo-700',
    outline: 'border border-slate-300 bg-white hover:bg-slate-100',
    danger: 'border border-red-300 bg-white text-red-700 hover:bg-red-50',
    ghost: 'text-slate-600 hover:bg-slate-200',
  }[variant]
  return <button type="button" {...p} className={cx('rounded-lg px-3.5 py-2 text-sm font-medium transition disabled:cursor-not-allowed disabled:opacity-50', styles, className)} />
}
const field = 'rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm outline-none focus:border-indigo-500 focus:ring-2 focus:ring-indigo-100'
export const Input = ({ className, ...p }: InputHTMLAttributes<HTMLInputElement>) => <input {...p} className={cx(field, className)} />
export const Select = ({ className, ...p }: SelectHTMLAttributes<HTMLSelectElement>) => <select {...p} className={cx(field, className)} />

export function Card({ title, children, actions, className }: { title?: string; children: ReactNode; actions?: ReactNode; className?: string }) {
  return (
    <section className={cx('rounded-xl border border-slate-200 bg-white p-4 shadow-sm', className)}>
      {(title || actions) && <div className="mb-3 flex items-center justify-between gap-2"><h2 className="font-semibold">{title}</h2>{actions}</div>}
      {children}
    </section>
  )
}
const tones: Record<string, string> = {
  approved: 'bg-emerald-100 text-emerald-800', needs_review: 'bg-amber-100 text-amber-800', failed: 'bg-red-100 text-red-800',
  queued: 'bg-slate-100 text-slate-700', processing: 'bg-blue-100 text-blue-800', cancelled: 'bg-slate-200 text-slate-600',
}
export const label = (s: string) => s.replace(/_/g, ' ').replace(/^./, c => c.toUpperCase())
export const Badge = ({ value }: { value: string }) => <span className={cx('whitespace-nowrap rounded-full px-2.5 py-0.5 text-xs font-medium', tones[value] ?? 'bg-slate-100')}>{label(value)}</span>

export function Table({ head, rows, empty = 'Nothing here yet.' }: { head: ReactNode[]; rows: ReactNode[][]; empty?: string }) {
  if (!rows.length) return <p className="py-6 text-center text-sm text-slate-500">{empty}</p>
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-left text-sm">
        <thead><tr className="border-b border-slate-200 text-slate-500">{head.map((h, i) => <th key={i} className="px-2 py-2 font-medium">{h}</th>)}</tr></thead>
        <tbody>{rows.map((r, i) => <tr key={i} className="border-b border-slate-100 last:border-0">{r.map((c, j) => <td key={j} className="px-2 py-2 align-top">{c}</td>)}</tr>)}</tbody>
      </table>
    </div>
  )
}
export const Alert = ({ children, tone = 'error' }: { children: ReactNode; tone?: 'error' | 'ok' | 'info' }) =>
  children ? <div role={tone === 'error' ? 'alert' : 'status'} className={cx('rounded-lg px-3 py-2 text-sm', { error: 'bg-red-50 text-red-800', ok: 'bg-emerald-50 text-emerald-800', info: 'bg-indigo-50 text-indigo-900' }[tone])}>{children}</div> : null

/** Load data; optionally poll while `poll` returns true. */
export function useLoad<T>(fn: () => Promise<T>, deps: unknown[], poll?: (data: T) => boolean) {
  const [data, setData] = useState<T>()
  const [error, setError] = useState('')
  const reload = useCallback(() => fn().then(d => { setData(d); setError('') }, e => setError(e.message)), deps) // eslint-disable-line
  useEffect(() => { setData(undefined); reload() }, [reload])
  useEffect(() => {
    if (data === undefined || !poll?.(data)) return
    const t = setTimeout(reload, 2000)
    return () => clearTimeout(t)
  }, [data]) // eslint-disable-line
  return { data, error, reload }
}

export function useAction() {
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  async function run(fn: () => Promise<string | void>) {
    setBusy(true); setError(''); setNotice('')
    try { setNotice((await fn()) || '') } catch (e) { setError((e as Error).message) } finally { setBusy(false) }
  }
  return { busy, error, notice, run, messages: <><Alert>{error}</Alert><Alert tone="ok">{notice}</Alert></> }
}
export const money = (v?: string | null, cur?: string | null) => v ? `${cur ?? ''} ${Number(v).toLocaleString('en-IN', { minimumFractionDigits: 2 })}`.trim() : '—'
export const when = (v?: string | null) => v ? new Date(v).toLocaleString() : '—'
