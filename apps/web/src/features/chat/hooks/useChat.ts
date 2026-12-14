import { useState, useCallback, useRef, useEffect } from 'react'
import { useAuth } from '../../auth/hooks/useAuth'
import {
  getSessions,
  getMessages as fetchMessages,
  deleteSession as deleteSessionApi,
  getUsage,
  sendMessageSSE,
} from '../services/chatService'
import type {
  ChatError,
  ChatSession,
  ChatMessageData,
  ChatUsage,
  StreamingMessage,
} from '../types'

const NETWORK_ERROR: ChatError = {
  code: 'network',
  detail: "Couldn't reach the server. Check your connection and try again.",
  retryable: true,
}

export function useChat() {
  const { session: authSession } = useAuth()
  const token = authSession?.access_token

  const [sessions, setSessions] = useState<ChatSession[]>([])
  const [activeSessionId, setActiveSessionId] = useState<string | null>(null)
  const [messages, setMessages] = useState<ChatMessageData[]>([])
  const [streamingMessage, setStreamingMessage] = useState<StreamingMessage | null>(null)
  const [isLoading, setIsLoading] = useState(false)
  const [isSending, setIsSending] = useState(false)
  const [error, setError] = useState<ChatError | null>(null)
  // Today's allowance ("N of 10 left"). null until loaded, or when unknown.
  const [usage, setUsage] = useState<ChatUsage | null>(null)
  const [lastFailedMessage, setLastFailedMessage] = useState<string | null>(null)

  const abortControllerRef = useRef<AbortController | null>(null)

  // Load sessions on mount
  const loadSessions = useCallback(async () => {
    if (!token) return
    try {
      const data = await getSessions(token)
      setSessions(data)
    } catch (e) {
      console.error('Failed to load sessions:', e)
    }
  }, [token])

  useEffect(() => {
    loadSessions()
  }, [loadSessions])

  const loadUsage = useCallback(async () => {
    if (!token) return
    try {
      setUsage(await getUsage(token))
    } catch (e) {
      console.error('Failed to load chat usage:', e)
    }
  }, [token])

  useEffect(() => {
    loadUsage()
  }, [loadUsage])

  // Select a session — load its messages
  const selectSession = useCallback(
    async (id: string) => {
      if (!token) return
      // Abort any in-flight stream. An aborted send ends without reaching onDone/onError,
      // so it can't clear isSending itself.
      abortControllerRef.current?.abort()
      setIsSending(false)
      setStreamingMessage(null)
      setError(null)
      setLastFailedMessage(null)
      setActiveSessionId(id)
      setIsLoading(true)

      try {
        const msgs = await fetchMessages(token, id)
        setMessages(msgs)
      } catch (e) {
        console.error('Failed to load messages:', e)
        setError({
          code: 'history',
          detail: "Couldn't load this conversation. Please try again.",
          retryable: false,
        })
      } finally {
        setIsLoading(false)
      }
    },
    [token],
  )

  // Start a new chat
  const startNewChat = useCallback(() => {
    abortControllerRef.current?.abort()
    setIsSending(false) // see selectSession
    setActiveSessionId(null)
    setMessages([])
    setStreamingMessage(null)
    setError(null)
    setLastFailedMessage(null)
  }, [])

  // Send a message
  const sendMessage = useCallback(
    async (text: string) => {
      if (!token || isSending) return

      setError(null)
      setLastFailedMessage(null)
      setIsSending(true)

      // Optimistic user message
      const tempUserMsg: ChatMessageData = {
        id: `temp-${Date.now()}`,
        session_id: activeSessionId || '',
        role: 'user',
        content: text,
        citations: null,
        created_at: new Date().toISOString(),
      }
      setMessages((prev) => [...prev, tempUserMsg])

      // Init streaming message
      setStreamingMessage({
        id: `stream-${Date.now()}`,
        role: 'assistant',
        bottomLine: null,
        content: '',
        citations: [],
        grounded: true,
        isStreaming: true,
        stage: 'searching',
      })

      const controller = new AbortController()
      abortControllerRef.current = controller

      let sessionIdForRequest = activeSessionId

      try {
        await sendMessageSSE(
          token,
          { message: text, session_id: activeSessionId || undefined },
          {
            onSession: (data) => {
              sessionIdForRequest = data.session_id
              setActiveSessionId(data.session_id)
              // Refresh sessions list (new session appeared)
              loadSessions()
            },
            onStatus: (data) => {
              setStreamingMessage((prev) => (prev ? { ...prev, stage: data.stage } : prev))
            },
            onCitations: (data) => {
              setStreamingMessage((prev) =>
                prev ? { ...prev, citations: data.chunks, grounded: data.grounded } : prev,
              )
            },
            onBottomLine: (data) => {
              setStreamingMessage((prev) => (prev ? { ...prev, bottomLine: data.text } : prev))
            },
            onData: (data) => {
              setStreamingMessage((prev) =>
                prev ? { ...prev, content: prev.content + data.text } : prev,
              )
            },
            onDone: (data) => {
              setStreamingMessage((prev) => {
                if (!prev) return null
                // Convert streaming message to a real message
                const finalMsg: ChatMessageData = {
                  id: data.message_id,
                  session_id: sessionIdForRequest || '',
                  role: 'assistant',
                  // Approximate when there is a bottom line (the server saved the writer's exact
                  // text, e.g. a heading-style label); nothing renders `content` in that case.
                  content: prev.bottomLine
                    ? `**Bottom line:** ${prev.bottomLine}\n\n${prev.content}`
                    : prev.content,
                  citations: prev.citations.length > 0 ? prev.citations : null,
                  created_at: new Date().toISOString(),
                  bottom_line: prev.bottomLine,
                  details: prev.bottomLine ? prev.content : null,
                  client_key: prev.id,
                }
                setMessages((msgs) => [...msgs, finalMsg])
                return null
              })
              // null for the owner account (no limit): keep what /chat/usage returned.
              if (data.usage) setUsage(data.usage)
              setIsSending(false)
              // Re-fetch sessions after delay for auto-title
              setTimeout(() => loadSessions(), 3000)
            },
            onError: ({ usage: limitUsage, ...chatError }) => {
              setError(chatError)
              if (limitUsage) setUsage(limitUsage)
              setLastFailedMessage(text)
              setStreamingMessage((prev) =>
                prev ? { ...prev, isStreaming: false } : prev,
              )
              setIsSending(false)
            },
          },
          controller.signal,
        )
      } catch (e) {
        if ((e as Error).name === 'AbortError') return
        setError(NETWORK_ERROR)
        setLastFailedMessage(text)
        setStreamingMessage((prev) =>
          prev ? { ...prev, isStreaming: false } : prev,
        )
        setIsSending(false)
      }
    },
    [token, isSending, activeSessionId, loadSessions],
  )

  // Delete a session
  const deleteSession = useCallback(
    async (id: string) => {
      if (!token) return
      // Optimistic removal
      setSessions((prev) => prev.filter((s) => s.id !== id))
      if (activeSessionId === id) {
        startNewChat()
      }
      try {
        await deleteSessionApi(token, id)
      } catch (e) {
        console.error('Failed to delete session:', e)
        // Re-fetch to restore if delete failed
        loadSessions()
      }
    },
    [token, activeSessionId, startNewChat, loadSessions],
  )

  // Retry last failed message
  const retry = useCallback(() => {
    if (!lastFailedMessage) return
    // Remove the failed user message from the list
    setMessages((prev) => prev.slice(0, -1))
    setStreamingMessage(null)
    setError(null)
    const msg = lastFailedMessage
    setLastFailedMessage(null)
    sendMessage(msg)
  }, [lastFailedMessage, sendMessage])

  const clearError = useCallback(() => {
    setError(null)
  }, [])

  // Cleanup on unmount
  useEffect(() => {
    return () => {
      abortControllerRef.current?.abort()
    }
  }, [])

  return {
    sessions,
    activeSessionId,
    messages,
    streamingMessage,
    isLoading,
    isSending,
    error,
    usage,
    lastFailedMessage,
    loadSessions,
    selectSession,
    startNewChat,
    sendMessage,
    deleteSession,
    retry,
    clearError,
  }
}
