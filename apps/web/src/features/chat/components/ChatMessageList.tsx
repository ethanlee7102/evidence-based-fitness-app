import { useRef, useEffect, useCallback } from 'react'
import { ChatMessage } from './ChatMessage'
import { TypingIndicator } from './TypingIndicator'
import { SuggestedQuestions } from './SuggestedQuestions'
import type { ChatMessageData, StreamingMessage } from '../types'

interface ChatMessageListProps {
  messages: ChatMessageData[]
  streamingMessage: StreamingMessage | null
  isSending: boolean
  onSelectQuestion: (question: string) => void
}

export function ChatMessageList({
  messages,
  streamingMessage,
  isSending,
  onSelectQuestion,
}: ChatMessageListProps) {
  const scrollContainerRef = useRef<HTMLDivElement>(null)
  const bottomRef = useRef<HTMLDivElement>(null)

  const isNearBottom = useCallback(() => {
    const el = scrollContainerRef.current
    if (!el) return true
    return el.scrollTop + el.clientHeight >= el.scrollHeight - 100
  }, [])

  // Auto-scroll on new content
  useEffect(() => {
    if (!isNearBottom()) return
    bottomRef.current?.scrollIntoView({
      behavior: streamingMessage?.isStreaming ? 'auto' : 'smooth',
    })
  }, [
    messages,
    streamingMessage?.content,
    streamingMessage?.bottomLine,
    streamingMessage?.isStreaming,
    isNearBottom,
  ])

  const isEmpty = messages.length === 0 && !streamingMessage && !isSending

  return (
    <div ref={scrollContainerRef} className="flex-1 overflow-y-auto">
      {isEmpty ? (
        <SuggestedQuestions onSelect={onSelectQuestion} />
      ) : (
        <div className="max-w-3xl mx-auto py-4">
          {/* One keyed list: the streaming answer keeps its key when it becomes a saved
              message, so its fold state survives the end of the stream. */}
          {[
            ...messages.map((msg) => (
              <ChatMessage
                key={msg.client_key ?? msg.id}
                role={msg.role}
                bottomLine={msg.bottom_line ?? null}
                content={msg.bottom_line ? (msg.details ?? '') : msg.content}
                citations={msg.citations}
              />
            )),
            ...(streamingMessage
              ? [
                  streamingMessage.content || streamingMessage.bottomLine ? (
                    <ChatMessage
                      key={streamingMessage.id}
                      role="assistant"
                      bottomLine={streamingMessage.bottomLine}
                      content={streamingMessage.content}
                      citations={
                        streamingMessage.citations.length > 0 ? streamingMessage.citations : null
                      }
                      grounded={streamingMessage.grounded}
                      isStreaming={streamingMessage.isStreaming}
                    />
                  ) : streamingMessage.isStreaming ? (
                    <TypingIndicator
                      key={`${streamingMessage.id}-typing`}
                      stage={streamingMessage.stage}
                      citations={streamingMessage.citations}
                    />
                  ) : null,
                ]
              : []),
          ]}

          <div ref={bottomRef} />
        </div>
      )}
    </div>
  )
}
