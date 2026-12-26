// @vitest-environment jsdom
// The shared words follow the language (Phase 9, task 12, step 3): the sentences made by
// voiceError, and the source list.

import { cleanup, render, screen, act } from '@testing-library/react'
import { AxiosError, AxiosHeaders, CanceledError, type AxiosResponse } from 'axios'
import { afterEach, describe, expect, it } from 'vitest'
import { registerLanguage, setLanguage } from '../i18n'
import { voiceError } from './errors'
import { SourceList } from './Sources'
import { creditLine } from './sourceHelpers'

registerLanguage(
  { code: 'xx', name: 'Test language', dir: 'ltr' },
  {
    errors: {
      voiceUnavailable: 'XX-voice-unavailable',
      cancelled: 'XX-cancelled',
      tookTooLong: 'XX-took-too-long',
      unreachable: 'XX-unreachable',
    },
    sources: { heading: 'XX-sources', licence: 'XX-licence-{{licence}}' },
  },
)

afterEach(async () => {
  cleanup()
  await setLanguage('en')
})

const speak = () => act(async () => void (await setLanguage('xx')))

describe('voiceError words its own sentences when it is called', () => {
  const failure = (status?: number, code?: string): AxiosError => {
    const config = { headers: new AxiosHeaders() }
    const response = status
      ? ({ status, statusText: '', headers: {}, config, data: { detail: { code: 'x', message: 'Server words.' } } } as AxiosResponse)
      : undefined
    return new AxiosError('failed', code, config, undefined, response)
  }

  it('in English, as it always did', async () => {
    expect((await voiceError(new Error('x'))).message).toBe('Voice is not available right now.')
    expect((await voiceError(new CanceledError())).message).toBe('The request was cancelled.')
    expect((await voiceError(failure(undefined, 'ECONNABORTED'))).message).toBe('The request took too long.')
    expect((await voiceError(failure(undefined, 'ERR_NETWORK'))).message).toBe('Could not reach the server.')
  })

  it('in the active language', async () => {
    await speak()
    expect((await voiceError(new Error('x'))).message).toBe('XX-voice-unavailable')
    expect((await voiceError(new CanceledError())).message).toBe('XX-cancelled')
    expect((await voiceError(failure(undefined, 'ECONNABORTED'))).message).toBe('XX-took-too-long')
    expect((await voiceError(failure(undefined, 'ERR_NETWORK'))).message).toBe('XX-unreachable')
    expect((await voiceError(failure(500))).message).toBe('Server words.')
  })
})

describe('the source list', () => {
  const sources = [{ title: 'A page', url: 'https://example.org/a', licence: 'CC BY 4.0', attribution: '' }]

  it('has its English heading and credit line', () => {
    render(<SourceList sources={sources} />)
    expect(screen.getByText('Sources')).toBeTruthy()
    expect(screen.getByText('Licence: CC BY 4.0')).toBeTruthy()
    expect(creditLine({ attribution: '', licence: 'MIT' })).toBe('Licence: MIT')
    expect(creditLine({ attribution: 'By A', licence: 'MIT' })).toBe('By A')
    expect(creditLine({ attribution: '', licence: '' })).toBe('')
  })

  it('follows the language, and keeps a heading it is given', async () => {
    render(
      <>
        <SourceList sources={sources} />
        <SourceList sources={sources} heading="Based on" />
      </>,
    )
    await speak()
    expect(screen.getByText('XX-sources')).toBeTruthy()
    expect(screen.getAllByText('XX-licence-CC BY 4.0')).toHaveLength(2)
    expect(screen.getByText('Based on')).toBeTruthy()
  })
})
