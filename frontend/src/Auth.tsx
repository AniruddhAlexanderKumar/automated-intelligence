import { useEffect, useState, type FormEvent } from 'react'
import { api, session } from './api'
import { Button, Input, useAction } from './ui'

export default function Auth({ onSignedIn }: { onSignedIn: () => void }) {
  const params = new URLSearchParams(window.location.search)
  const [mode, setMode] = useState<'login' | 'register' | 'forgot' | 'reset'>(params.has('reset') ? 'reset' : params.has('invite') ? 'register' : 'login')
  const { busy, run, messages } = useAction()
  const [backend, setBackend] = useState<'checking' | 'ok' | 'missing'>('checking')
  useEffect(() => {
    fetch('/api/health').then(r => r.json()).then(j => setBackend(j.status === 'ok' ? 'ok' : 'missing'), () => setBackend('missing'))
  }, [])

  useEffect(() => {
    const token = params.get('verify')
    if (token) run(async () => { await api('/auth/verify', 'POST', { token }); window.history.replaceState(null, '', '/'); return 'Email verified. You can sign in.' })
  }, []) // eslint-disable-line

  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault()
    const body = Object.fromEntries(new FormData(e.currentTarget)) as Record<string, string>
    run(async () => {
      if (mode === 'forgot') { await api('/auth/forgot', 'POST', body); return 'If that account exists, a reset link has been sent.' }
      if (mode === 'reset') { await api('/auth/reset', 'POST', { ...body, token: params.get('reset') }); setMode('login'); return 'Password changed. Sign in.' }
      if (mode === 'register') {
        const r = await api('/auth/register', 'POST', body)
        if (r.verification_required) { setMode('login'); return 'Check your email to verify your account.' }
      }
      session.set((await api('/auth/login', 'POST', body)).token)
      onSignedIn()
    })
  }
  return (
    <main className="mx-auto flex min-h-screen max-w-sm flex-col justify-center gap-4 px-4">
      <div className="text-center">
        <h1 className="text-2xl font-bold">Automated <span className="text-indigo-600">by Aᴷ</span></h1>
        <p className="text-sm font-medium">Automated Intelligence</p>
        <p className="text-slate-500">From documents to decisions.</p>
      </div>
      {backend === 'missing' && (
        <div role="alert" className="rounded-lg border border-amber-300 bg-amber-50 p-3 text-sm text-amber-900">
          <strong>Preview only: the processing server is not connected.</strong> You cannot create an account or upload documents on this site yet.
        </div>
      )}
      <form onSubmit={submit} className="flex flex-col gap-3 rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
        {mode === 'register' && <Input name="name" placeholder="Your name" aria-label="Your name" required />}
        {mode !== 'reset' && <Input name="email" type="email" placeholder="Work email" aria-label="Work email" required />}
        {mode !== 'forgot' && <Input name="password" type="password" placeholder="Password (10+ characters)" aria-label="Password" minLength={10} required />}
        {messages}
        <Button type="submit" disabled={busy || backend === 'missing'}>{{ login: 'Sign in', register: 'Create account', forgot: 'Send reset link', reset: 'Set new password' }[mode]}</Button>
        <div className="flex justify-between text-sm text-indigo-700">
          <button type="button" onClick={() => setMode(mode === 'login' ? 'register' : 'login')}>{mode === 'login' ? 'Create an account' : 'Back to sign in'}</button>
          {mode === 'login' && <button type="button" onClick={() => setMode('forgot')}>Forgot password?</button>}
        </div>
      </form>
    </main>
  )
}
