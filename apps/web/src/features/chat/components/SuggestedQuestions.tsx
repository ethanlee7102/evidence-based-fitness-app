import { Flame } from 'lucide-react'
import { SUGGESTED_QUESTIONS } from '../types'

interface SuggestedQuestionsProps {
  onSelect: (question: string) => void
}

export function SuggestedQuestions({ onSelect }: SuggestedQuestionsProps) {
  return (
    <div className="flex flex-col items-center justify-center h-full px-4">
      <div className="flex items-center gap-2 mb-2">
        <Flame className="w-8 h-8 text-accent-text" />
        <h2 className="text-2xl font-medium text-fg">Ask about exercise science</h2>
      </div>
      <p className="text-fg-2 mb-8 text-center">
        Get research-backed answers with cited sources
      </p>
      <div className="grid grid-cols-1 md:grid-cols-2 gap-3 w-full max-w-2xl">
        {SUGGESTED_QUESTIONS.map((question) => (
          <button
            key={question}
            onClick={() => onSelect(question)}
            className="text-left bg-surface hover:bg-raised border border-line hover:border-line-strong rounded-xl px-4 py-3 text-sm text-fg-2 hover:text-fg transition-colors"
          >
            {question}
          </button>
        ))}
      </div>
    </div>
  )
}
