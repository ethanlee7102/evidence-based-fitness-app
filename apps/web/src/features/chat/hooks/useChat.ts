import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useNavigate } from 'react-router-dom'
import { currentToken, qk, useQueryScope } from '../../../shared/query'
import { deleteSession as deleteSessionApi, sendMessageSSE } from '../services/chatService'
import { chatMessagesQuery, chatSessionsQuery, chatUsageQuery, isNotFound } from '../queries'
import type { ChatError, ChatMessageData, ChatSession, StreamingMessage } from '../types'

export const CHAT_PATH = '/dashboard/chat'
/** A conversation's URL; null is a new chat. */
export const chatPath = (sessionId: string | null) =>
  sessionId ? `${CHAT_PATH}/${sessionId}` : CHAT_PATH

/** Daily limits and the paused budget: expected states, not failures. Retry can't help. */
const LIMIT_CODES = new Set(['user_limit', 'global_limit', 'ip_limit', 'budget_exhausted'])
export const isLimitError = (error: ChatError | null) => !!error && LIMIT_CODES.has(error.code)

const NETWORK_ERROR: ChatError = {
  code: 'network',
  detail: "Couldn't reach the server. Check your connection and try again.",
  retryable: true,
}

const NO_SESSIONS: ChatSession[] = []
const NO_MESSAGES: ChatMessageData[] = []

// Leaving a chat mid-answer (or losing the connection) ends the request, but the server
// still finishes and saves the answer. Until it is saved the conversation ends in the
// question: poll for a while, saying so. An entry stays until the answer is seen, so a
// wait that ran out can be told apart ("this answer didn't arrive"). Module-level,
// because leaving the screen unmounts the hook.
const interruptedAt = new Map<string, number>() // 'uid:sessionId' -> when
const RETURN_POLL_MS = 4_000
const RETURN_POLL_WINDOW_MS = 120_000

function recentlyInterrupted(key: string) {
  const at = interruptedAt.get(key)
  return at !== undefined && Date.now() - at < RETURN_POLL_WINDOW_MS
}

const CONNECTION_LOST_EARLY: ChatError = {
  code: 'connection_lost',
  detail:
    'The connection dropped before this chat was set up. Your question may still be answered: ' +
    'check your conversations in a moment.',
  retryable: false,
}

// The sessions list is refetched this long after an answer: the server writes a new
// conversation's title just after `done` (an LLM call, so it can take a while).
const TITLE_REFETCH_MS = [3_000, 10_000]

/** The question being answered, from send until its answer is in the cache. */
interface PendingSend {
  /** The conversation it belongs to; null for a new chat until the server creates it. */
  sessionId: string | null
  userMessage: ChatMessageData
  /** The server accepted the request, which means it saved the question. */
  saved: boolean
  streaming: StreamingMessage | null
  status: 'sending' | 'done' | 'failed'
  /** The saved answer, from `done` until the cache holds it (so nothing flickers). */
  answer: ChatMessageData | null
  error: ChatError | null
}

/** The request behind the current send, with the keys it may write to. */
interface InFlight {
  controller: AbortController
  uid: string
  sessionId: string | null
}

/**
 * A conversation with one question (and its answer, once there is one) at the end.
 * The one place that reconciles the local copies with what the server returned, used
 * both for display and for the cache write, so the two can't disagree.
 */
function mergeExchange(
  messages: ChatMessageData[],
  userMessage: ChatMessageData,
  answer: ChatMessageData | null,
): ChatMessageData[] {
  // A refetch already brought the whole exchange (the server's copies): use those.
  if (answer && messages.some((m) => m.id === answer.id)) return messages
  const out = messages.filter((m) => m.id !== userMessage.id)
  // A refetch during the send can bring the server's copy of the question (saved before
  // the answer streams). Local copies (temp ids) are never dropped this way.
  const last = out[out.length - 1]
  if (last?.role === 'user' && !last.id.startsWith('temp-') && last.content === userMessage.content) {
    out.pop()
  }
  return answer ? [...out, userMessage, answer] : [...out, userMessage]
}

/**
 * Chat state for the conversation in the URL (`activeSessionId`; null = a new chat).
 * Sessions, messages and usage live in the query cache; only the question being
 * answered is local state, merged into the cached conversation for display.
 */
