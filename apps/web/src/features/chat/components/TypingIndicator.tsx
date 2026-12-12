import type { Citation, StreamStage } from '../types'

interface TypingIndicatorProps {
  /** Progress reported by the server before the first text arrives. */
  stage?: StreamStage | null
  /** Sources already chosen for this reply (sent before the answer is written). */
  citations?: Citation[]
}

const MAX_LISTED = 4

/** One entry per paper: several passages often come from the same study. */
function uniquePapers(citations: Citation[]): Citation[] {
  const seen = new Set<string>()
  return citations.filter((c) => {
    const key = `${c.title}|${c.year}`
    if (seen.has(key)) return false
    seen.add(key)
    return true
  })
}

export function TypingIndicator({ stage = null, citations = [] }: TypingIndicatorProps) {
  const papers = uniquePapers(citations)
  const label =
    stage === 'writing'
      ? papers.length > 0
        ? `Found ${papers.length} ${papers.length === 1 ? 'study' : 'studies'} — reading them and writing your answer…`
        : 'Writing your answer…'
      : stage === 'searching'
        ? 'Searching the research library…'
        : null

  return (
    <div className="flex items-start gap-3 px-4 py-3" role="status" aria-live="polite">
      <div className="bg-gray-800/50 rounded-2xl rounded-tl-sm px-4 py-3 max-w-[85%] min-w-0">
        <div className="flex items-center gap-3">
          <div className="flex items-center gap-1.5" aria-hidden="true">
            {[0, 1, 2].map((i) => (
              <span
                key={i}
                className="w-2 h-2 bg-gray-400 rounded-full animate-bounce"
                style={{ animationDelay: `${i * 150}ms` }}
              />
            ))}
          </div>
          {label && <span className="text-sm text-gray-300">{label}</span>}
        </div>

        {stage === 'writing' && papers.length > 0 && (
          // line-clamp, not truncate: nowrap text would widen the whole chat column
          <ul className="mt-2 space-y-1 text-xs text-gray-400">
            {papers.slice(0, MAX_LISTED).map((p) => (
              <li key={p.chunk_id} className="line-clamp-1 break-words">
                {p.authors.split(',')[0]} ({p.year}) — {p.title}
              </li>
            ))}
            {papers.length > MAX_LISTED && <li>+ {papers.length - MAX_LISTED} more</li>}
          </ul>
        )}
      </div>
    </div>
  )
}
