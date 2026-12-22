import { StrictMode, useCallback, useEffect, useState, type FormEvent } from 'react'
import { createRoot } from 'react-dom/client'
import { api, session } from './api'
import Auth from './Auth'
import { AppContext, type Org } from './context'
import './index.css'
import Documents, { Upload, Queue } from './pages/Documents'
import Review from './pages/Review'
import { Analytics, Billing, Exports, Integrations, Overview, Settings, Team } from './pages/Other'
import { Button, cx, Input, Select, useAction } from './ui'

const NAV = [['overview', 'Overview'], ['upload', 'Upload Documents'], ['documents', 'Documents'], ['queue', 'Processing Queue'], ['review', 'Review Centre'],
  ['exports', 'Exports'], ['analytics', 'Analytics'], ['integrations', 'Integrations'], ['team', 'Team'], ['billing', 'Billing'], ['settings', 'Settings']]

function Root() {
  const [me, setMe] = useState<any>()
  const [signedIn, setSignedIn] = useState(!!session.get())
  const [route, setRoute] = useState(window.location.hash.slice(2) || 'overview')
  const [orgId, setOrgId] = useState('')
  const [workspaceId, setWorkspaceId] = useState('')
  const reloadMe = useCallback(async () => { setMe(await api('/me')) }, [])

  useEffect(() => {
    const onHash = () => setRoute(window.location.hash.slice(2) || 'overview')
    window.addEventListener('hashchange', onHash)
    return () => window.removeEventListener('hashchange', onHash)
  }, [])
  useEffect(() => {
    if (!signedIn) return
    const invite = new URLSearchParams(window.location.search).get('invite')
    const accept = invite ? api('/invitations/accept', 'POST', { token: invite }).then(() => window.history.replaceState(null, '', '/'), e => alert(e.message)) : Promise.resolve()
    accept.then(reloadMe)
  }, [signedIn, reloadMe])

  if (!signedIn) return <Auth onSignedIn={() => setSignedIn(true)} />
  if (!me) return <p className="p-8 text-slate-500">Loading…</p>
  if (!me.organisations.length) return <Onboarding done={reloadMe} />
  const org: Org = me.organisations.find((o: Org) => o.id === orgId) ?? me.organisations[0]
  const workspace = org.workspaces.find(w => w.id === workspaceId)?.id ?? org.workspaces[0].id
  const go = (path: string) => { window.location.hash = `/${path}` }
  const [page, id] = route.split('/')
  const Page = ({ overview: Overview, upload: Upload, documents: Documents, queue: Queue, review: Review, exports: Exports, analytics: Analytics,
    integrations: Integrations, team: Team, billing: Billing, settings: Settings } as Record<string, any>)[page] ?? Overview

  async function signOut() {
    await api('/auth/logout', 'POST').catch(() => {})
    session.clear(); setMe(undefined); setSignedIn(false); window.location.hash = ''
  }
  return (
    <AppContext.Provider value={{ user: me.user ?? me, org, workspace, go, reloadMe }}>
      <div className="min-h-screen md:flex">
        <nav className="shrink-0 border-b border-slate-200 bg-slate-900 p-3 text-slate-300 md:w-56 md:border-b-0">
          <div className="mb-3 px-2 text-lg font-bold text-white">Automated <span className="text-xs font-medium text-indigo-300">by Aᴷ</span></div>
          <div className="mb-3 flex flex-col gap-2 text-slate-900">
            <Select aria-label="Organisation" value={org.id} onChange={e => setOrgId(e.target.value)}>{me.organisations.map((o: Org) => <option key={o.id} value={o.id}>{o.name}</option>)}</Select>
            {org.workspaces.length > 1 && <Select aria-label="Workspace" value={workspace} onChange={e => setWorkspaceId(e.target.value)}>{org.workspaces.map(w => <option key={w.id} value={w.id}>{w.name}</option>)}</Select>}
          </div>
          <ul className="flex flex-wrap gap-1 md:flex-col">
            {NAV.map(([key, name]) => <li key={key}><a href={`#/${key}`} className={cx('block rounded-lg px-2.5 py-1.5 text-sm', page === key ? 'bg-indigo-600 text-white' : 'hover:bg-slate-800')}>{name}</a></li>)}
          </ul>
          <div className="mt-4 px-2 text-xs"><div className="truncate">{me.email}</div><div className="capitalize">{org.role} · {org.plan} plan</div><button className="mt-1 underline" onClick={signOut}>Sign out</button></div>
        </nav>
        <main className="min-w-0 flex-1 p-4 md:p-6"><Page key={`${org.id}/${workspace}/${route}`} id={id} /></main>
      </div>
    </AppContext.Provider>
  )
}

function Onboarding({ done }: { done: () => Promise<void> }) {
  const { busy, run, messages } = useAction()
  const submit = (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault()
    const name = new FormData(e.currentTarget).get('name')
    run(async () => { await api('/orgs', 'POST', { name }); await done(); window.location.hash = '/upload' })
  }
  return (
    <form onSubmit={submit} className="mx-auto mt-24 flex max-w-sm flex-col gap-3 px-4">
      <h1 className="text-xl font-bold">Name your organisation</h1>
      <p className="text-sm text-slate-500">Your documents are private to it. Next step: upload your first invoice.</p>
      <Input name="name" aria-label="Organisation name" placeholder="e.g. Kulkarni & Co Accountants" required />
      {messages}
      <Button type="submit" disabled={busy}>Create workspace</Button>
    </form>
  )
}

createRoot(document.getElementById('root')!).render(<StrictMode><Root /></StrictMode>)
