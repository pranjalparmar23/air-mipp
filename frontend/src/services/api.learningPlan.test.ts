// @vitest-environment jsdom
import type { AxiosAdapter, AxiosResponse, InternalAxiosRequestConfig } from 'axios'
import { afterEach, beforeEach, describe, expect, it } from 'vitest'
import { api, buildPlanParams, candidateAPI } from './api'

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

describe('buildPlanParams', () => {
  it('is just the two ids for the call the app has always made', () => {
    expect(buildPlanParams('r1', 'j1')).toEqual({ resume_id: 'r1', jd_id: 'j1' })
    expect(buildPlanParams('r1', 'j1', {})).toEqual({ resume_id: 'r1', jd_id: 'j1' })
  })

  it('adds the hours', () => {
    expect(buildPlanParams('r1', 'j1', { hoursPerWeek: 8 })).toEqual({
      resume_id: 'r1',
      jd_id: 'j1',
      hours_per_week: 8,
    })
  })

  it('sends free_only when it is chosen, also when it is false', () => {
    expect(buildPlanParams('r1', 'j1', { freeOnly: false }).free_only).toBe(false)
    expect(buildPlanParams('r1', 'j1', { freeOnly: true }).free_only).toBe(true)
  })

  it.each([null, undefined, 7.5, Number.NaN, Number.POSITIVE_INFINITY])(
    'leaves out hours that are %j',
    (hoursPerWeek) => {
      expect(buildPlanParams('r1', 'j1', { hoursPerWeek })).not.toHaveProperty('hours_per_week')
    },
  )

  it('leaves the range to the server', () => {
    expect(buildPlanParams('r1', 'j1', { hoursPerWeek: 99 }).hours_per_week).toBe(99)
  })

  it('leaves out free_only that is not a flag', () => {
    const options = { freeOnly: 'no' } as unknown as { freeOnly: boolean }
    expect(buildPlanParams('r1', 'j1', options)).not.toHaveProperty('free_only')
  })
})

describe('candidateAPI.getLearningPlan', () => {
  it('asks for /candidate/learning-plan with the ids only, as before', async () => {
    await candidateAPI.getLearningPlan('r1', 'j1')

    expect(sent).toHaveLength(1)
    expect(sent[0]!.method).toBe('get')
    expect(sent[0]!.url).toBe('/candidate/learning-plan')
    expect(sent[0]!.params).toEqual({ resume_id: 'r1', jd_id: 'j1' })
  })

  it('sends the settings that were chosen', async () => {
    await candidateAPI.getLearningPlan('r1', 'j1', { hoursPerWeek: 6, freeOnly: false })

    expect(sent[0]!.params).toEqual({
      resume_id: 'r1',
      jd_id: 'j1',
      hours_per_week: 6,
      free_only: false,
    })
  })

  it('does not send "no limit" as a parameter', async () => {
    await candidateAPI.getLearningPlan('r1', 'j1', { hoursPerWeek: null, freeOnly: true })

    expect(sent[0]!.params).toEqual({ resume_id: 'r1', jd_id: 'j1', free_only: true })
  })
})