import axios from 'axios'
import { t } from '../i18n'

/** Pull a human-readable message out of an Axios/FastAPI error, else use `fallback`. */
export function errorMessage(err: unknown, fallback: string): string {
  if (axios.isAxiosError(err)) {
    const detail = err.response?.data?.detail
    if (typeof detail === 'string') return detail
  }
  return fallback
}

/**
 * The problems the server found in each field of a request, as `{ field: message }`.
 * FastAPI answers a 422 with `detail` as a list of `{ loc: ["body", "<field>"], msg }`
 * (the interview start request does the same for its own checks), and this reads that.
 * Only the first message of a field is kept. Anything else (a text `detail`, no response,
 * a body that is not a list) gives an empty object, so the caller falls back to
 * `errorMessage`.
 */
export function fieldErrors(err: unknown): Record<string, string> {
  if (!axios.isAxiosError(err)) return {}
  const detail: unknown = err.response?.data?.detail
  if (!Array.isArray(detail)) return {}
  const found: Record<string, string> = {}
  for (const item of detail as unknown[]) {
    if (typeof item !== 'object' || item === null) continue
    const { loc, msg } = item as { loc?: unknown; msg?: unknown }
    if (!Array.isArray(loc) || typeof msg !== 'string' || msg.trim() === '') continue
    const field = loc[loc.length - 1]
    if (typeof field !== 'string' || field === '' || field in found) continue
    found[field] = msg.trim()
  }
  return found
}

/** HTTP status of an Axios error, if any. */
export function errorStatus(err: unknown): number | undefined {
  return axios.isAxiosError(err) ? err.response?.status : undefined
}

// ── Voice (Phase 8) ─────────────────────────────────────────

/**
 * What went wrong with a voice call, in a form a screen can act on.
 *
 * `code` is the server's own code when it sent one ("rate_limited", "tts_off",
 * "disabled", "not_found", ...). Otherwise it is one of ours: "network" (no answer),
 * "timeout", "aborted" (the app cancelled the call), "http_<status>" (an error body
 * the server did not shape) or "unknown" (not an HTTP error at all).
 */
export interface VoiceError {
  code: string
  message: string
  status?: number
  /** Whole seconds until the call could work again, when the server said so. */
  retryAfter?: number
}

/** What is said when a voice call fails and the server gave no sentence of its own. */
export function voiceFallbackMessage(): string {
  return t('errors.voiceUnavailable')
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
}

/** The text of a Blob. Blob.text() is missing in jsdom and in Safari before 14. */
function blobText(blob: Blob): Promise<string> {
  if (typeof blob.text === 'function') return blob.text()
  return new Promise((resolve, reject) => {
    const reader = new FileReader()
    reader.onload = () => resolve(String(reader.result ?? ''))
    reader.onerror = () => reject(reader.error)
    reader.readAsText(blob)
  })
}

/**
 * The body of an error response as an object. A call made with responseType "blob"
 * gets its error body as a Blob too, so that is read as text and parsed. Anything that
 * is not JSON (an HTML page from a proxy, say) gives undefined.
 */
async function errorBody(data: unknown): Promise<unknown> {
  let body = data
  if (typeof Blob !== 'undefined' && body instanceof Blob) {
    try {
      body = await blobText(body)
    } catch {
      return undefined
    }
  }
  if (typeof body === 'string') {
    try {
      return JSON.parse(body)
    } catch {
      return undefined
    }
  }
  return body
}

function waitFrom(value: unknown): number | undefined {
  const seconds = typeof value === 'string' && value.trim() !== '' ? Number(value) : value
  return typeof seconds === 'number' && Number.isFinite(seconds) && seconds >= 0
    ? Math.ceil(seconds)
    : undefined
}

/**
 * Turn whatever a voice call threw into a VoiceError. It never throws and never
 * returns an empty code or message. Voice errors are shaped {detail: {code, message,
 * retry_after?}}, unlike the string `detail` that errorMessage reads.
 */
export async function voiceError(
  err: unknown,
  fallback: string = voiceFallbackMessage(),
): Promise<VoiceError> {
  if (!axios.isAxiosError(err)) {
    return { code: 'unknown', message: fallback }
  }
  if (err.code === 'ERR_CANCELED') {
    return { code: 'aborted', message: t('errors.cancelled') }
  }

  const response = err.response
  if (!response) {
    const slow = err.code === 'ECONNABORTED' || err.code === 'ETIMEDOUT'
    return slow
      ? { code: 'timeout', message: t('errors.tookTooLong') }
      : { code: 'network', message: t('errors.unreachable') }
  }

  const status = response.status
  const body = await errorBody(response.data)
  const detail = isRecord(body) ? body.detail : undefined

  let code = `http_${status}`
  let message = fallback
  let retryAfter: number | undefined

  if (isRecord(detail)) {
    if (typeof detail.code === 'string' && detail.code.trim() !== '') {
      code = detail.code
    }
    if (typeof detail.message === 'string' && detail.message.trim() !== '') {
      message = detail.message
    }
    retryAfter = waitFrom(detail.retry_after)
  } else if (typeof detail === 'string' && detail.trim() !== '') {
    message = detail
  }
  retryAfter ??= waitFrom(response.headers?.['retry-after'])

  return retryAfter === undefined
    ? { code, message, status }
    : { code, message, status, retryAfter }
}