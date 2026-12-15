import { useEffect, useRef, useState } from 'react'
import { useParams } from 'react-router-dom'
import { PanelLeft, X } from 'lucide-react'
import { useIsGuest } from '../../auth/hooks'
import { useMediaQuery } from '../../../shared/hooks'
import { isLimitError, useChat } from '../hooks/useChat'
import { ChatMessageList } from '../components/ChatMessageList'
import { ChatInput } from '../components/ChatInput'
import { ChatFooter } from '../components/ChatFooter'
import { LimitNotice } from '../components/LimitNotice'
import { SessionDrawer, SessionSidebar } from '../components/SessionSidebar'

const WIDE = '(min-width: 1024px)'

export function ChatScreen() {
  const activeSessionId = useParams().sessionId ?? null
  const {
    sessions,
    sessionsLoading,
    activeSession,
    messages,
    streamingMessage,
    awaitingAnswer,
    answerMissing,
    isLoading,
    notFound,
    historyError,
    reloadHistory,
    isSending,
    error,
    canRetry,
    canSend,
    usage,
    selectSession,
    startNewChat,
    sendMessage,
    deleteSession,
    retry,
    askAgain,
    clearError,
  } = useChat(activeSessionId)
  const isGuest = useIsGuest()

  // From lg up the list sits inline beside the chat (open by default); below lg it is
  // a modal drawer that starts closed and closes after a pick. Separate state, so
  // resizing never carries one into the other.
  const isWide = useMediaQuery(WIDE)
  const [inlineOpen, setInlineOpen] = useState(true)
  const [drawerOpen, setDrawerOpen] = useState(false)
  const inputRef = useRef<HTMLTextAreaElement>(null)

  // Widened past lg with the drawer open: it unmounts (the inline list takes over),
  // and the button focus would return to is hidden at this width.
  useEffect(() => {
    if (isWide && drawerOpen) {
      setDrawerOpen(false)
      inputRef.current?.focus()
    }
  }, [isWide, drawerOpen])

  const listProps = {
    sessions,
    loading: sessionsLoading,
    activeSessionId,
    onNewChat: () => {
      startNewChat()
      setDrawerOpen(false)
    },
    onSelectSession: (id: string) => {
      selectSession(id)
      setDrawerOpen(false)
    },
    onDeleteSession: deleteSession,
  }

  // A guest's example chat, offered on a new chat's empty screen while it exists.
  const example = isGuest ? sessions.find((s) => s.is_example) : undefined
  const limitError = isLimitError(error) ? error : null
  const outOfQuestions = usage?.limit != null && usage.remaining === 0

  // Fills the viewport above the phone tab bar; the negative margin cancels
  // DashboardLayout's padding (p-4 / md:p-6).
  return (
    <div className="flex h-[calc(100dvh-var(--mobile-nav-h))] -m-4 md:-m-6">
      {isWide && inlineOpen && (
        <SessionSidebar {...listProps} onClose={() => setInlineOpen(false)} />
      )}
      {!isWide && drawerOpen && (
        <SessionDrawer {...listProps} onClose={() => setDrawerOpen(false)} />
      )}

      <div className="flex-1 flex flex-col min-w-0">
        {/* Header */}
        <div className="flex items-center gap-3 px-4 py-3 border-b border-line">
          {(!isWide || !inlineOpen) && (
            <button
              type="button"
              onClick={() => (isWide ? setInlineOpen(true) : setDrawerOpen(true))}
              className="p-2 -m-2 text-fg-2 hover:text-fg transition-colors"
              aria-label="Show conversations"
              aria-haspopup={isWide ? undefined : 'dialog'}
            >
              <PanelLeft className="w-5 h-5" aria-hidden="true" />
            </button>
          )}
          <h1 className="text-sm font-medium text-fg-2 truncate">
            {activeSession?.title || 'New Chat'}
          </h1>
        </div>

        {/* A real failure: red, with Retry when trying again can help */}
        {error && !limitError && (
          <div role="alert" className="flex items-center gap-3 px-4 py-2 bg-negative/10 border-b border-negative/20">
            <p className="flex-1 text-sm text-negative">{error.detail}</p>
            <div className="flex items-center gap-2">
              {canRetry && (
                <button
                  type="button"
                  onClick={retry}
                  className="text-xs text-negative hover:text-fg bg-negative/20 hover:bg-negative/30 px-3 py-1 rounded-md transition-colors"
                >
                  Retry
                </button>
              )}
              <button
                type="button"
                onClick={clearError}
                aria-label="Dismiss error"
                className="p-1.5 -m-1.5 text-negative hover:text-fg"
              >
                <X className="w-4 h-4" aria-hidden="true" />
              </button>
            </div>
          </div>
        )}
        {/* A limit: calm, and says when it lifts */}
        <LimitNotice error={limitError} usage={usage} />

        {notFound || historyError ? (
          <div className="flex-1 flex flex-col items-center justify-center gap-4 px-4 text-center">
            <p className="text-sm text-fg-2">
              {notFound
                ? "This conversation isn't available. It may have been deleted."
                : "Couldn't load this conversation."}
            </p>
            <button
              type="button"
              onClick={notFound ? startNewChat : () => void reloadHistory()}
              className="rounded-lg bg-raised px-4 py-2 text-sm font-medium text-fg hover:bg-raised-2 transition-colors"
            >
              {notFound ? 'Start a new chat' : 'Try again'}
            </button>
          </div>
        ) : isLoading ? (
          <div className="flex-1 flex items-center justify-center">
            <div className="w-6 h-6 border-2 border-accent border-t-transparent rounded-full animate-spin" />
          </div>
        ) : (
          <ChatMessageList
            messages={messages}
            streamingMessage={streamingMessage}
            awaitingAnswer={awaitingAnswer}
            onAskAgain={answerMissing && canSend ? askAgain : null}
            isSending={isSending}
            onSelectQuestion={sendMessage}
            onOpenExample={example ? () => selectSession(example.id) : null}
            questionsDisabled={!canSend}
          />
        )}

        <ChatInput
          onSend={sendMessage}
          isSending={isSending}
          disabled={!canSend}
          lockedReason={outOfQuestions ? "Today's questions are used up" : null}
          inputRef={inputRef}
        >
          <ChatFooter usage={usage} />
        </ChatInput>
      </div>
    </div>
  )
}
