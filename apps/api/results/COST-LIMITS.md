# Public demo: cost limits and the most it can cost per day

Updated 2026-12-13 (branch fix/security-cost, migration 025).

## The limits

Every chat message counts against all three limits, small talk included: each message
makes paid calls (the Haiku message gate, plus the rewrite and Voyage embedding that
start alongside it). The owner account (`OWNER_USER_ID`) skips all of them.

| Limit | Setting | Default | Where it is counted | Bypassable? |
|---|---|---|---|---|
| Per account | `DEMO_USER_DAILY_CHAT_LIMIT` | 10 / day | DB, `api_usage_user_daily` (025) | Yes, by creating new anonymous accounts |
| Per IP | `DEMO_CHAT_RATE` | 40 / day | In memory, per instance | Partly: a restart resets it, and each instance has its own count |
| Global | `DEMO_DAILY_CHAT_CEILING` | 100 / day | DB, `api_usage_daily` (019) | No: this is the hard cap on the bill |

The account and global counts are charged together in one call (`bump_chat_usage`): a
message refused by the global ceiling doesn't cost the visitor one of their questions.
Days reset at midnight in the database's time zone (UTC).

A failed answer (provider out of money, outage, bug) is refunded to the visitor's
account count (migration 026), so "N of 10 left" counts only delivered answers. It still
counts toward the global ceiling: it was paid for, and refunding it there would let
failures run past the daily cost cap.

Other bounds on cost per message: message ≤ 2,000 characters (422 otherwise); writer
history = the last 10 messages, compacted to questions + bottom lines.

## Cost per chat (prices: Sonnet 5.5 $2 / $10 per M tokens in / out, Haiku 5.5 $0.10 / $0.50)

| Call | Model | Worst case | Typical |
|---|---|---|---|
| Writer | claude-sonnet-5-5, medium effort | ~13k in ($0.026) + 16,384 out cap ($0.164) = **~$0.19** | ~$0.036 (measured, eval v3) |
| Relevance check | claude-haiku-5-5 | ~$0.003 | < $0.003 |
| Gate + follow-up rewrite | claude-haiku-5-5 | ~$0.001 | ~$0.001 |
| Embedding + rerank | Voyage voyage-4-large, rerank-3 | < $0.01 | < $0.01 |
| Title (first research answer only) | gemini-3.5-flash-lite, 64 tokens out | negligible | negligible |
| Writer fallback | gemini-4-hydrogen | Only when Sonnet fails before its first word, so it *replaces* the Sonnet output rather than adding to it | |

- **Worst case: ~$0.20 per chat** (the writer uses its whole 16,384-token output cap).
- **Typical: ~$0.04 to $0.09 per chat** ($0.036 measured for the writer alone in eval v3; the
  2026-12-12 browser test was ~$0.09 per turn with full history, before history was compacted).

## The most the demo can cost per day

| | Per chat | × 100 chats/day |
|---|---|---|
| Worst case (every answer hits the writer's output cap) | ~$0.20 | **~$20 / day** |
| Typical | ~$0.04 to $0.09 | **~$4 to $9 / day** |

Plus fixed costs that don't depend on traffic (App Runner baseline, Supabase plan).

The worst case is set by the writer's `max_tokens` (`_RAG_MAX_TOKENS = 16384` in
`src/core/rag_pipeline.py`, thinking included). A lower cap would lower the worst case
but could cut long answers off; it is a quality decision, not changed here.

## Provider console backstops (the owner sets these; they catch bugs in our own limits)

- **Anthropic Console** (Settings → Limits / Billing): set a monthly spend limit (e.g. $50)
  and an email alert at about half of it. Use a dedicated API key for the deployed app,
  so it can be revoked without touching development.
- **Google AI Studio / Cloud billing** (Gemini: title, writer fallback): a budget with
  alerts at 50% / 90% / 100%. Budgets only alert; to hard-stop, set a per-day request
  quota on the Generative Language API in the Cloud console (Quotas).
- **Voyage AI dashboard**: a usage limit / alert on the organization, and a separate key for
  the deployed app.

- **Supabase** (billing / usage): a spend cap or alert too. If the project is paused or
  over quota the whole app is down (sign-in included), not only the chat.

## What a visitor sees when something fails

Every failure has one shape, `{code, detail, retryable}` (src/api/errors.py), with plain
visitor text: limits, `budget_exhausted` (a provider is out of money: "paused", no Retry),
`unavailable` (outage / rate limit), `internal` (our bug or a rejected API key),
`interrupted` (cut off partway). Unhandled errors on any endpoint return the same shape
(503 for an outage, 500 otherwise), never a bare "Internal Server Error".

**Alert on these log lines** (monitoring, pre-deploy section 6): `PROVIDER BUDGET
EXHAUSTED` and `PROVIDER API KEY REJECTED`, both CRITICAL. They are logged even when the
fallback writer still answers (e.g. Anthropic out of credit, Gemini covering), so a
silent switch to the fallback doesn't go unnoticed.

## To check at deploy time (needs the real host; see also PREDEPLOY-WORKSTREAM-A.md "Before deploying")

- The visitor's IP is read from `X-Forwarded-For`, `TRUSTED_PROXY_HOPS` entries from the
  right (default 1 = App Runner). To confirm it after deploying: temporarily set
  `DEMO_CHAT_RATE=2/day`, send 3 chat messages from one machine, each with a different
  forged `X-Forwarded-For` header. The 3rd must get 429 `ip_limit` (if not, the API is
  trusting a forged entry: hops too high). THEN send one message from a different network
  (e.g. a phone on mobile data): it must be allowed (if not, every visitor shares the
  proxy's IP: hops too low, and the demo would lock everyone out after 40 messages).
  Fix `TRUSTED_PROXY_HOPS` if either fails. (~3 paid chats.)
- Instance count: the per-IP limit is per instance (N instances = up to N × 40/day per IP).
  The DB limits are shared, so the account cap and global ceiling are unaffected.
