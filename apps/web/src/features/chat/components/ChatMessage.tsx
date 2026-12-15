import { useRef, useMemo, useCallback, useEffect, useId, useState } from 'react'
import { ChevronDown } from 'lucide-react'
import ReactMarkdown from 'react-markdown'
import remarkGfm from 'remark-gfm'
import type { Components } from 'react-markdown'
import { CitationCard, groupCitations, normalizeCiteKey } from './CitationCard'
import type { Citation } from '../types'

interface ChatMessageProps {
  role: 'user' | 'assistant'
  /** Summary shown on top; `content` (the details) is then folded under "Show the research". */
  bottomLine?: string | null
  content: string
  citations?: Citation[] | null
  grounded?: boolean
  isStreaming?: boolean
}

/**
 * Pre-process markdown to turn citation patterns into cite:// links.
 * Handles:
 *   [Author et al., 2020, p. 14]
 *   [Author & Author, 2020]
 *   [Carroll et al., 2018, cited in Thompson et al., 2020, p. 14]
 *
 * Avoids matching existing markdown links [text](url) via negative lookahead.
 */
function processCitations(content: string): string {
  return content.replace(
    /\[([^[\]]+?,\s*(\d{4})[^[\]]*)\](?!\()/g,
    (_match, fullCitation: string, year: string) => {
      // "cited in" pattern — link to the paper we actually have
      const citedInMatch = fullCitation.match(/cited\s+in\s+(.+?),\s*(\d{4})/i)

      let targetAuthors: string
      let targetYear: string

      if (citedInMatch) {
        targetAuthors = citedInMatch[1].trim()
        targetYear = citedInMatch[2]
      } else {
        const authorsMatch = fullCitation.match(/^(.+?),\s*\d{4}/)
        targetAuthors = authorsMatch ? authorsMatch[1].trim() : ''
        targetYear = year
      }

      const key = normalizeCiteKey(targetAuthors, targetYear)
      return `[${fullCitation}](#cite::${encodeURIComponent(key)})`
    },
  )
}

function highlightCard(card: Element) {
  card.classList.add('ring-2', 'ring-accent/70')
  setTimeout(() => card.classList.remove('ring-2', 'ring-accent/70'), 1500)
}

export function ChatMessage({ role, bottomLine, content, citations, grounded, isStreaming }: ChatMessageProps) {
  const isUser = role === 'user'
  const citationsRef = useRef<HTMLDivElement>(null)
  const [showDetails, setShowDetails] = useState(false)
  const detailsId = useId()
  const [showSources, setShowSources] = useState(false)
  const sourcesId = useId()
  // The card an inline citation asked for. An object, so clicking the same citation
  // twice scrolls again.
  const [citeTarget, setCiteTarget] = useState<{ key: string } | null>(null)

  // Opening the folded sources list first, then scrolling once it has rendered.
  const handleCiteClick = useCallback((key: string) => {
    setShowSources(true)
    setCiteTarget({ key })
  }, [])

  useEffect(() => {
    if (!citeTarget) return
    const card = citationsRef.current?.querySelector(`[data-cite-key="${citeTarget.key}"]`)
    if (card) {
      card.scrollIntoView({ behavior: 'smooth', block: 'center' })
      highlightCard(card)
    }
  }, [citeTarget])

  const groupedCitations = useMemo(() => (citations ? groupCitations(citations) : []), [citations])

  const markdownComponents = useMemo<Components>(
    () => ({
      p: ({ children }) => <p className="mb-3 last:mb-0">{children}</p>,
      ul: ({ children }) => <ul className="list-disc list-inside mb-3 space-y-1">{children}</ul>,
      ol: ({ children }) => <ol className="list-decimal list-inside mb-3 space-y-1">{children}</ol>,
      li: ({ children }) => <li className="text-fg">{children}</li>,
      strong: ({ children }) => <strong className="font-semibold text-fg">{children}</strong>,
      code: ({ children, className }) => {
        const isBlock = className?.includes('language-')
        if (isBlock) {
          return (
            <code className={`${className} block bg-sunken rounded-lg p-3 text-sm overflow-x-auto mb-3`}>
              {children}
            </code>
          )
        }
        return (
          <code className="bg-raised text-accent-text px-1.5 py-0.5 rounded-md text-sm">
            {children}
          </code>
        )
      },
      pre: ({ children }) => <pre className="mb-3">{children}</pre>,
      a: ({ href, children }) => {
        if (href?.startsWith('#cite::')) {
          const key = decodeURIComponent(href.slice(7))
          return (
            <button
              type="button"
              onClick={() => handleCiteClick(key)}
              className="text-accent-text hover:text-accent-text-hover font-medium cursor-pointer transition-colors"
            >
              [{children}]
            </button>
          )
        }
        return (
          <a
            href={href}
            target="_blank"
            rel="noopener noreferrer"
            className="text-accent-text hover:text-accent-text-hover underline transition-colors"
          >
            {children}
          </a>
        )
      },
      h1: ({ children }) => <h1 className="text-xl font-medium text-fg mb-2 mt-4 first:mt-0">{children}</h1>,
      h2: ({ children }) => <h2 className="text-lg font-medium text-fg mb-2 mt-3 first:mt-0">{children}</h2>,
      h3: ({ children }) => <h3 className="text-base font-semibold text-fg mb-1 mt-3 first:mt-0">{children}</h3>,
      blockquote: ({ children }) => (
        <blockquote className="border-l-2 border-line-strong pl-3 italic text-fg-2 mb-3">{children}</blockquote>
      ),
    }),
    [handleCiteClick],
  )

  const processedContent = useMemo(() => processCitations(content), [content])
  const processedBottomLine = useMemo(
    () => (bottomLine ? processCitations(bottomLine) : ''),
    [bottomLine],
  )
  const cursor = <span className="inline-block w-2 h-4 bg-accent ml-0.5 animate-pulse" />

  return (
    <div className={`flex ${isUser ? 'justify-end' : 'justify-start'} px-4 py-2`}>
      <div className={`max-w-[85%] md:max-w-[75%] ${isUser ? '' : 'w-full'}`}>
        <div
          className={`rounded-2xl px-4 py-3 ${
            isUser
              ? 'bg-accent/20 text-fg rounded-tr-sm'
              : 'bg-surface text-fg rounded-tl-sm'
          }`}
        >
          {isUser ? (
            <p className="whitespace-pre-wrap">{content}</p>
          ) : bottomLine ? (
            <div className="prose-invert max-w-none text-sm leading-relaxed">
              <div className="border-l-2 border-accent pl-3">
                <p className="text-sm font-medium text-accent-text mb-1">
                  Bottom line
                </p>
                <ReactMarkdown remarkPlugins={[remarkGfm]} components={markdownComponents}>
                  {processedBottomLine}
                </ReactMarkdown>
              </div>
              {(content || isStreaming) && (
                <div className="mt-3 flex items-center gap-1.5 text-xs">
                  <button
                    type="button"
                    onClick={() => setShowDetails((v) => !v)}
                    aria-expanded={showDetails}
                    aria-controls={detailsId}
                    className="flex items-center gap-1 font-medium text-fg-2 hover:text-fg transition-colors"
                  >
                    <ChevronDown
                      className={`h-4 w-4 transition-transform ${showDetails ? 'rotate-180' : ''}`}
                    />
                    {showDetails ? 'Hide the research' : 'Show the research'}
                  </button>
                  {isStreaming && !showDetails && (
                    <span className="text-fg-3" aria-live="polite">· still writing…</span>
                  )}
                </div>
              )}
              <div
                id={detailsId}
                hidden={!showDetails}
                className="mt-3 pt-3 border-t border-line"
              >
                <ReactMarkdown remarkPlugins={[remarkGfm]} components={markdownComponents}>
                  {processedContent}
                </ReactMarkdown>
                {isStreaming && cursor}
              </div>
            </div>
          ) : (
            <div className="prose-invert max-w-none text-sm leading-relaxed">
              <ReactMarkdown remarkPlugins={[remarkGfm]} components={markdownComponents}>
                {processedContent}
              </ReactMarkdown>
              {isStreaming && cursor}
            </div>
          )}

          {grounded === false && !isUser && (
            <p className="text-warning text-xs mt-2 pt-2 border-t border-line">
              No relevant research found — this response is based on general knowledge.
            </p>
          )}
        </div>

        {groupedCitations.length > 0 && (
          <div className="mt-2 px-1">
            <button
              type="button"
              onClick={() => setShowSources((v) => !v)}
              aria-expanded={showSources}
              aria-controls={sourcesId}
              className="flex items-center gap-1 py-1 text-xs font-medium text-fg-2 hover:text-fg transition-colors"
            >
              <ChevronDown
                className={`h-4 w-4 transition-transform ${showSources ? 'rotate-180' : ''}`}
                aria-hidden="true"
              />
              Sources ({groupedCitations.length})
            </button>
            {/* `hidden` on a wrapper: a display utility on the same element would override it */}
            <div id={sourcesId} ref={citationsRef} hidden={!showSources}>
              <div className="mt-1.5 flex flex-wrap gap-2">
                {groupedCitations.map((g) => (
                  <CitationCard key={`${g.title}::${g.year}`} citation={g} />
                ))}
              </div>
            </div>
          </div>
        )}
      </div>
    </div>
  )
}
