import { createContext, useContext } from 'react'

export type Org = { id: string; name: string; plan: string; role: string; settings: any; workspaces: { id: string; name: string }[] }
export type App = { user: { id: string; email: string; name: string }; org: Org; workspace: string; go: (path: string) => void; reloadMe: () => Promise<void> }
export const AppContext = createContext<App>(null as unknown as App)
export const useApp = () => useContext(AppContext)
const ranks = ['viewer', 'reviewer', 'editor', 'admin', 'owner']
export const can = (org: Org, role: string) => ranks.indexOf(org.role) >= ranks.indexOf(role)
