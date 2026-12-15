import { Info } from 'lucide-react'
import type { ChatError, ChatUsage } from '../types'

interface LimitNoticeProps {
  /** A limit error from the last send (its text comes from the API), or null. */
  error: ChatError | null
  usage: ChatUsage | null
}

function resetTime(resetsAt: string | null) {
  if (!resetsAt) return null
  const at = new Date(resetsAt)
  return Number.isNaN(at.getTime())
    ? null
    : at.toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' })
}

/** What the visitor can't do now and when that changes. An expected state, not a failure. */
function noticeText({ error, usage }: LimitNoticeProps): string | null {
  if (error) return error.detail
  if (!usage || usage.limit === null || usage.remaining !== 0) return null
  const at = resetTime(usage.resets_at)
  const when = at ? ` at ${at}` : ' at midnight UTC'
  // remaining is 0 before the account's own count is used up: the demo-wide limit.
  return usage.used >= usage.limit
    ? `You've used today's ${usage.limit} questions. They reset${when}.`
    : `The demo has reached its daily question limit. It resets${when}.`
}

/** Renders nothing unless a limit applies. */
export function LimitNotice(props: LimitNoticeProps) {
  const text = noticeText(props)
  if (!text) return null
  return (
    <div role="status" className="flex items-start gap-3 px-4 py-3 border-b border-line bg-surface">
      <Info className="mt-0.5 h-4 w-4 flex-shrink-0 text-fg-3" aria-hidden="true" />
      <p className="text-sm text-fg-2">{text}</p>
    </div>
  )
}