export function useChat(activeSessionId: string | null) {
  const { uid, enabled, authLoading } = useQueryScope()
  const client = useQueryClient()
  const navigate = useNavigate()

  const sessionsQuery = useQuery({ ...chatSessionsQuery(uid), enabled })
  const usageQuery = useQuery({ ...chatUsageQuery(uid), enabled })

  // State for rendering, plus a ref with the same value for callbacks and effects
  // that must see the latest one synchronously (e.g. a double send).
  const [pending, setPendingState] = useState<PendingSend | null>(null)
  const pendingRef = useRef<PendingSend | null>(null)
  const setPending = useCallback(
    (next: PendingSend | null | ((prev: PendingSend | null) => PendingSend | null)) => {
      const value = typeof next === 'function' ? next(pendingRef.current) : next
      pendingRef.current = value
      setPendingState(value)
    },
    [],
  )

  const messagesQuery = useQuery({
    ...chatMessagesQuery(uid, activeSessionId ?? ''),
    enabled: enabled && !!activeSessionId,
    refetchInterval: (query) => {
      if (!activeSessionId) return false
      const key = `${uid}:${activeSessionId}`
      const at = interruptedAt.get(key)
      if (at === undefined) return false
      const data = query.state.data
      if (data?.[data.length - 1]?.role !== 'user') {
        // Fetched after the interruption and it ends in an answer: nothing to wait for.
        // (Data from before it, still on screen while the refetch runs, says nothing.)
        if (query.state.dataUpdatedAt > at) interruptedAt.delete(key)
        return false
      }
      if (pendingRef.current?.sessionId === activeSessionId) return false
      return recentlyInterrupted(key) ? RETURN_POLL_MS : false
    },
  })

  const inFlightRef = useRef<InFlight | null>(null)

  /** Stop the answer being streamed, if any; what the server saved of it is fetched later. */
  const abortInFlight = useCallback(() => {
    const flight = inFlightRef.current
    if (!flight) return
    inFlightRef.current = null
    flight.controller.abort()
    if (flight.sessionId) {
      interruptedAt.set(`${flight.uid}:${flight.sessionId}`, Date.now())
      // Only marked stale: fetching now would catch the server mid-save and store
      // that as fresh. The next time the conversation opens, it refetches.
      void client.invalidateQueries({
        queryKey: qk.chat.messages(flight.uid, flight.sessionId),
        refetchType: 'none',
      })
    }
    void client.invalidateQueries({ queryKey: qk.chat.sessions(flight.uid) })
    void client.invalidateQueries({ queryKey: qk.chat.usage(flight.uid) })
  }, [client])

  // Another conversation opened (link, back button, list): the pending question belongs
  // to the old one. A new chat receiving its id is the same conversation: no abort.
  useEffect(() => {
    const p = pendingRef.current
    if (p && p.sessionId !== activeSessionId) {
      abortInFlight()
      setPending(null)
    }
  }, [activeSessionId, abortInFlight, setPending])

  // Leaving the screen, or a different user signing in.
  useEffect(
    () => () => {
      abortInFlight()
      setPending(null)
    },
    [uid, abortInFlight, setPending],
  )

  // The answer is in the cache now: stop showing the pending copy.
  const cached = messagesQuery.data
  useEffect(() => {
    const answerId = pending?.answer?.id
    if (pending?.status === 'done' && answerId && cached?.some((m) => m.id === answerId)) {
      setPending(null)
    }
  }, [pending, cached, setPending])

  // Today's allowance resets at resets_at: fetch the new one then.
  const resetsAt = usageQuery.data?.resets_at
  useEffect(() => {
    if (!resetsAt) return
    const ms = Date.parse(resetsAt) - Date.now()
    if (!(ms > 0) || ms > 2 * 86_400_000) return
    const timer = setTimeout(
      () => void client.invalidateQueries({ queryKey: qk.chat.usage(uid) }),
      ms + 1_000,
    )
    return () => clearTimeout(timer)
  }, [resetsAt, client, uid])

  const isSending = pending?.status === 'sending'
  const usage = usageQuery.data ?? null
  const sessions = sessionsQuery.data ?? NO_SESSIONS
  const pendingHere = pending && pending.sessionId === activeSessionId ? pending : null
  const notFound = !!activeSessionId && !messagesQuery.data && isNotFound(messagesQuery.error)
  const historyError = !!activeSessionId && !messagesQuery.data && messagesQuery.isError && !notFound
  const isLoading =
    !!activeSessionId && !pendingHere && !notFound && !historyError &&
    (authLoading || (enabled && messagesQuery.isPending))
  // Back in a conversation whose answer was interrupted on this device: the server is
  // still writing it (the poll above fetches it once saved). Say so meanwhile.
  const interruptKey = `${uid}:${activeSessionId}`
  const lastCached = cached?.[cached.length - 1]
  const endsInQuestion = !!activeSessionId && !pendingHere && lastCached?.role === 'user'
  const awaitingAnswer = endsInQuestion && recentlyInterrupted(interruptKey)
  // The wait ran out and the answer never came (it failed on the server).
  const answerMissing = endsInQuestion && !awaitingAnswer && interruptedAt.has(interruptKey)
  // Nothing re-renders when the wait window runs out: schedule that render.
  const [, setExpiryTick] = useState(0)
  useEffect(() => {
    if (!awaitingAnswer) return
    const ends = (interruptedAt.get(interruptKey) ?? 0) + RETURN_POLL_WINDOW_MS
    const timer = setTimeout(() => setExpiryTick((n) => n + 1), Math.max(0, ends - Date.now()) + 50)
    return () => clearTimeout(timer)
  }, [awaitingAnswer, interruptKey])

  // Sending waits for the conversation's history: the exchange is written on top of it.
  // Nor while an earlier answer is still being written: saved after this question, it
  // would read out of order (the server refuses that too, with a 409).
  const canSend =
    !isSending && !isLoading && !notFound && !historyError && !awaitingAnswer && usage?.remaining !== 0
  // Checked inside sendMessage, so every way in (input, suggested questions) obeys it.
  const canSendRef = useRef(canSend)
  canSendRef.current = canSend

  const sendMessage = useCallback(
    async (text: string) => {
      if (!uid || !canSendRef.current || pendingRef.current?.status === 'sending') return
      const sessionId = activeSessionId

      const controller = new AbortController()
      const flight: InFlight = { controller, uid, sessionId }
      inFlightRef.current = flight
      const live = () => !controller.signal.aborted
      const stamp = Date.now()

      setPending({
        sessionId,
        userMessage: {
          id: `temp-${stamp}`,
          session_id: sessionId ?? '',
          role: 'user',
          content: text,
          citations: null,
          created_at: new Date().toISOString(),
        },
        saved: false,
        streaming: {
          id: `stream-${stamp}`,
          role: 'assistant',
          bottomLine: null,
          content: '',
          citations: [],
          grounded: true,
          isStreaming: true,
          stage: 'searching',
        },
        status: 'sending',
        answer: null,
        error: null,
      })

      const updateStreaming = (fn: (s: StreamingMessage) => StreamingMessage) =>
        setPending((p) => (p?.streaming ? { ...p, streaming: fn(p.streaming) } : p))

      const fail = (error: ChatError) => {
        if (inFlightRef.current === flight) inFlightRef.current = null
        const p = pendingRef.current
        if (!p) return
        setPending({
          ...p,
          status: 'failed',
          error,
          streaming: p.streaming ? { ...p.streaming, isStreaming: false } : null,
        })
        // The server saved the question before the answer failed: it is part of the
        // conversation now, here too. A request that never got that far saved nothing.
        if (p.saved && flight.sessionId) {
          client.setQueryData<ChatMessageData[]>(qk.chat.messages(uid, flight.sessionId), (old) =>
            old && mergeExchange(old, p.userMessage, null),
          )
        }
      }

      // The connection dropped after the server took the question: it keeps writing and
      // saves the answer, so this is a wait, not a failure (Retry would ask, save and
      // charge the question twice). The interrupted-answer poll takes it from here.
      const handOff = () => {
        if (inFlightRef.current === flight) inFlightRef.current = null
        const p = pendingRef.current
        const sid = flight.sessionId
        if (!p) return
        if (!sid) {
          // Dropped before the new chat's id arrived: nothing here to wait on.
          void client.invalidateQueries({ queryKey: qk.chat.sessions(uid) })
          fail(CONNECTION_LOST_EARLY)
          return
        }
        interruptedAt.set(`${uid}:${sid}`, Date.now())
        client.setQueryData<ChatMessageData[]>(qk.chat.messages(uid, sid), (old) =>
          old && mergeExchange(old, p.userMessage, null),
        )
        setPending(null)
        void client.invalidateQueries({ queryKey: qk.chat.sessions(uid) })
        void client.invalidateQueries({ queryKey: qk.chat.usage(uid) })
      }

      try {
        await sendMessageSSE(
          await currentToken(uid),
          { message: text, session_id: sessionId ?? undefined },
          {
            onAccepted: () => {
              if (live()) setPending((p) => p && { ...p, saved: true })
            },
            onSession: ({ session_id }) => {
              if (!live()) return
              flight.sessionId = session_id
              // The new conversation starts empty: without this its first fetch would
              // return the question the server just saved, next to the pending copy.
              client.setQueryData<ChatMessageData[]>(qk.chat.messages(uid, session_id), [])
              setPending((p) =>
                p && { ...p, sessionId: session_id, userMessage: { ...p.userMessage, session_id } },
              )
              void client.invalidateQueries({ queryKey: qk.chat.sessions(uid) })
              navigate(chatPath(session_id), { replace: true })
            },
            onStatus: ({ stage }) => {
              if (live()) updateStreaming((s) => ({ ...s, stage }))
            },
            onCitations: ({ chunks, grounded }) => {
              if (live()) updateStreaming((s) => ({ ...s, citations: chunks, grounded }))
            },
            onBottomLine: ({ text: bottomLine }) => {
              if (live()) updateStreaming((s) => ({ ...s, bottomLine }))
            },
            onData: ({ text: chunk }) => {
              if (live()) updateStreaming((s) => ({ ...s, content: s.content + chunk }))
            },
            onDone: (data) => {
              if (!live()) return
              if (inFlightRef.current === flight) inFlightRef.current = null
              const p = pendingRef.current
              const s = p?.streaming
              if (!p || !s) return
              const sid = flight.sessionId
              const answer: ChatMessageData = {
                id: data.message_id,
                session_id: sid ?? '',
                role: 'assistant',
                // Approximate when there is a bottom line (the server saved the writer's
                // exact text, e.g. a heading-style label); nothing renders `content` then.
                content: s.bottomLine ? `**Bottom line:** ${s.bottomLine}\n\n${s.content}` : s.content,
                citations: s.citations.length > 0 ? s.citations : null,
                created_at: new Date().toISOString(),
                bottom_line: s.bottomLine,
                details: s.bottomLine ? s.content : null,
                // Same React key as the streaming message: the answer (and its fold) is
                // kept, not remounted, when the stream ends.
                client_key: s.id,
              }
              setPending({ ...p, status: 'done', streaming: null, answer })
              // null for the owner account (no limit): keep what /chat/usage returned.
              if (data.usage) client.setQueryData(qk.chat.usage(uid), data.usage)
              void client.invalidateQueries({ queryKey: qk.chat.sessions(uid) })
              for (const ms of TITLE_REFETCH_MS) {
                setTimeout(() => void client.invalidateQueries({ queryKey: qk.chat.sessions(uid) }), ms)
              }

              if (!sid) return
              const key = qk.chat.messages(uid, sid)
              // Written, then any refetch in flight cancelled: cancelling reverts to the
              // data as last set, i.e. including this write.
              client.setQueryData<ChatMessageData[]>(key, (old) =>
                old && mergeExchange(old, p.userMessage, answer),
              )
              void client.cancelQueries({ queryKey: key })
              // An earlier answer here was interrupted and may have been saved since the
              // cache last looked: the cache can't be trusted to be complete, so fetch it.
              if (client.getQueryData(key) === undefined || interruptedAt.has(`${uid}:${sid}`)) {
                interruptedAt.delete(`${uid}:${sid}`)
                void client.invalidateQueries({ queryKey: key })
              }
            },
            onError: ({ usage: limitUsage, ...error }) => {
              if (!live()) return
              if (limitUsage) client.setQueryData(qk.chat.usage(uid), limitUsage)
              if (error.code === 'connection_lost' && pendingRef.current?.saved) handOff()
              else fail(error)
            },
          },
          controller.signal,
        )
      } catch (e) {
        if ((e as Error).name === 'AbortError' || !live()) return
        if (pendingRef.current?.saved) handOff()
        else fail(NETWORK_ERROR)
      }
    },
    [uid, activeSessionId, client, navigate, setPending],
  )

  const retry = useCallback(() => {
    const p = pendingRef.current
    if (p?.status !== 'failed') return
    // The resend saves the question again, so the failed copy goes.
    if (p.saved && p.sessionId) {
      client.setQueryData<ChatMessageData[]>(qk.chat.messages(uid, p.sessionId), (old) =>
        old?.filter((m) => m.id !== p.userMessage.id),
      )
    }
    setPending(null)
    void sendMessage(p.userMessage.content)
  }, [client, uid, sendMessage, setPending])

  // The answer to the conversation's last question never arrived: ask it again.
  const askAgain = useCallback(() => {
    const last = cached?.[cached.length - 1]
    if (last?.role !== 'user') return
    interruptedAt.delete(`${uid}:${activeSessionId}`)
    void sendMessage(last.content)
  }, [cached, uid, activeSessionId, sendMessage])

  const clearError = useCallback(() => {
    setPending((p) => p && { ...p, error: null })
  }, [setPending])

  const startNewChat = useCallback(() => {
    abortInFlight()
    setPending(null)
    navigate(CHAT_PATH, { replace: activeSessionId === null })
  }, [abortInFlight, setPending, navigate, activeSessionId])

  const selectSession = useCallback(
    (id: string) => {
      if (id === activeSessionId) return
      // Shown from the cache at once; refetched in case another device added to it.
      void client.invalidateQueries({ queryKey: qk.chat.messages(uid, id) })
      navigate(chatPath(id))
    },
    [activeSessionId, client, uid, navigate],
  )

  const { mutate: deleteMutate } = useMutation({
    mutationFn: async (id: string) => deleteSessionApi(await currentToken(uid), id),
    onMutate: async (id) => {
      const key = qk.chat.sessions(uid)
      await client.cancelQueries({ queryKey: key })
      const previous = client.getQueryData<ChatSession[]>(key)
      client.setQueryData<ChatSession[]>(key, (old) => old?.filter((s) => s.id !== id))
      return { previous }
    },
    onError: (e, _id, context) => {
      console.error('Failed to delete conversation:', e)
      if (context?.previous) client.setQueryData(qk.chat.sessions(uid), context.previous)
    },
    // Reset, not removed: if the conversation is open again (Back), it refetches and
    // shows "not available" instead of a frozen copy.
    onSuccess: (_data, id) => client.resetQueries({ queryKey: qk.chat.messages(uid, id) }),
    onSettled: () => client.invalidateQueries({ queryKey: qk.chat.sessions(uid) }),
  })

  const deleteSession = useCallback(
    (id: string) => {
      if (id === activeSessionId) {
        abortInFlight()
        setPending(null)
        navigate(CHAT_PATH, { replace: true })
      }
      deleteMutate(id)
    },
    [activeSessionId, abortInFlight, setPending, navigate, deleteMutate],
  )

  const base = activeSessionId ? (cached ?? NO_MESSAGES) : NO_MESSAGES
  const messages = useMemo(
    () => (pendingHere ? mergeExchange(base, pendingHere.userMessage, pendingHere.answer) : base),
    [base, pendingHere],
  )

  return {
    sessions,
    sessionsLoading: sessionsQuery.isPending,
    activeSession: sessions.find((s) => s.id === activeSessionId) ?? null,
    messages,
    streamingMessage: pendingHere?.streaming ?? null,
    awaitingAnswer,
    answerMissing,
    isLoading,
    notFound,
    historyError,
    reloadHistory: messagesQuery.refetch,
    isSending,
    error: pendingHere?.error ?? null,
    canRetry: pendingHere?.status === 'failed' && !!pendingHere.error?.retryable,
    canSend,
    usage,
    selectSession,
    startNewChat,
    sendMessage,
    deleteSession,
    retry,
    askAgain,
    clearError,
  }
}
