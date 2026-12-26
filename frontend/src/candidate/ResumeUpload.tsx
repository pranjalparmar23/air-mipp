import { useId, useRef, useState } from 'react'
import toast from 'react-hot-toast'
import { X, Upload, FileText, Loader2, AlertCircle } from 'lucide-react'
import { candidateAPI } from '../services/api'
import axios from 'axios'
import { Trans, formatDecimal, t, useT } from '../i18n'
import { FOCUS_RING, SPIN, TAP_TARGET } from '../shared/a11y'
import LiveStatus from '../shared/LiveStatus'
import { useModalFocus } from '../shared/useModalFocus'

type Mode = 'resume' | 'jd'

/** A pasted job description shorter than this is too short to analyse. */
const MIN_JD_CHARS = 20

interface Props {
  mode: Mode
  onClose: () => void
  onSuccess: () => void
}

export default function ResumeUpload({ mode, onClose, onSuccess }: Props) {
  const modal = useModalFocus({ onEscape: onClose })
  const titleId = useId()
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/60 backdrop-blur-sm">
      <div
        role="dialog"
        aria-modal="true"
        aria-labelledby={titleId}
        {...modal}
        className="w-full max-w-lg max-h-[92vh] overflow-y-auto bg-[#141B2D] border border-white/[0.08] rounded-lg shadow-2xl outline-none"
        onClick={(e) => e.stopPropagation()}
      >
        <Header mode={mode} titleId={titleId} onClose={onClose} />
        {mode === 'resume' ? (
          <ResumeUploader onSuccess={onSuccess} />
        ) : (
          <JDComposer onSuccess={onSuccess} />
        )}
      </div>
    </div>
  )
}

// ═════════════════════════════════════════════════════════════
// Header
// ═════════════════════════════════════════════════════════════

function Header({ mode, titleId, onClose }: { mode: Mode; titleId: string; onClose: () => void }) {
  const t = useT()
  const config =
    mode === 'resume'
      ? { eyebrow: t('resume.addResumeEyebrow'), title: t('resume.addResumeTitle') }
      : { eyebrow: t('resume.addRoleEyebrow'), title: t('resume.addRoleTitle') }

  return (
    <div className="flex items-start justify-between p-6 border-b border-white/[0.06]">
      <div>
        <div className="text-[0.6875rem] tracking-[0.2em] uppercase text-[#8996AD] mb-1">
          {config.eyebrow}
        </div>
        <h2
          id={titleId}
          className="text-2xl text-[#E7ECF3] leading-tight"
          style={{ fontFamily: '"Instrument Serif", Georgia, serif' }}
        >
          {config.title}
        </h2>
      </div>
      <button
        onClick={onClose}
        className={`text-[#8996AD] hover:text-[#E7ECF3] transition-colors -mt-3 -mr-3 flex items-center justify-center rounded ${TAP_TARGET} ${FOCUS_RING}`}
        aria-label={t('common.close')}
      >
        <X size={18} aria-hidden="true" />
      </button>
    </div>
  )
}

// ═════════════════════════════════════════════════════════════
// Resume uploader (drag-and-drop PDF)
// ═════════════════════════════════════════════════════════════

