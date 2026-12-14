import { useCallback, useEffect, useState } from 'react'
import { ChevronRight, X } from 'lucide-react'
import { useChat } from '../hooks/useChat'
import { ChatMessageList } from '../components/ChatMessageList'
import { ChatInput } from '../components/ChatInput'
import { SessionSidebar } from '../components/SessionSidebar'

export function ChatScreen() {
  const {
    sessions,
    activeSessionId,
    messages,
    streamingMessage,
    isLoading,
    isSending,
    error,
    lastFailedMessage,
    selectSession,
    startNewChat,
    sendMessage,
    deleteSession,
    retry,
    clearError,
  } = useChat()

  // Inline sidebar from lg up (open by default); below lg it is a drawer that
  // starts closed and closes itself after a pick.
  const isWide = () => window.matchMedia('(min-width: 1024px)').matches
  const [sidebarOpen, setSidebarOpen] = useState(isWide)
  const toggleSidebar = useCallback(() => setSidebarOpen((prev) => !prev), [])
  useEffect(() => {
    const mq = window.matchMedia('(min-width: 1024px)')
    const onChange = (e: MediaQueryListEvent) => setSidebarOpen(e.matches)
    mq.addEventListener('change', onChange)
    return () => mq.removeEventListener('change', onChange)
  }, [])
  const closeIfDrawer = () => {
    if (!isWide()) setSidebarOpen(false)
  }

  // Fills the viewport above the phone tab bar; the negative margin cancels
  // DashboardLayout's padding (p-4 / md:p-6).
  return (
    <div className="flex h-[calc(100dvh-var(--mobile-nav-h))] -m-4 md:-m-6">
      <SessionSidebar
        sessions={sessions}
        activeSessionId={activeSessionId}
        isOpen={sidebarOpen}
        onToggle={toggleSidebar}
        onNewChat={() => {
          startNewChat()
          closeIfDrawer()
        }}
        onSelectSession={(id) => {
          selectSession(id)
          closeIfDrawer()
        }}
        onDeleteSession={deleteSession}
      />

      <div className="flex-1 flex flex-col min-w-0">
        {/* Header */}
        <div className="flex items-center gap-3 px-4 py-3 border-b border-line">
          {!sidebarOpen && (
            <button
              onClick={() => setSidebarOpen(true)}
              className="p-2 -m-2 text-fg-2 hover:text-fg transition-colors"
              title="Expand sidebar"
              aria-label="Show conversations"
            >
              <ChevronRight className="w-5 h-5" />
            </button>
          )}
          <h1 className="text-sm font-medium text-fg-2 truncate">
            {activeSessionId
              ? sessions.find((s) => s.id === activeSessionId)?.title || 'New Chat'
              : 'New Chat'}
          </h1>
        </div>

        {/* Error banner */}
        {error && (
          <div className="flex items-center gap-3 px-4 py-2 bg-negative/10 border-b border-negative/20">
            <p className="flex-1 text-sm text-negative">{error.detail}</p>
            <div className="flex items-center gap-2">
              {lastFailedMessage && error.retryable && (
                <button
                  onClick={retry}
                  className="text-xs text-negative hover:text-fg bg-negative/20 hover:bg-negative/30 px-3 py-1 rounded-md transition-colors"
                >
                  Retry
                </button>
              )}
              <button onClick={clearError} aria-label="Dismiss error" className="p-1.5 -m-1.5 text-negative hover:text-fg">
                <X className="w-4 h-4" />
              </button>
            </div>
          </div>
        )}

        {/* Loading overlay for session switch */}
        {isLoading ? (
          <div className="flex-1 flex items-center justify-center">
            <div className="w-6 h-6 border-2 border-accent border-t-transparent rounded-full animate-spin" />
          </div>
        ) : (
          <ChatMessageList
            messages={messages}
            streamingMessage={streamingMessage}
            isSending={isSending}
            onSelectQuestion={sendMessage}
          />
        )}

        <ChatInput onSend={sendMessage} isSending={isSending} />
      </div>
    </div>
  )
}
