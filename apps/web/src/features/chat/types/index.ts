// Chat feature types — snake_case matching backend wire format

export interface Citation {
  chunk_id: string
  title: string
  authors: string
  year: number
  category: string
  similarity: number
  journal: string | null
  doi: string | null
  section: string | null
  page_start: number | null
  page_end: number | null
}

export interface ChatSession {
  id: string
  user_id: string
  title: string | null
  created_at: string
  updated_at: string
  /** A guest's copy of the example chat (every new guest gets one), e.g. to open it first. */
  is_example: boolean
}

export interface ChatMessageData {
  id: string
  session_id: string
  role: 'user' | 'assistant'
  content: string
  citations: Citation[] | null
  created_at: string
  /** Assistant answers that open with "Bottom line:": the summary paragraph and the rest. */
  bottom_line?: string | null
  details?: string | null
  /** React key carried over from the streaming message, so the rendered answer (and its
   *  open/closed fold) is kept, not remounted, when the stream finishes. */
  client_key?: string
}

/** Progress of a reply before its first text: searching the library, then writing. */
export type StreamStage = 'searching' | 'writing'

export interface StreamStatus {
  stage: StreamStage
  sources?: number
}

export interface StreamingMessage {
  /** Client-side id, reused as the React key of the final message. */
  id: string
  role: 'assistant'
  /** The summary, once its paragraph is complete (null: not yet, or the answer has none). */
  bottomLine: string | null
  /** Text after the bottom line (or the whole answer when there is none). */
  content: string
  citations: Citation[]
  grounded: boolean
  isStreaming: boolean
  stage: StreamStage | null
}

export interface SendMessageRequest {
  message: string
  session_id?: string
  category?: string
}

/** A failed chat request, in the API's error shape (apps/api/src/api/errors.py).
 * `detail` is visitor-facing text; `retryable` says whether Retry can help. Codes:
 * user_limit, global_limit, ip_limit, budget_exhausted (not retryable); unavailable,
 * internal, interrupted, network, answer_in_progress (retryable); invalid_request, history;
 * connection_lost (client-side: the stream dropped after the server took the question). */
export interface ChatError {
  code: string
  detail: string
  retryable: boolean
}

/** Today's chat allowance. `limit` (and `remaining`) null = no limit (owner account). */
export interface ChatUsage {
  used: number
  limit: number | null
  remaining: number | null
  resets_at: string | null
}

export interface SSECallbacks {
  /** The server accepted the request (and saved the question) and is streaming the answer. */
  onAccepted?: () => void
  onSession: (data: { session_id: string; title: string | null }) => void
  onStatus: (data: StreamStatus) => void
  onCitations: (data: { chunks: Citation[]; grounded: boolean }) => void
  onBottomLine: (data: { text: string }) => void
  onData: (data: { text: string }) => void
  onDone: (data: { message_id: string; usage?: ChatUsage | null }) => void
  onError: (data: ChatError & { usage?: ChatUsage | null }) => void
}

export const SUGGESTED_QUESTIONS = [
  'How close to failure do sets need to be to build muscle?',
  'How does protein timing affect muscle growth?',
  'Is periodized resistance training necessary for maximizing hypertrophy, and how do linear vs undulating compare?',
  'How does blood flow restriction training compare to heavy lifting for muscle and strength?',
  'How should I warm up before squats and bench press for the best performance?',
  'Can long-term stretching programs actually increase muscle strength or size?',
  'What is rate of force development and how can it be trained?',
  'What are supersets and are they as effective as traditional sets for building muscle?',
] as const
