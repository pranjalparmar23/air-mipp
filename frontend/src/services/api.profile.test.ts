// @vitest-environment jsdom
import type { AxiosAdapter, AxiosResponse, InternalAxiosRequestConfig } from 'axios'
import { afterEach, beforeEach, describe, expect, it } from 'vitest'
import { api, candidateAPI } from './api'

// The real axios instance, with only the network replaced.
let sent: InternalAxiosRequestConfig[] = []
const original = api.defaults.adapter

beforeEach(() => {
  sent = []
  const adapter: AxiosAdapter = async (config) => {
    sent.push(config)
    const data = { resume_id: 'r9', parsed_data: {}, source: 'declared' }
    return { data, status: 201, statusText: '', headers: {}, config } as AxiosResponse
  }
  api.defaults.adapter = adapter
  localStorage.clear()
})

afterEach(() => {
  api.defaults.adapter = original
  localStorage.clear()
})

describe('candidateAPI.createProfile', () => {
  it('posts the body to /candidate/profile', async () => {
    const body = { skills: ['Excel'], experience_years: 0 }

    const response = await candidateAPI.createProfile(body)

    expect(sent).toHaveLength(1)
    expect(sent[0]!.method).toBe('post')
    expect(sent[0]!.url).toBe('/candidate/profile')
    expect(JSON.parse(sent[0]!.data as string)).toEqual(body)
    expect(response.data.resume_id).toBe('r9')
    expect(response.data.source).toBe('declared')
  })

  it('sends the whole body it is given', async () => {
    const body = {
      skills: ['Triage'],
      name: 'Asha Rao',
      experience_years: 1.5,
      education: [{ institution: 'AIIMS', degree: 'BSc Nursing' }],
      certifications: ['BLS'],
    }

    await candidateAPI.createProfile(body)

    expect(JSON.parse(sent[0]!.data as string)).toEqual(body)
  })

  it('sends the token like every other call', async () => {
    localStorage.setItem('access_token', 'abc')

    await candidateAPI.createProfile({ skills: ['Excel'] })

    expect(sent[0]!.headers.Authorization).toBe('Bearer abc')
  })

  it('does not touch the other resume calls', async () => {
    await candidateAPI.listResumes()
    await candidateAPI.getResume('r1')

    expect(sent.map((c) => [c.method, c.url])).toEqual([
      ['get', '/candidate/resumes'],
      ['get', '/candidate/resume/r1'],
    ])
  })
})