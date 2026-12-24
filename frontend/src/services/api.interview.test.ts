// @vitest-environment jsdom
import type { AxiosAdapter, AxiosResponse, InternalAxiosRequestConfig } from 'axios'
import { afterEach, beforeEach, describe, expect, it } from 'vitest'
import { api, buildStartBody, candidateAPI } from './api'

// The real axios instance, with only the network replaced.
let sent: InternalAxiosRequestConfig[] = []
const original = api.defaults.adapter

beforeEach(() => {
  sent = []
  const adapter: AxiosAdapter = async (config) => {
    sent.push(config)
    return { data: {}, status: 200, statusText: '', headers: {}, config } as AxiosResponse
  }
  api.defaults.adapter = adapter
  localStorage.clear()
})

afterEach(() => {
  api.defaults.adapter = original
  localStorage.clear()
})

const body = () => JSON.parse(String(sent[0]!.data)) as Record<string, unknown>

describe('buildStartBody', () => {
  it('is {company, role} for the call the app has always made', () => {
    expect(buildStartBody('Amazon', 'Backend Engineer')).toEqual({
      company: 'Amazon',
      role: 'Backend Engineer',
    })
  })

  it.each([null, undefined, '', '   '])('leaves the company out when it is %j', (company) => {
    expect(buildStartBody(company, 'Staff Nurse')).toEqual({ role: 'Staff Nurse' })
  })

  it('trims the company', () => {
    expect(buildStartBody('  Acme  ', 'Nurse').company).toBe('Acme')
  })

  it('sends the choices that were made', () => {
    expect(
      buildStartBody('Acme', 'Nurse', {
        role_family: 'healthcare',
        level: 'senior',
        interview_type: 'panel',
        max_questions: 8,
        language: 'en',
        voice: true,
      }),
    ).toEqual({
      company: 'Acme',
      role: 'Nurse',
      role_family: 'healthcare',
      level: 'senior',
      interview_type: 'panel',
      max_questions: 8,
      language: 'en',
      voice: true,
    })
  })

  it('leaves out a choice that was not made', () => {
    expect(
      buildStartBody('Acme', 'Nurse', {
        role_family: null,
        level: undefined,
        interview_type: '',
        max_questions: null,
        language: '  ',
      }),
    ).toEqual({ company: 'Acme', role: 'Nurse' })
  })

  it('leaves a choice that was not made out altogether, not as an empty value', () => {
    const got = buildStartBody('Acme', 'Nurse', { level: undefined, language: null, voice: undefined })

    expect(Object.keys(got)).toEqual(['company', 'role'])
  })

  it('sends false and zero, which are choices', () => {
    const got = buildStartBody('Acme', 'Nurse', { voice: false, max_questions: 0 })

    expect(got.voice).toBe(false)
    expect(got.max_questions).toBe(0)
  })

  it('trims a text choice', () => {
    expect(buildStartBody(null, 'Nurse', { level: ' senior ' }).level).toBe('senior')
  })

  it('always sends the role, without the space around it', () => {
    expect(buildStartBody(null, 'Staff Nurse').role).toBe('Staff Nurse')
    expect(buildStartBody(null, '  Staff Nurse  ').role).toBe('Staff Nurse')
  })

  it('does not send a field it does not know about by name', () => {
    const odd = { ...{ level: 'mid' }, surprise: 'x' }

    expect(Object.keys(buildStartBody(null, 'Nurse', odd))).toEqual(['role', 'level', 'surprise'])
  })
})

describe('startInterview', () => {
  it('posts the body the app has always sent when given a company and a role', async () => {
    await candidateAPI.startInterview('Amazon', 'Backend Engineer')

    expect(sent).toHaveLength(1)
    expect(sent[0]!.method).toBe('post')
    expect(sent[0]!.url).toBe('/candidate/interview/start')
    expect(body()).toEqual({ company: 'Amazon', role: 'Backend Engineer' })
  })

  it('posts the choices with it', async () => {
    await candidateAPI.startInterview(null, 'Staff Nurse', {
      role_family: 'healthcare',
      interview_type: 'panel',
    })

    expect(body()).toEqual({
      role: 'Staff Nurse',
      role_family: 'healthcare',
      interview_type: 'panel',
    })
  })
})

describe('getInterviewOptions', () => {
  it('asks GET /candidate/interview/options, with no body and no parameters', async () => {
    await candidateAPI.getInterviewOptions()

    expect(sent).toHaveLength(1)
    expect(sent[0]!.method).toBe('get')
    expect(sent[0]!.url).toBe('/candidate/interview/options')
    expect(sent[0]!.data).toBeUndefined()
    expect(sent[0]!.params).toBeUndefined()
  })
})

describe('suggestInterview', () => {
  it('asks GET /candidate/interview/suggest with the role as a query parameter', async () => {
    await candidateAPI.suggestInterview('Staff Nurse')

    expect(sent[0]!.method).toBe('get')
    expect(sent[0]!.url).toBe('/candidate/interview/suggest')
    expect(sent[0]!.params).toEqual({ role: 'Staff Nurse' })
    expect(sent[0]!.data).toBeUndefined()
  })

  it('does not put the role in the address itself', async () => {
    await candidateAPI.suggestInterview('Sales & Marketing')

    expect(String(sent[0]!.url)).not.toContain('Sales')
  })

  it('can be given a signal to cancel the call', async () => {
    const controller = new AbortController()

    await candidateAPI.suggestInterview('Staff Nurse', controller.signal)

    expect(sent[0]!.signal).toBe(controller.signal)
  })

  it('sends no signal when it is given none', async () => {
    await candidateAPI.suggestInterview('Staff Nurse')

    expect(sent[0]!.signal).toBeUndefined()
  })
})