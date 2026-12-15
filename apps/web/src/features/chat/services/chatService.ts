import { apiRequest } from '../../../lib/api'
import type {
  ChatError,
  ChatMessageData,
  ChatSession,
  ChatUsage,
  SendMessageRequest,
  SSECallbacks,
} from '../types'

const API_BASE = import.meta.env.VITE_API_URL || '/api'

export async function getSessions(token: string): Promise<ChatSession[]> {
  return apiRequest<ChatSession[]>('/chat/sessions', { token })
}

export async function getSession(token: string, sessionId: string): Promise<ChatSession> {
  return apiRequest<ChatSession>(`/chat/sessions/${sessionId}`, { token })
}

export async function getMessages(token: string, sessionId: string): Promise<ChatMessageData[]> {
  return apiRequest<ChatMessageData[]>(`/chat/sessions/${sessionId}/messages`, { token })
}

export async function deleteSession(token: string, sessionId: string): Promise<void> {
  await apiRequest(`/chat/sessions/${sessionId}`, { method: 'DELETE', token })
}

export async function getUsage(token: string): Promise<ChatUsage> {
  return apiRequest<ChatUsage>('/chat/usage', { token })
}

/** The stream ended without `done` or `error`: the connection dropped. The server keeps
 * going (and saves the answer), so useChat waits for it rather than offering Retry. */
const CONNECTION_LOST: ChatError = {
  code: 'connection_lost',
  detail: 'The connection dropped while the answer was being written.',
  retryable: false,
}

/** The API's error body as a ChatError, with fallbacks for a body that isn't one
 * (e.g. a proxy's HTML error page). */
function toChatError(body: unknown, status: number): ChatError & { usage?: ChatUsage | null } {
  const b = (body ?? {}) as Partial<ChatError> & { usage?: ChatUsage | null }
  return {
    code: typeof b.code === 'string' ? b.code : status >= 500 ? 'unavailable' : 'internal',
    detail:
      typeof b.detail === 'string'
        ? b.detail
        : 'Something went wrong on our side. Please try again.',
    // Without a code (e.g. a 401 or 404 from the framework), only server-side failures
    // are worth retrying.
    retryable: typeof b.retryable === 'boolean' ? b.retryable : status >= 500 || status === 408,
    usage: b.usage,
  }
}

export async function sendMessageSSE(
  token: string,
  request: SendMessageRequest,
  callbacks: SSECallbacks,
  signal?: AbortSignal,
): Promise<void> {
  const response = await fetch(`${API_BASE}/chat/message`, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      Authorization: `Bearer ${token}`,
    },
    body: JSON.stringify(request),
    signal,
  })

  if (!response.ok) {
    const body = await response.json().catch(() => null)
    // Aborted while reading the body (the visitor moved to another chat): this request
    // no longer owns the screen, so it must not report into the new one.
    if (signal?.aborted) return
    callbacks.onError(toChatError(body, response.status))
    return
  }

  callbacks.onAccepted?.()

  const reader = response.body?.getReader()
  if (!reader) {
    callbacks.onError(CONNECTION_LOST)
    return
  }

  // A stream that ends without `done` or `error` (connection dropped) must still end
  // the request, or the UI would wait forever.
  let finished = false

  const decoder = new TextDecoder()
  let buffer = ''

  try {
    // Stop at `done`/`error`: anything after it (e.g. the connection closing badly) must
    // not turn a delivered answer into an error.
    while (!finished) {
      let chunk: ReadableStreamReadResult<Uint8Array>
      try {
        chunk = await reader.read()
      } catch (e) {
        if (signal?.aborted) throw e
        break // dropped connection: reported as CONNECTION_LOST below
      }
      const { done, value } = chunk
      if (done) break

      buffer += decoder.decode(value, { stream: true })

      // Split on double newline to find complete SSE events
      const parts = buffer.split('\n\n')
      // Last part may be incomplete — keep it in buffer
      buffer = parts.pop() || ''

      for (const part of parts) {
        if (!part.trim()) continue

        let eventName = ''
        let eventData = ''

        for (const line of part.split('\n')) {
          if (line.startsWith('event: ')) {
            eventName = line.slice(7)
          } else if (line.startsWith('data: ')) {
            eventData = line.slice(6)
          }
        }

        if (!eventName || !eventData) continue

        try {
          const parsed = JSON.parse(eventData)

          switch (eventName) {
            case 'session':
              callbacks.onSession(parsed)
              break
            case 'status':
              callbacks.onStatus(parsed)
              break
            case 'citations':
              callbacks.onCitations(parsed)
              break
            case 'bottom_line':
              callbacks.onBottomLine(parsed)
              break
            case 'data':
              callbacks.onData(parsed)
              break
            case 'done':
              finished = true
              callbacks.onDone(parsed)
              break
            case 'error':
              finished = true
              callbacks.onError(toChatError(parsed, 200))
              break
          }
        } catch {
          // Skip malformed JSON
        }
      }
    }
  } finally {
    // After `done`/`error` nothing else is read: say so, rather than leave the body open.
    if (finished) reader.cancel().catch(() => {})
    reader.releaseLock()
  }
  if (!finished && !signal?.aborted) callbacks.onError(CONNECTION_LOST)
}
