import { useEffect } from 'react'
import { ChevronLeft, Plus, Trash2 } from 'lucide-react'
import type { ChatSession } from '../types'

interface SessionSidebarProps {
  sessions: ChatSession[]
  activeSessionId: string | null
  isOpen: boolean
  onToggle: () => void
  onNewChat: () => void
  onSelectSession: (id: string) => void
  onDeleteSession: (id: string) => void
}

/**
 * Conversation list. From lg up it sits inline beside the chat; below lg it is
 * a slide-over drawer with a backdrop, so it never squeezes the chat column.
 */
export function SessionSidebar({
  sessions,
  activeSessionId,
  isOpen,
  onToggle,
  onNewChat,
  onSelectSession,
  onDeleteSession,
}: SessionSidebarProps) {
  // Escape closes the drawer (narrow screens only; inline it stays put).
  useEffect(() => {
    if (!isOpen) return
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape' && !window.matchMedia('(min-width: 1024px)').matches) onToggle()
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [isOpen, onToggle])

  if (!isOpen) return null

  return (
    <>
      <div className="lg:hidden fixed inset-0 z-50 bg-black/60" onClick={onToggle} aria-hidden="true" />
      <div className="fixed inset-y-0 left-0 z-50 w-72 max-w-[85vw] lg:static lg:z-auto lg:max-w-none flex-shrink-0 bg-gray-900 border-r border-gray-800 flex flex-col h-full">
        {/* Header */}
        <div className="flex items-center justify-between px-4 py-2 border-b border-gray-800">
          <button
            onClick={onNewChat}
            className="flex items-center gap-2 py-2 text-sm text-gray-300 hover:text-white transition-colors"
          >
            <Plus className="w-4 h-4" />
            New Chat
          </button>
          <button
            onClick={onToggle}
            className="p-2 -mr-2 text-gray-400 hover:text-white transition-colors"
            title="Collapse sidebar"
            aria-label="Collapse sidebar"
          >
            <ChevronLeft className="w-5 h-5" />
          </button>
        </div>

        {/* Session list */}
        <div className="flex-1 overflow-y-auto py-2">
          {sessions.length === 0 ? (
            <p className="text-gray-500 text-sm text-center py-4">No conversations yet</p>
          ) : (
            sessions.map((session) => {
              const isActive = session.id === activeSessionId
              return (
                <div
                  key={session.id}
                  className={`group flex items-center gap-2 pl-3 pr-1 py-1 mx-2 rounded-lg cursor-pointer transition-colors ${
                    isActive
                      ? 'bg-flame-600/20 text-flame-400'
                      : 'text-gray-300 hover:bg-gray-800/50 hover:text-white'
                  }`}
                  onClick={() => onSelectSession(session.id)}
                >
                  <span className="flex-1 py-1.5 text-sm truncate">
                    {session.title || 'New Chat'}
                  </span>
                  {/* Hover-to-reveal only where hover exists; always visible on touch. */}
                  <button
                    onClick={(e) => {
                      e.stopPropagation()
                      onDeleteSession(session.id)
                    }}
                    aria-label="Delete conversation"
                    className="p-2 text-gray-500 hover:text-red-400 transition-all flex-shrink-0 [@media(hover:hover)]:opacity-0 [@media(hover:hover)]:group-hover:opacity-100 focus-visible:opacity-100"
                  >
                    <Trash2 className="w-3.5 h-3.5" />
                  </button>
                </div>
              )
            })
          )}
        </div>
      </div>
    </>
  )
}