function ResumeUploader({ onSuccess }: { onSuccess: () => void }) {
  const t = useT()
  const [file, setFile] = useState<File | null>(null)
  const [dragging, setDragging] = useState(false)
  const [uploading, setUploading] = useState(false)
  // Why the last file was turned away, kept on the screen: a toast is gone in a few seconds.
  const [fileError, setFileError] = useState<string | null>(null)
  const errorId = useId()
  const inputRef = useRef<HTMLInputElement>(null)

  function refuse(message: string): false {
    setFileError(message)
    toast.error(message)
    return false
  }

  function validateAndSet(f: File): boolean {
    if (f.type !== 'application/pdf') return refuse(t('resume.onlyPdf'))
    if (f.size > 5 * 1024 * 1024) return refuse(t('resume.tooBig'))
    setFileError(null)
    setFile(f)
    return true
  }

  function handleDrop(e: React.DragEvent) {
    e.preventDefault()
    setDragging(false)
    const f = e.dataTransfer.files[0]
    if (f) validateAndSet(f)
  }

  function handleFileInput(e: React.ChangeEvent<HTMLInputElement>) {
    const f = e.target.files?.[0]
    if (f) validateAndSet(f)
  }

  async function handleUpload() {
    if (!file) return
    setUploading(true)
    try {
      const res = await candidateAPI.uploadResume(file)
      if (res.data.parse_error) {
        toast(t('resume.uploadedReview'), { icon: '⚠️' })
      } else {
        toast.success(t('resume.resumeAdded'))
      }
      onSuccess()
    } catch (err: unknown) {
      const detail = axios.isAxiosError(err) ? err.response?.data?.detail : undefined
      toast.error(typeof detail === 'string' ? detail : t('resume.uploadFailed'))
    } finally {
      setUploading(false)
    }
  }

  return (
    <div className="p-6">
      <LiveStatus message={uploading ? t('resume.uploading') : ''} />
      {!file ? (
        <label
          onDragOver={(e) => {
            e.preventDefault()
            setDragging(true)
          }}
          onDragLeave={() => setDragging(false)}
          onDrop={handleDrop}
          className={`block border-2 border-dashed rounded-lg p-10 text-center cursor-pointer transition-all motion-reduce:transition-none has-[:focus-visible]:outline has-[:focus-visible]:outline-2 has-[:focus-visible]:outline-offset-2 has-[:focus-visible]:outline-[#7CFFC4] ${
            dragging
              ? 'border-[#7CFFC4] bg-[#7CFFC4]/[0.04]'
              : 'border-white/[0.1] hover:border-white/[0.2]'
          }`}
        >
          <input
            ref={inputRef}
            type="file"
            accept="application/pdf"
            aria-invalid={fileError !== null}
            aria-describedby={fileError !== null ? errorId : undefined}
            onChange={handleFileInput}
            className="sr-only"
          />
          <Upload size={22} className="mx-auto mb-3 text-[#8996AD]" aria-hidden="true" />
          <div className="text-sm text-[#E7ECF3] mb-1">
            <Trans
              i18nKey="resume.dropPdf"
              components={{ browse: <span className="text-[#7CFFC4]" /> }}
            />
          </div>
          <div className="text-xs text-[#8996AD]">{t('resume.limits')}</div>
        </label>
      ) : (
        <FilePreview file={file} onClear={() => setFile(null)} />
      )}

      {fileError !== null && (
        <p id={errorId} className="mt-3 text-xs text-[#FF6B6B]">
          {fileError}
        </p>
      )}

      <div className="mt-5 flex items-center justify-between text-xs text-[#8996AD]">
        <InlineTip text={t('resume.scannedTip')} />
      </div>

      <div className="mt-6 flex justify-end gap-2">
        <button
          onClick={() => setFile(null)}
          disabled={!file || uploading}
          className={`text-xs text-[#8996AD] hover:text-[#E7ECF3] px-3 py-2 rounded disabled:opacity-40 disabled:cursor-not-allowed transition-colors ${TAP_TARGET} ${FOCUS_RING}`}
        >
          {t('resume.clear')}
        </button>
        <button
          onClick={handleUpload}
          disabled={!file || uploading}
          className={`bg-[#7CFFC4] text-[#0B1220] px-4 py-2 rounded text-sm font-medium hover:bg-[#5DE9A8] disabled:opacity-40 disabled:cursor-not-allowed transition-colors flex items-center gap-2 ${TAP_TARGET} ${FOCUS_RING}`}
        >
          {uploading ? (
            <>
              <Loader2 size={14} className={SPIN} aria-hidden="true" />
              {t('resume.uploading')}
            </>
          ) : (
            t('resume.addToWorkspace')
          )}
        </button>
      </div>
    </div>
  )
}

function FilePreview({ file, onClear }: { file: File; onClear: () => void }) {
  const t = useT()
  return (
    <div className="border border-white/[0.08] rounded-lg p-4 flex items-center gap-3">
      <div className="w-10 h-10 rounded bg-[#7CFFC4]/[0.08] text-[#7CFFC4] flex items-center justify-center shrink-0">
        <FileText size={18} aria-hidden="true" />
      </div>
      <div className="min-w-0 flex-1">
        <div className="text-sm text-[#E7ECF3] break-words">{file.name}</div>
        <div className="text-xs text-[#8996AD]">
          {formatFileSize(file.size)}
        </div>
      </div>
      <button
        onClick={onClear}
        className={`text-[#8996AD] hover:text-[#E7ECF3] flex items-center justify-center rounded transition-colors ${TAP_TARGET} ${FOCUS_RING}`}
        aria-label={t('resume.removeFile')}
      >
        <X size={16} aria-hidden="true" />
      </button>
    </div>
  )
}

// ═════════════════════════════════════════════════════════════
// JD composer (paste text)
// ═════════════════════════════════════════════════════════════

