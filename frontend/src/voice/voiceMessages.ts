/**
 * What the interview screen says about voice (Phase 8, task 8). Pure functions: a code
 * goes in, a sentence comes out, so every message can be tested without a browser.
 *
 * Three sources of trouble, three functions:
 * - `recorderMessage`: the microphone or the recorder (codes from useVoiceRecorder).
 * - `transcribeMessage`: the call that turns a recording into text (a VoiceError).
 * - `speechNotice`: reading a question aloud (the state of useSpeech).
 *
 * Two fixed lines (task 13): `ENGLISH_ONLY`, beside the microphone, and `CHECK_SPOKEN`, under
 * the answer box once words were spoken into it.
 *
 * And two lines for a recording in progress (task 9): `recordingHint`, under the stop
 * button, and `recordingAnnouncement`, for screen readers.
 *
 * Typing is always available, so each message that blocks listening says so.
 * See docs/architecture/voice.md ("Voice controls").
 *
 * The words come from the catalog (Phase 9, task 12). Each one is a function, not a constant,
 * so it is worded in the language that is active when it is asked for.
 */

import type { VoiceError } from '../shared/errors'
import { t } from '../i18n'
import { formatClock, type RecorderErrorCode } from './recorderSupport'
import type { AudioLevel } from './useAudioLevel'
import type { Speech } from './useSpeech'

export function typeInstead(): string {
  return t('voice.typeInstead')
}

/**
 * Beside the microphone, so a candidate knows before speaking. The listening model, the
 * filler-word list and the reading voices are all English (docs/architecture/voice.md,
 * open item 37). It is not in the consent wording, so it needs no new consent version.
 */
export function englishOnly(): string {
  return t('voice.englishOnly')
}

/**
 * Under the answer box while it holds words that were spoken. Speech to text can mishear,
 * most of all on names and technical terms, and the answer is judged as written.
 */
export function checkSpoken(): string {
  return t('voice.checkSpoken')
}

/** The sentence for a recorder error. */
export function recorderMessage(code: RecorderErrorCode): string {
  switch (code) {
    case 'unsupported':
      return t('voice.unsupported', { typeInstead: typeInstead() })
    case 'permission_denied':
      return t('voice.permissionDenied')
    case 'no_microphone':
      return t('voice.noMicrophone')
    case 'mic_in_use':
      return t('voice.micInUse')
    case 'recorder_failed':
      return t('voice.recorderFailed')
    case 'too_short':
      return t('voice.tooShort')
  }
}

/**
 * Our own sentences for trouble that never reached the server's code list. Any other
 * code was sent by the server together with a sentence that is short and safe to show,
 * so that sentence is used as it is (a Map, so a code like "constructor" finds nothing).
 */
function clientMessage(code: string): string | undefined {
  switch (code) {
    case 'network':
      return t('voice.network')
    case 'timeout':
      return t('voice.timeout')
    case 'unknown':
      return t('voice.unavailable', { typeInstead: typeInstead() })
    default:
      // A code like "constructor" finds nothing here: only the three above are ours.
      return undefined
  }
}

/** "http_502": an error body the server did not shape, such as a page from a proxy. */
const UNSHAPED = /^http_\d+$/

/** "20 seconds", "1 minute", "3 hours": a wait in the largest unit that fits, rounded up. */
export function waitPhrase(seconds: number | undefined): string | null {
  if (seconds === undefined || !Number.isFinite(seconds) || seconds <= 0) return null
  if (seconds < 60) return t('voice.seconds', { count: Math.ceil(seconds) })
  if (seconds < 3600) return t('voice.minutes', { count: Math.ceil(seconds / 60) })
  return t('voice.hours', { count: Math.ceil(seconds / 3600) })
}

/**
 * The sentence for a failed transcription, or null when nothing should be shown
 * (the app cancelled the call itself). A wait that the server named is added unless
 * the server's own sentence already tells the candidate to try again.
 */
export function transcribeMessage(error: VoiceError): string | null {
  if (error.code === 'aborted') return null

  const own = clientMessage(error.code)
  if (own !== undefined) return own
  if (UNSHAPED.test(error.code)) return clientMessage('unknown') ?? error.message

  const wait = waitPhrase(error.retryAfter)
  if (wait === null || /try again/i.test(error.message)) return error.message
  return t('voice.tryAgainIn', { message: error.message, wait })
}

/**
 * A line about reading aloud, or null when all is well. The question is always on the
 * screen too, so none of these stops the interview. The most useful line wins:
 * a click is needed, then a failure, then a change to the browser's voice.
 */
export function speechNotice(speech: Pick<Speech, 'blocked' | 'error' | 'fellBackFrom'>): string | null {
  if (speech.blocked) return t('voice.blocked')
  if (speech.error === 'unsupported') return t('voice.speechUnsupported')
  if (speech.error === 'speech_failed') return t('voice.speechFailed')
  if (speech.fellBackFrom !== null) return t('voice.fellBack')
  return null
}

export interface RecordingView {
  elapsedSeconds: number
  maxSeconds: number
  /** A pause will end the recording by itself (hands-free, and the sound can be measured). */
  autoStop: boolean
  level: Pick<AudioLevel, 'speaking' | 'heardSpeech'>
}

/**
 * The line under the stop button while recording: the time, then what to do. By hand,
 * it says to click. Hands-free, it says what the microphone is waiting for or hearing.
 */
export function recordingHint(view: RecordingView): string {
  const clock = t('voice.recordingClock', {
    elapsed: formatClock(view.elapsedSeconds),
    max: formatClock(view.maxSeconds),
  })
  if (!view.autoStop) return t('voice.clickToStop', { clock })
  if (!view.level.heardSpeech) return t('voice.waitingToSpeak', { clock })
  if (view.level.speaking) return t('voice.hearingYou', { clock })
  return t('voice.stopsOnPause', { clock })
}

/** What a screen reader hears when recording starts. Not repeated as the time moves on. */
export function recordingAnnouncement(autoStop: boolean): string {
  return autoStop ? t('voice.startedAuto') : t('voice.started')
}