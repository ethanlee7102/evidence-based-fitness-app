# Pre-deploy checklist, workstream A (security + cost)

Branch `fix/security-cost` (worktree `.claude/worktrees/security`). Scope: sections 1 and 2
of the pre-deploy checklist in `results/eval_v3/HANDOFF.md`, plus the demo-security parts
of section 3. Worktree B (`feat/ui-polish`) owns the UI styling.

Process (user, 2026-12-13): plan each section and wait for a go; before each commit run a
reviewer agent, check its findings (needed? breaks anything?), fix, then commit.

## Section 1: cost protection — DONE (commit e0c8be9)

Decided with the user:
- Global daily ceiling **100/day** (was 500).
- Per-account daily cap **10/day**, counted in the DB (migration 025:
  `api_usage_user_daily`, `bump_chat_usage`, `get_chat_usage`, service-role only). Charged
  atomically with the global count, so a message refused by the ceiling costs the visitor
  nothing.
- **Every message counts, small talk included.** I first proposed leaving small talk out
  of the global count, then reversed it: the gate and the retrieval started alongside it
  are paid calls, so leaving them out would leave a path with no hard cap.

Also:
- The per-IP limit read the *first* `X-Forwarded-For` entry, which the client writes and
  can forge. It now reads from the right (`TRUSTED_PROXY_HOPS`, default 1 for App Runner).
  Its unit is only taken once a chat is charged, so refused retries don't drain a shared
  IP's budget.
- Limits are checked before a new chat session is created (no empty "New Chat" left
  behind when the first message is refused).
- `GET /chat/usage`, plus usage in the SSE `done` event, for "N of 10 left today".
- `COST-LIMITS.md`: the limits, cost per chat, the most the demo can cost per day, the
  provider-console checklist and the checks to run at deploy time.

**The most the demo can cost per day:** ~$4-9 typical, ~$20 worst case (100 chats x ~$0.20
when every answer hits the writer's 16,384-token output cap). Lowering that cap is a
quality decision; left unchanged.

Reviewer findings fixed: refused retries consumed the IP budget; the deploy-time IP check
could miss a hop count that is too low; the owner test didn't prove the owner skips limits.

## Honest errors — DONE (commit d50f058)

The user asked that running out of money or hitting a limit never looks like a bug to a
visitor. Wording approved by the user.

- One shape everywhere: `{code, detail, retryable}` (`src/api/errors.py`). Codes:
  `user_limit`, `global_limit`, `ip_limit`, `budget_exhausted` (not retryable);
  `unavailable`, `internal`, `interrupted` (retryable). Client-side: `network`, `history`.
- Providers raise `ProviderError` (`src/core/provider_errors.py`), classified as budget /
  account (bad key) / unavailable / error.
- A failed answer is refunded to the visitor's **account** count (migration 026), but not
  to the global ceiling: it was still paid for.
- CRITICAL log lines to alert on: `PROVIDER BUDGET EXHAUSTED`, `PROVIDER API KEY REJECTED`.
  They are logged even when the fallback writer hides the failure from the visitor.
- An ASGI middleware inside CORS turns any crash into a JSON 500/503. 422s become a plain
  sentence ("please keep it under 2,000 characters").
- A failed follow-up rewrite now searches with the question as asked instead of failing.
- Web (logic only): `useChat` exposes `error` and `usage`; Retry shows only when
  `retryable`; a dropped stream is reported as `interrupted`.
- Checked in the browser: hitting the limit shows the honest text, no Retry, no empty chat.

Reviewer findings fixed:
- Refunding the global count let failures run past the cost cap.
- Gemini's ordinary 429 mentions "billing" and would have read as "budget used up".
- Postgres SQLSTATE codes (e.g. RLS denial 42501) were treated as outages.
- A read error after `done` turned a delivered answer into a "connection" error.
- An exhausted Anthropic budget behind a working fallback never alerted.
- A Gemini outage broke every follow-up question.

## Database

Migrations 025 and 026 are **applied to the live Supabase project**. Intermediate versions
were applied while testing; the live functions match the final migration files. Each was
tested in a rolled-back transaction and checked so that only `service_role` can execute it.

## Coordination with worktree B

Agreed by message:
- A owns the logic in `chatService.ts` / `useChat.ts`, and changes only 2 expressions in
  `ChatScreen.tsx`.
- After both branches merge, B styles the calm limit / "paused" notice, the "N of 10 left"
  indicator and the no-questions-left input.

## Still for the user

- Spend limits and alerts in the Anthropic, Google, Voyage and Supabase consoles
  (checklist in `COST-LIMITS.md`).
- At deploy: the `X-Forwarded-For` check (`COST-LIMITS.md`), and alerts on the two
  CRITICAL log lines (pre-deploy section 6, monitoring).

## Decisions for later sections

- Section 3: guests **can** log workouts, with a nudge to create an account so their logs
  are kept (user, 2026-12-13).

## Follow-ups

- Drop `bump_daily_chat_usage` (migration 019) once this backend is deployed everywhere.
- Old `api_usage_user_daily` rows are never deleted (one row per account per day). Anonymous
  accounts cascade away with the cleanup cron; consider a retention job for real accounts.
- The writer's 16,384-token output cap sets the worst-case cost per chat.

## Section 2: security — IN PROGRESS