function JDComposer({ onSuccess }: { onSuccess: () => void }) {
  const t = useT()
  const [title, setTitle] = useState('')
  const [text, setText] = useState('')
  const [submitting, setSubmitting] = useState(false)
  const titleId = useId()
  const textId = useId()

  const textOK = text.trim().length >= MIN_JD_CHARS
  const titleOK = title.trim().length >= 1
  const canSubmit = textOK && titleOK && !submitting

  async function handleSubmit() {
    if (!canSubmit) return
    setSubmitting(true)
    try {
      const res = await candidateAPI.createJD({
        title: title.trim(),
        raw_text: text.trim(),
      })
      if (res.data.parse_error) {
        toast(t('resume.addedReview'), { icon: '⚠️' })
      } else {
        toast.success(t('resume.roleAdded'))
      }
      onSuccess()
    } catch (err: unknown) {
      const detail = axios.isAxiosError(err) ? err.response?.data?.detail : undefined
      toast.error(typeof detail === 'string' ? detail : t('resume.roleSaveFailed'))
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <div className="p-6">
      <LiveStatus message={submitting ? t('resume.analyzing') : ''} />
      <div className="space-y-4">
        <Field id={titleId} label={t('resume.titleLabel')} hint={t('resume.titleHint')}>
          <input
            id={titleId}
            aria-describedby={`${titleId}-hint`}
            type="text"
            value={title}
            onChange={(e) => setTitle(e.target.value)}
            placeholder={t('resume.titlePlaceholder')}
            className={`w-full bg-[#0B1220] border border-[#66728A] rounded px-3 py-2 text-sm text-[#E7ECF3] placeholder-[#8996AD] focus:outline-none focus:border-[#7CFFC4]/50 transition-colors ${FOCUS_RING}`}
          />
        </Field>

        <Field
          id={textId}
          label={t('resume.jdLabel')}
          hint={
            textOK
              ? t('resume.chars', { n: text.trim().length })
              : t('resume.charsMinimum', { n: text.trim().length, min: MIN_JD_CHARS })
          }
        >
          <textarea
            id={textId}
            aria-describedby={`${textId}-hint`}
            value={text}
            onChange={(e) => setText(e.target.value)}
            placeholder={t('resume.jdPlaceholder')}
            rows={9}
            className={`w-full bg-[#0B1220] border border-[#66728A] rounded px-3 py-2 text-sm text-[#E7ECF3] placeholder-[#8996AD] focus:outline-none focus:border-[#7CFFC4]/50 transition-colors resize-none ${FOCUS_RING}`}
          />
        </Field>
      </div>

      <div className="mt-6 flex justify-end gap-2">
        <button
          onClick={() => {
            setTitle('')
            setText('')
          }}
          disabled={submitting || (!title && !text)}
          className={`text-xs text-[#8996AD] hover:text-[#E7ECF3] px-3 py-2 rounded disabled:opacity-40 disabled:cursor-not-allowed transition-colors ${TAP_TARGET} ${FOCUS_RING}`}
        >
          {t('resume.clear')}
        </button>
        <button
          onClick={handleSubmit}
          disabled={!canSubmit}
          className={`bg-[#7CFFC4] text-[#0B1220] px-4 py-2 rounded text-sm font-medium hover:bg-[#5DE9A8] disabled:opacity-40 disabled:cursor-not-allowed transition-colors flex items-center gap-2 ${TAP_TARGET} ${FOCUS_RING}`}
        >
          {submitting ? (
            <>
              <Loader2 size={14} className={SPIN} aria-hidden="true" />
              {t('resume.analyzing')}
            </>
          ) : (
            t('resume.addToWorkspace')
          )}
        </button>
      </div>
    </div>
  )
}

function Field({
  id,
  label,
  hint,
  children,
}: {
  id: string
  label: string
  hint?: string
  children: React.ReactNode
}) {
  return (
    <div>
      <div className="flex items-baseline justify-between mb-1.5">
        <label htmlFor={id} className="text-[0.6875rem] tracking-[0.2em] uppercase text-[#8996AD]">
          {label}
        </label>
        {hint && (
          <span id={`${id}-hint`} className="text-[0.6875rem] text-[#8996AD]">
            {hint}
          </span>
        )}
      </div>
      {children}
    </div>
  )
}

function InlineTip({ text }: { text: string }) {
  return (
    <div className="flex items-center gap-1.5 text-[#8996AD]">
      <AlertCircle size={12} aria-hidden="true" />
      <span>{text}</span>
    </div>
  )
}

// ═════════════════════════════════════════════════════════════
// Helpers
// ═════════════════════════════════════════════════════════════

function formatFileSize(bytes: number): string {
  if (bytes < 1024) return t('resume.sizeBytes', { n: bytes })
  if (bytes < 1024 * 1024) return t('resume.sizeKb', { n: formatDecimal(bytes / 1024, 1) })
  return t('resume.sizeMb', { n: formatDecimal(bytes / (1024 * 1024), 1) })
}