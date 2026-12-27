// @vitest-environment jsdom
import type { AxiosAdapter, AxiosResponse, InternalAxiosRequestConfig } from 'axios'
import { afterEach, beforeEach, describe, expect, it } from 'vitest'
import { adminAPI, api } from './api'

// The real axios instance, with only the network replaced.
let sent: InternalAxiosRequestConfig[] = []
const original = api.defaults.adapter

beforeEach(() => {
  sent = []
  const adapter: AxiosAdapter = async (config) => {
    sent.push(config)
    const data = { summary: { minimum: 3 }, families: [], types: [], cells: [], gaps: [] }
    return { data, status: 200, statusText: '', headers: {}, config } as AxiosResponse
  }
  api.defaults.adapter = adapter
  localStorage.clear()
})

afterEach(() => {
  api.defaults.adapter = original
  localStorage.clear()
})

describe('adminAPI.getKnowledgeCoverage', () => {
  it('asks GET /admin/knowledge/coverage', async () => {
    const response = await adminAPI.getKnowledgeCoverage()

    expect(sent).toHaveLength(1)
    expect(sent[0]!.method).toBe('get')
    expect(sent[0]!.url).toBe('/admin/knowledge/coverage')
    expect(response.data.summary.minimum).toBe(3)
  })

  it('sends no minimum unless it is given, so the server picks its own', async () => {
    await adminAPI.getKnowledgeCoverage()

    expect(sent[0]!.params).toBeUndefined()
  })

  it('sends the minimum as a query parameter', async () => {
    await adminAPI.getKnowledgeCoverage(5)

    expect(sent[0]!.params).toEqual({ minimum: 5 })
  })

  it('sends a minimum of 1', async () => {
    await adminAPI.getKnowledgeCoverage(1)

    expect(sent[0]!.params).toEqual({ minimum: 1 })
  })

  it('sends the token like every other call', async () => {
    localStorage.setItem('access_token', 'abc')

    await adminAPI.getKnowledgeCoverage()

    expect(sent[0]!.headers.Authorization).toBe('Bearer abc')
  })
})