import { SUGGESTED_QUESTIONS } from '../types'

/** Shown on phones; the rest appear from md up, where they fit without scrolling. */
const PHONE_COUNT = 4

interface SuggestedQuestionsProps {
  onSelect: (question: string) => void
  /** A guest who still has the example chat: offer it (null: no hint). */
  onOpenExample?: (() => void) | null
  /** Asking isn't possible now (e.g. today's questions are used up). */
  disabled?: boolean
}

export function SuggestedQuestions({ onSelect, onOpenExample, disabled = false }: SuggestedQuestionsProps) {
  return (
    <div className="flex flex-col items-center justify-center min-h-full px-4 py-8">
      <h2 className="text-2xl font-medium text-fg text-center">Ask about exercise science</h2>
      <p className="mt-2 text-fg-2 text-center">Research-backed answers with cited sources</p>
      {onOpenExample && (
        <p className="mt-4 max-w-md text-sm text-fg-2 text-center">
          Pick a question below or ask your own. Want to see a finished answer first?{' '}
          <button
            type="button"
            onClick={onOpenExample}
            className="font-medium text-accent-text hover:text-accent-text-hover underline underline-offset-2 transition-colors"
          >
            Open the example chat
          </button>
        </p>
      )}
      <div className="mt-8 grid grid-cols-1 md:grid-cols-2 gap-3 w-full max-w-2xl">
        {SUGGESTED_QUESTIONS.map((question, i) => (
          <button
            key={question}
            onClick={() => onSelect(question)}
            disabled={disabled}
            className={`text-left disabled:opacity-50 disabled:pointer-events-none bg-surface hover:bg-raised border border-line hover:border-line-strong rounded-xl px-4 py-3 text-sm text-fg-2 hover:text-fg transition-colors ${
              i >= PHONE_COUNT ? 'hidden md:block' : ''
            }`}
          >
            {question}
          </button>
        ))}
      </div>
    </div>
  )
}
