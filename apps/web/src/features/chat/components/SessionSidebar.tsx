import { useId } from 'react'
import { Link } from 'react-router-dom'
import { ChevronLeft, Plus, Trash2, X } from 'lucide-react'
import { ModalDialog } from '../../../shared/components'
import { chatPath } from '../hooks/useChat'
import type { ChatSession } from '../types'

interface SessionListProps {
  sessions: ChatSession[]
  /** Still loading: show nothing rather than "No conversations yet". */
  loading?: boolean
  activeSessionId: string | null
  onNewChat: () => void
  onSelectSession: (id: string) => void
  onDeleteSession: (id: string) => void
  /** Collapse the inline panel, or close the drawer. */
  onClose: () => void
}

/** Conversation list beside the chat, from lg up. */
export function SessionSidebar(props: SessionListProps) {
  return (
    <aside
      aria-label="Conversations"
      className="w-72 flex-shrink-0 bg-sunken border-r border-line flex flex-col h-full"
    >
      <SessionList {...props} variant="inline" />
    </aside>
  )
}

/** The same list below lg: a modal sheet from the left (focus trap, Escape, backdrop). */
export function SessionDrawer(props: SessionListProps) {
  const titleId = useId()
  return (
    <ModalDialog labelledBy={titleId} onClose={props.onClose} variant="sheet">
      <div className="flex flex-col h-full bg-sunken">
        <h2 id={titleId} className="sr-only">
          Conversations
        </h2>
        <SessionList {...props} variant="drawer" />
      </div>
    </ModalDialog>
  )
}

function SessionList({
  sessions,
  loading = false,
  activeSessionId,
  onNewChat,
  onSelectSession,
  onDeleteSession,
  onClose,
  variant,
}: SessionListProps & { variant: 'inline' | 'drawer' }) {
  const CloseIcon = variant === 'drawer' ? X : ChevronLeft
  return (
    <>
      <div className="flex items-center justify-between px-4 py-2 border-b border-line">
        <button
          type="button"
          onClick={onNewChat}
          className="flex items-center gap-2 py-2 text-sm text-fg-2 hover:text-fg transition-colors"
        >
          <Plus className="w-4 h-4" aria-hidden="true" />
          New Chat
        </button>
        <button
          type="button"
          onClick={onClose}
          className="p-2 -mr-2 text-fg-2 hover:text-fg transition-colors"
          aria-label={variant === 'drawer' ? 'Close conversations' : 'Hide conversations'}
        >
          <CloseIcon className="w-5 h-5" aria-hidden="true" />
        </button>
      </div>

      <div className="flex-1 overflow-y-auto py-2">
        {loading ? null : sessions.length === 0 ? (
          <p className="text-fg-3 text-sm text-center py-4">No conversations yet</p>
        ) : (
          <ul>
            {sessions.map((session) => {
              const isActive = session.id === activeSessionId
              return (
                <li
                  key={session.id}
                  className={`group flex items-center gap-1 mx-2 rounded-lg transition-colors ${
                    isActive
                      ? 'bg-accent/20 text-accent-text'
                      : 'text-fg-2 hover:bg-raised/60 hover:text-fg'
                  }`}
                >
                  {/* A real link (open in a new tab works); a plain click goes through
                      onSelectSession, which also refreshes the conversation. */}
                  <Link
                    to={chatPath(session.id)}
                    onClick={(e) => {
                      if (e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return
                      e.preventDefault()
                      onSelectSession(session.id)
                    }}
                    aria-current={isActive ? 'page' : undefined}
                    // The open chat in the drawer gets first focus; otherwise New Chat does.
                    data-autofocus={variant === 'drawer' && isActive ? true : undefined}
                    className="flex-1 min-w-0 flex items-center gap-2 pl-3 py-2.5 text-left text-sm"
                  >
                    <span className="truncate">{session.title || 'New Chat'}</span>
                    {session.is_example && (
                      <span className="flex-shrink-0 rounded-md bg-raised px-1.5 py-0.5 text-xs text-fg-2">
                        Example
                      </span>
                    )}
                  </Link>
                  {/* Hover-to-reveal only where hover exists; always visible on touch. */}
                  <button
                    type="button"
                    onClick={() => onDeleteSession(session.id)}
                    aria-label={`Delete "${session.title || 'New Chat'}"`}
                    className="p-2 mr-1 text-fg-3 hover:text-negative transition-[color,opacity] flex-shrink-0 [@media(hover:hover)]:opacity-0 [@media(hover:hover)]:group-hover:opacity-100 focus-visible:opacity-100"
                  >
                    <Trash2 className="w-3.5 h-3.5" aria-hidden="true" />
                  </button>
                </li>
              )
            })}
          </ul>
        )}
      </div>
    </>
  )
}
