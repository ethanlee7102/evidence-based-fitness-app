/**
 * Chat queries. Sessions and usage refresh like any other screen's data. A
 * conversation's messages are different: this app is the only thing that adds
 * to them, and it writes each new question and answer into the cache itself
 * (useChat), so a background refetch could only race a streaming answer. They
 * are refetched on purpose instead: when a conversation is picked from the list,
 * after an interrupted answer, or when a save changes the account (QueryAuthSync).
 */

import { queryOptions } from '@tanstack/react-query'
import { ApiError } from '../../lib/api'
import { currentToken, qk } from '../../shared/query'
import { getMessages, getSessions, getUsage } from './services/chatService'

type Uid = string | null

/** A conversation that doesn't exist (deleted, or not this user's): asking again won't help. */
export const isNotFound = (error: unknown) => error instanceof ApiError && error.status === 404

export const chatSessionsQuery = (uid: Uid) =>
  queryOptions({
    queryKey: qk.chat.sessions(uid),
    queryFn: async () => getSessions(await currentToken(uid)),
  })

export const chatMessagesQuery = (uid: Uid, sessionId: string) =>
  queryOptions({
    queryKey: qk.chat.messages(uid, sessionId),
    queryFn: async () => getMessages(await currentToken(uid), sessionId),
    staleTime: Infinity,
    refetchOnWindowFocus: false,
    retry: (failures, error) => !isNotFound(error) && failures < 1,
  })

export const chatUsageQuery = (uid: Uid) =>
  queryOptions({
    queryKey: qk.chat.usage(uid),
    queryFn: async () => getUsage(await currentToken(uid)),
  })
