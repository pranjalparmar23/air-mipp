// @vitest-environment jsdom
// The voice words follow the language (Phase 9, task 12, step 3): the controls on the interview
// screen, the sentences made by voiceMessages, and the consent wording, which does NOT follow it
// (it is versioned; see consentText.ts).

import { act, cleanup, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { registerLanguage, setLanguage } from '../i18n'
import { ConsentDialog } from './ConsentDialog'
import * as consent from './consentText'
import type { VoiceAnswer } from './useVoiceAnswer'
import {
  checkSpoken,
  englishOnly,
  recorderMessage,
  recordingAnnouncement,
  recordingHint,
  speechNotice,
  transcribeMessage,
  typeInstead,
  waitPhrase,
} from './voiceMessages'
import {
  AnswerVoice,
  ConsentPrompt,
  ConsentStatus,
  HandsFreeSwitch,
  ListenButton,
  ReadAloudSwitch,
  SpeechNotice,
} from './VoiceControls'

registerLanguage(
  { code: 'xx', name: 'Test language', dir: 'ltr' },
  {
    common: { cancel: 'XX-cancel' },
    voice: {
      typeInstead: 'XX-type-instead',
      englishOnly: 'XX-english-only',
      checkSpoken: 'XX-check-spoken',
      unsupported: 'XX-unsupported {{typeInstead}}',
      permissionDenied: 'XX-denied',
      noMicrophone: 'XX-no-mic',
      micInUse: 'XX-mic-in-use',
      recorderFailed: 'XX-recorder-failed',
      tooShort: 'XX-too-short',
      network: 'XX-network',
      timeout: 'XX-timeout',
      unavailable: 'XX-unavailable {{typeInstead}}',
      seconds_one: 'XX-{{count}}-sec',
      seconds_other: 'XX-{{count}}-secs',
      minutes_one: 'XX-{{count}}-min',
      minutes_other: 'XX-{{count}}-mins',
      hours_one: 'XX-{{count}}-hour',
      hours_other: 'XX-{{count}}-hours',
      tryAgainIn: '{{message}} XX-again-in-{{wait}}',
      blocked: 'XX-blocked',
      speechUnsupported: 'XX-speech-unsupported',
      speechFailed: 'XX-speech-failed',
      fellBack: 'XX-fell-back',
      recordingClock: 'XX-rec-{{elapsed}}-of-{{max}}',
      clickToStop: '{{clock}} XX-click-to-stop',
      waitingToSpeak: '{{clock}} XX-waiting',
      hearingYou: '{{clock}} XX-hearing',
      stopsOnPause: '{{clock}} XX-stops-on-pause',
      startedAuto: 'XX-started-auto',
      started: 'XX-started',
      microphoneVolume: 'XX-volume',
      allowMicrophone: 'XX-allow-mic',
      transcribingHint: 'XX-transcribing-hint',
      stopRecording: 'XX-stop',
      recordAnswer: 'XX-record',
      waitingForMicrophone: 'XX-waiting-mic',
      transcribingLabel: 'XX-transcribing-label',
      dismissMessage: 'XX-dismiss',
      recordings_one: 'XX-{{count}}-recording',
      recordings_other: 'XX-{{count}}-recordings',
      runningLow: 'XX-low {{recordings}}',
      answerByVoice: 'XX-answer-by-voice',
      answersOn: 'XX-answers-on',
      withdrawLabel: 'XX-withdraw-label',
      withdraw: 'XX-withdraw',
      withdrawing: 'XX-withdrawing',
      readAloud: 'XX-read-aloud',
      handsFree: 'XX-hands-free',
      handsFreeTitle: 'XX-hands-free-title',
      listen: 'XX-listen',
      loadingVoice: 'XX-loading-voice',
      stopReading: 'XX-stop-reading',
      play: 'XX-play',
      wordingVersion: 'XX-version-{{version}}',
    },
  },
)

afterEach(async () => {
  cleanup()
  vi.restoreAllMocks()
  await setLanguage('en')
})

const speak = () => act(async () => void (await setLanguage('xx')))

function answer(change: Partial<VoiceAnswer> = {}): VoiceAnswer {
  return {
    supported: true,
    status: 'idle',
    elapsedSeconds: 0,
    maxSeconds: 120,
    level: { available: true, phase: 'idle', meter: 0.4, speaking: false, heardSpeech: false, outcome: null },
    autoStop: false,
    error: null,
    remaining: null,
    start: vi.fn(async () => {}),
    stop: vi.fn(),
    cancel: vi.fn(),
    clearError: vi.fn(),
    ...change,
  }
}

describe('the voice controls are drawn again when the language changes', () => {
  it('AnswerVoice: idle, then each state', async () => {
    const view = render(<AnswerVoice voice={answer()} />)
    expect(screen.getByRole('button', { name: 'Record your answer' })).toBeTruthy()
    expect(screen.getByText('Voice understands English only.')).toBeTruthy()
    await speak()
    expect(screen.getByRole('button', { name: 'XX-record' })).toBeTruthy()
    expect(screen.getByText('XX-english-only')).toBeTruthy()

    view.rerender(<AnswerVoice voice={answer({ status: 'requesting' })} />)
    expect(screen.getByRole('button', { name: 'XX-waiting-mic' })).toBeTruthy()
    expect(screen.getByText('XX-allow-mic')).toBeTruthy()
    expect(screen.getByRole('button', { name: 'XX-cancel' })).toBeTruthy()

    view.rerender(<AnswerVoice voice={answer({ status: 'transcribing' })} />)
    expect(screen.getByRole('button', { name: 'XX-transcribing-label' })).toBeTruthy()
    expect(screen.getByText('XX-transcribing-hint')).toBeTruthy()

    view.rerender(<AnswerVoice voice={answer({ status: 'recording', elapsedSeconds: 5, autoStop: true })} />)
    expect(screen.getByRole('button', { name: 'XX-stop' })).toBeTruthy()
    expect(screen.getByRole('meter', { name: 'XX-volume' })).toBeTruthy()
    expect(screen.getByText('XX-rec-0:05-of-2:00 XX-waiting')).toBeTruthy()
    expect(screen.getByRole('status').textContent).toBe('XX-started-auto')

    view.rerender(
      <AnswerVoice voice={answer({ error: 'Something went wrong', remaining: { requests: 1, seconds: 30 } })} />,
    )
    expect(screen.getByRole('button', { name: 'XX-dismiss' })).toBeTruthy()
    expect(screen.getByText('Something went wrong')).toBeTruthy()

    view.rerender(<AnswerVoice voice={answer({ remaining: { requests: 2, seconds: 30 } })} />)
    expect(screen.getByText('XX-low XX-2-recordings')).toBeTruthy()
    view.rerender(<AnswerVoice voice={answer({ remaining: { requests: 1, seconds: 30 } })} />)
    expect(screen.getByText('XX-low XX-1-recording')).toBeTruthy()
  })

  it('the consent controls, the switches, the listen button and the notice', async () => {
    render(
      <>
        <ConsentPrompt onOpen={() => {}} />
        <ConsentStatus onWithdraw={() => {}} />
        <ReadAloudSwitch on={false} onChange={() => {}} />
        <HandsFreeSwitch on={false} onChange={() => {}} />
        <ListenButton status="idle" onPlay={() => {}} onStop={() => {}} />
        <SpeechNotice speech={{ blocked: true, error: null, fellBackFrom: null }} onPlay={() => {}} />
      </>,
    )
    expect(screen.getByText('Answer by voice')).toBeTruthy()
    expect(screen.getByText('Voice answers: on')).toBeTruthy()
    expect(screen.getByRole('button', { name: 'Withdraw permission to record my voice' })).toBeTruthy()
    expect(screen.getByText('Withdraw')).toBeTruthy()
    expect(screen.getByRole('switch', { name: 'Read questions aloud' })).toBeTruthy()
    expect(screen.getByRole('switch', { name: 'Hands-free answers' }).getAttribute('title')).toBe(
      'The microphone opens after each question and stops when you pause',
    )
    expect(screen.getByRole('button', { name: 'Listen to this question' })).toBeTruthy()
    expect(screen.getByText('Your browser needs a click before it can read aloud. Press Play.')).toBeTruthy()
    expect(screen.getByRole('button', { name: 'Play' })).toBeTruthy()

    await speak()
    expect(screen.getByText('XX-answer-by-voice')).toBeTruthy()
    expect(screen.getByText('XX-answers-on')).toBeTruthy()
    expect(screen.getByRole('button', { name: 'XX-withdraw-label' })).toBeTruthy()
    expect(screen.getByText('XX-withdraw')).toBeTruthy()
    expect(screen.getByRole('switch', { name: 'XX-read-aloud' })).toBeTruthy()
    expect(screen.getByRole('switch', { name: 'XX-hands-free' }).getAttribute('title')).toBe('XX-hands-free-title')
    expect(screen.getByRole('button', { name: 'XX-listen' })).toBeTruthy()
    expect(screen.getByText('XX-blocked')).toBeTruthy()
    expect(screen.getByRole('button', { name: 'XX-play' })).toBeTruthy()
  })

  it('ConsentStatus shows its busy label, and ListenButton its other two', async () => {
    render(
      <>
        <ConsentStatus onWithdraw={() => {}} busy />
        <ListenButton status="loading" onPlay={() => {}} onStop={() => {}} />
        <ListenButton status="speaking" onPlay={() => {}} onStop={() => {}} />
      </>,
    )
    expect(screen.getByText('Withdrawing…')).toBeTruthy()
    expect(screen.getByRole('button', { name: 'Loading the voice. Click to cancel' })).toBeTruthy()
    expect(screen.getByRole('button', { name: 'Stop reading' })).toBeTruthy()
    await speak()
    expect(screen.getByText('XX-withdrawing')).toBeTruthy()
    expect(screen.getByRole('button', { name: 'XX-loading-voice' })).toBeTruthy()
    expect(screen.getByRole('button', { name: 'XX-stop-reading' })).toBeTruthy()
  })

  it('the consent dialog shows the wording version in the language, and the wording itself in English', async () => {
    render(
      <ConsentDialog version="2026-12-v1" outdated={false} busy={false} onAgree={async () => 'given'} onClose={() => {}} />,
    )
    expect(screen.getByText('Wording version 2026-12-v1')).toBeTruthy()
    await speak()
    expect(screen.getByText('XX-version-2026-12-v1')).toBeTruthy()
    // The consent text is versioned: a translation needs its own version, so it stays as it is.
    expect(screen.getByRole('heading', { name: consent.CONSENT_TITLE })).toBeTruthy()
    expect(screen.getByRole('button', { name: consent.AGREE_LABEL })).toBeTruthy()
    expect(screen.getByRole('button', { name: consent.DECLINE_LABEL })).toBeTruthy()
    expect(screen.getByText(consent.CONSENT_INTRO)).toBeTruthy()
  })
})

describe('the sentences are made in the language active when they are asked for', () => {
  it('has the same English as before', () => {
    expect(typeInstead()).toBe('You can type your answer instead.')
    expect(englishOnly()).toBe('Voice understands English only.')
    expect(checkSpoken()).toBe('Voice can mishear. Read your answer and fix any words before you send it.')
    expect(recorderMessage('unsupported')).toBe(
      'Recording is not available in this browser or on this page (it needs https). You can type your answer instead.',
    )
    expect(waitPhrase(1)).toBe('1 second')
    expect(waitPhrase(90)).toBe('2 minutes')
    expect(waitPhrase(7200)).toBe('2 hours')
    expect(transcribeMessage({ code: 'rate_limited', message: 'Slow down.', retryAfter: 20 })).toBe(
      'Slow down. Try again in 20 seconds.',
    )
    expect(recordingAnnouncement(true)).toBe('Recording started. It stops when you pause.')
    expect(recordingAnnouncement(false)).toBe('Recording started.')
  })

  it('words recorder, transcription and reading-aloud sentences', async () => {
    await speak()
    expect(typeInstead()).toBe('XX-type-instead')
    expect(englishOnly()).toBe('XX-english-only')
    expect(checkSpoken()).toBe('XX-check-spoken')
    expect(recorderMessage('unsupported')).toBe('XX-unsupported XX-type-instead')
    expect(recorderMessage('permission_denied')).toBe('XX-denied')
    expect(recorderMessage('no_microphone')).toBe('XX-no-mic')
    expect(recorderMessage('mic_in_use')).toBe('XX-mic-in-use')
    expect(recorderMessage('recorder_failed')).toBe('XX-recorder-failed')
    expect(recorderMessage('too_short')).toBe('XX-too-short')
    expect(transcribeMessage({ code: 'network', message: '' })).toBe('XX-network')
    expect(transcribeMessage({ code: 'timeout', message: '' })).toBe('XX-timeout')
    expect(transcribeMessage({ code: 'unknown', message: '' })).toBe('XX-unavailable XX-type-instead')
    expect(transcribeMessage({ code: 'http_502', message: '' })).toBe('XX-unavailable XX-type-instead')
    expect(transcribeMessage({ code: 'aborted', message: '' })).toBeNull()
    expect(waitPhrase(1)).toBe('XX-1-sec')
    expect(waitPhrase(30)).toBe('XX-30-secs')
    expect(waitPhrase(60)).toBe('XX-1-min')
    expect(waitPhrase(3600)).toBe('XX-1-hour')
    expect(waitPhrase(7200)).toBe('XX-2-hours')
    expect(transcribeMessage({ code: 'rate_limited', message: 'Slow down.', retryAfter: 20 })).toBe(
      'Slow down. XX-again-in-XX-20-secs',
    )
    expect(speechNotice({ blocked: true, error: null, fellBackFrom: null })).toBe('XX-blocked')
    expect(speechNotice({ blocked: false, error: 'unsupported', fellBackFrom: null })).toBe('XX-speech-unsupported')
    expect(speechNotice({ blocked: false, error: 'speech_failed', fellBackFrom: null })).toBe('XX-speech-failed')
    expect(speechNotice({ blocked: false, error: null, fellBackFrom: 'a-voice' as never })).toBe('XX-fell-back')
  })

  it('words the line under the stop button and the announcement', async () => {
    const view = (autoStop: boolean, heardSpeech: boolean, speaking: boolean) => ({
      elapsedSeconds: 65,
      maxSeconds: 120,
      autoStop,
      level: { heardSpeech, speaking },
    })
    expect(recordingHint(view(false, false, false))).toBe('Recording 1:05 / 2:00. Click to stop.')
    expect(recordingHint(view(true, false, false))).toBe('Recording 1:05 / 2:00. Waiting for you to speak.')
    expect(recordingHint(view(true, true, true))).toBe('Recording 1:05 / 2:00. Hearing you. It stops when you pause.')
    expect(recordingHint(view(true, true, false))).toBe('Recording 1:05 / 2:00. It stops when you pause.')
    await speak()
    expect(recordingHint(view(false, false, false))).toBe('XX-rec-1:05-of-2:00 XX-click-to-stop')
    expect(recordingHint(view(true, false, false))).toBe('XX-rec-1:05-of-2:00 XX-waiting')
    expect(recordingHint(view(true, true, true))).toBe('XX-rec-1:05-of-2:00 XX-hearing')
    expect(recordingHint(view(true, true, false))).toBe('XX-rec-1:05-of-2:00 XX-stops-on-pause')
    expect(recordingAnnouncement(true)).toBe('XX-started-auto')
    expect(recordingAnnouncement(false)).toBe('XX-started')
  })

  it("leaves the server's own sentence as it is", async () => {
    await speak()
    expect(transcribeMessage({ code: 'quota_exceeded', message: 'Try again tomorrow.' })).toBe('Try again tomorrow.')
  })
})
