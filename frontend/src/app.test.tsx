import { cleanup, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { api, ApiError, session } from './api'
import { can, type Org } from './context'
import { Badge, label, money, Table } from './ui'

afterEach(() => { cleanup(); vi.unstubAllGlobals(); session.clear() })

describe('ui helpers', () => {
  it('formats labels and Indian amounts', () => {
    expect(label('needs_review')).toBe('Needs review')
    expect(money('123456.5', 'INR')).toBe('INR 1,23,456.50')
    expect(money(null)).toBe('—')
  })
  it('renders status and empty states', () => {
    render(<><Badge value="needs_review" /><Table head={['a']} rows={[]} empty="Nothing to review." /></>)
    expect(screen.getByText('Needs review')).toBeTruthy()
    expect(screen.getByText('Nothing to review.')).toBeTruthy()
  })
  it('ranks roles', () => {
    const org = { role: 'reviewer' } as Org
    expect(can(org, 'viewer')).toBe(true)
    expect(can(org, 'editor')).toBe(false)
  })
})

describe('api client', () => {
  it('sends the bearer token and surfaces server errors', async () => {
    session.set('abc')
    const fetchMock = vi.fn().mockResolvedValue(new Response(JSON.stringify({ detail: 'Monthly limit reached' }), { status: 402 }))
    vi.stubGlobal('fetch', fetchMock)
    await expect(api('/x')).rejects.toEqual(new ApiError(402, 'Monthly limit reached'))
    expect(fetchMock.mock.calls[0][1].headers.get('Authorization')).toBe('Bearer abc')
  })
})
