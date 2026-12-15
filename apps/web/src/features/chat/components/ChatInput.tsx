import { useRef, useCallback } from 'react'
import { ArrowUp } from 'lucide-react'

interface ChatInputProps {
  onSend: (text: string) => void
  isSending: boolean
  /** Sending isn't possible right now (e.g. the conversation's history is loading). */
  disabled?: boolean
  /** Typing makes no sense now (e.g. today's questions are used up): says why. */
  lockedReason?: string | null
  /** For focusing the textarea from outside. */
  inputRef?: React.RefObject<HTMLTextAreaElement>
  /** Shown under the input (disclaimer, remaining questions). */
  children?: React.ReactNode
}

export function ChatInput({
  onSend,
  isSending,
  disabled = false,
  lockedReason = null,
  inputRef,
  children,
}: ChatInputProps) {
  const ownRef = useRef<HTMLTextAreaElement>(null)
  const textareaRef = inputRef ?? ownRef
  const blocked = isSending || disabled || !!lockedReason

  const resetHeight = useCallback(() => {
    if (textareaRef.current) {
      textareaRef.current.style.height = 'auto'
    }
  }, [textareaRef])

  const handleInput = useCallback(() => {
    const el = textareaRef.current
    if (!el) return
    el.style.height = 'auto'
    el.style.height = `${el.scrollHeight}px`
  }, [textareaRef])

  const handleSend = useCallback(() => {
    const el = textareaRef.current
    if (!el) return
    const text = el.value.trim()
    if (!text || blocked) return
    onSend(text)
    el.value = ''
    resetHeight()
  }, [textareaRef, onSend, blocked, resetHeight])

  const handleKeyDown = useCallback(
    (e: React.KeyboardEvent<HTMLTextAreaElement>) => {
      if (e.key === 'Enter' && !e.shiftKey) {
        e.preventDefault()
        handleSend()
      }
    },
    [handleSend],
  )

  return (
    <div className="border-t border-line px-4 py-3">
      <div className="flex items-end gap-2 max-w-3xl mx-auto">
        <textarea
          ref={textareaRef}
          onInput={handleInput}
          onKeyDown={handleKeyDown}
          disabled={isSending || !!lockedReason}
          placeholder={lockedReason ?? (isSending ? 'Thinking...' : 'Ask about exercise science...')}
          aria-label="Message"
          rows={1}
          className="flex-1 bg-surface border border-line rounded-xl px-4 py-3 text-fg placeholder-fg-3 resize-none max-h-[200px] overflow-y-auto focus:outline-none focus:border-accent transition-colors disabled:opacity-50"
        />
        <button
          type="button"
          onClick={handleSend}
          disabled={blocked}
          aria-label="Send"
          className="flex-shrink-0 w-10 h-10 rounded-full bg-accent hover:bg-accent-hover disabled:bg-raised-2 disabled:opacity-50 flex items-center justify-center text-white transition-colors"
        >
          <ArrowUp className="w-5 h-5" aria-hidden="true" />
        </button>
      </div>
      {children}
    </div>
  )
}
