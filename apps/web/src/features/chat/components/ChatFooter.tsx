import type { ChatUsage } from '../types'

/** At or below this many questions left, the count is tinted as a heads-up. */
const LOW = 2

/** One quiet line under the input: the disclaimer and today's remaining questions. */
export function ChatFooter({ usage }: { usage: ChatUsage | null }) {
  // No count for the owner account (no limit) or once none are left (the notice
  // above says why, which also covers the demo-wide limit).
  const remaining = usage?.limit != null ? (usage.remaining ?? 0) : 0
  return (
    <div className="max-w-3xl mx-auto mt-2 flex items-baseline justify-between gap-3 px-1 text-xs text-fg-3">
      <p>Research summaries, not medical advice.</p>
      {remaining > 0 && (
        <p className={remaining <= LOW ? 'text-warning' : undefined}>
          {remaining} of {usage?.limit} questions left today
        </p>
      )}
    </div>
  )
}
