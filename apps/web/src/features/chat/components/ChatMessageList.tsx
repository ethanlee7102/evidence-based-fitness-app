import { useRef, useEffect } from 'react'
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

  // Whether the reader is at the bottom, as of their last scroll. Measured on scroll, not
  // after new content renders: a bottom-line paragraph arrives in one piece and can grow
  // the page by more than the threshold, which would otherwise stop the auto-scroll.
  const stickToBottomRef = useRef(true)
  const handleScroll = () => {
    const el = scrollContainerRef.current
    if (!el) return
    stickToBottomRef.current = el.scrollTop + el.clientHeight >= el.scrollHeight - 100
  }

  // The user just sent a message: always show it, even if they had scrolled up to read
  // an earlier answer. Keyed on the last message so it fires once per new user message.
  const lastMessage = messages[messages.length - 1]
  const lastUserMessageKey =
    lastMessage?.role === 'user' ? (lastMessage.client_key ?? lastMessage.id) : null
  useEffect(() => {
    if (!lastUserMessageKey) return
    // Instant, not smooth: a smooth scroll's intermediate scroll events would read as
    // "not at the bottom" and switch off following the answer as it streams in.
    stickToBottomRef.current = true
    bottomRef.current?.scrollIntoView({ behavior: 'auto' })
  }, [lastUserMessageKey])

  // Auto-scroll on new content, only while the reader is already at the bottom
  useEffect(() => {
    if (!stickToBottomRef.current) return
    bottomRef.current?.scrollIntoView({
      behavior: streamingMessage?.isStreaming ? 'auto' : 'smooth',
    })
  }, [
    messages,
    streamingMessage?.content,
    streamingMessage?.bottomLine,
    streamingMessage?.isStreaming,
  ])

  const isEmpty = messages.length === 0 && !streamingMessage && !isSending

  return (
    <div ref={scrollContainerRef} onScroll={handleScroll} className="flex-1 overflow-y-auto">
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
