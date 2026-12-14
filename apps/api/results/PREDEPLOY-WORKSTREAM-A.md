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

## Decisions for later sections

- Section 3: guests **can** log workouts, with a nudge to create an account so their logs
  are kept (user, 2026-12-13).

## Follow-ups

- Drop `bump_daily_chat_usage` (migration 019) once this backend is deployed everywhere.
- Old `api_usage_user_daily` rows are never deleted (one row per account per day). Anonymous
  accounts cascade away with the cleanup cron; consider a retention job for real accounts.
- The writer's 16,384-token output cap sets the worst-case cost per chat.

## Section 2: security — DONE (this commit)

Audited 2026-12-13. RLS was tested by acting as a real guest (and as a visitor who isn't
signed in) inside transactions that always rolled back, not just by reading policies.

**Holds up (no change needed)**
- RLS is on for every table. A guest can't read or change other users' workouts, chats,
  profiles, traces or routines; can't touch the shared demo data (update/delete/add
  exercise all refused); can't read the usage counters or call the usage functions; can
  log their own workouts. A visitor who isn't signed in sees no table data.
- Secrets: none in the repo or its full git history (`.env.example` = placeholders). The
  built frontend contains only the publishable Supabase key.
- Backend auth: ES256 pinned, audience + issuer checked; every user-data query uses the
  RLS-scoped client; every route except `/health` requires sign-in. Exercise search input
  is sanitised (and RLS applies anyway).
- Anonymous-user cleanup cron (migration 020): hourly, 2,934 successful runs; every user
  table cascades on delete. The `is_demo` lock (021) holds.
- Prompt injection: the writer has no tools and sees only the paper corpus + the
  visitor's own chat; answers render as Markdown without raw HTML. Worst case: a strange
  answer in the attacker's own chat.

**Fixed**
- **Video feature removed** (migration 027, owner-approved). Nothing used it any more, but
  a "Public can view videos" storage policy let anyone, even without signing in,
  download all 93 files (261 MB) in the `videos` bucket, and any signed-in account
  (guests included) could upload files of any size/type. The files (orphaned: their owner
  account no longer existed) and the bucket were deleted through the Storage API; the
  policies and the empty `videos` / `analyses` tables were dropped; dead code removed
  (`storage_service.py`, `schema/video.py`, shared `Video` type).
- **Hardening** (migration 028): the `anon` role (not signed in) lost all table access
  (now and for future tables), so it can't list tables through GraphQL either; new
  functions no longer get EXECUTE for PUBLIC (a global default for role postgres: the
  per-schema revoke alone didn't stop it, caught in review and verified with a probe
  function); `handle_new_user()` (a trigger) is no longer callable through the API;
  `match_chunks` has a fixed search_path and is callable by the service role only (a
  guest calling it directly would bypass the API's limits). Verified afterwards:
  guest sign-up still creates the profile, guests still see the demo data, the backend's
  paper search still works, a visitor who isn't signed in gets "permission denied".
- **Python dependencies**: floors raised past known advisories (pip-audit) for pyjwt,
  fastapi/starlette (0.168 / 1.10: a major Starlette upgrade), cryptography, urllib3,
  requests, anyio, h2, certifi, idna, python-dotenv; majors capped for starlette and
  pyjwt (no lock file yet). python-multipart removed (only the video upload used it);
  pytest 9.2 for dev/CI, pytest-asyncio dropped (unused). 425 tests pass from fresh
  CI-style installs on Python 3.11 (the Dockerfile's) and 3.13, and on the old venv; the
  real app boots and serves auth / usage / workouts / 429 / 422 + CORS correctly; the
  full `requirements.txt` resolves (a fresh install also gets the patched ingest stack:
  docling, pillow, torch, transformers). CI now runs on 3.11 and 3.13.
- **Dockerfile**: removed `libgl1-mesa-glx` (for the removed video feature's OpenCV; it
  doesn't exist in Debian bookworm, so the build would fail) and added
  `apps/api/.dockerignore`: without it `COPY . .` would bake `apps/api/.env` (all the
  API keys) and the local venvs into the image.
- **API docs switch**: `/docs`, `/redoc` and `/openapi.json` are off unless
  `API_DOCS_ENABLED=true` (fails closed: a deploy that forgets the variable is safe).
- **Frontend**: `react-router-dom` 6.30.3 had 7 advisories. Worktree B bumped it to
  6.30.6 (latest 6.x), which clears 3; the remaining 4 (a matchPath ReDoS, two open
  redirects, a constructor injection) are fixed only in v7. Accepted for now: the app
  only links to fixed internal paths. Upgrade to v7 later. The `ws` advisories are
  Node-only (Supabase realtime), not in the browser bundle.

**Left as is (with reasons)**
- Signed-in users (guests included) can see table *names* through GraphQL; the data is
  RLS-protected. Switching GraphQL off entirely was optional; not chosen.
- The `vector` extension lives in the public schema (advisor warning): moving it is
  disruptive for little gain.
- The usage tables have RLS with no policies: intended (backend-only, deny-all).

## Before deploying (we are not deploying yet: notes for then)

Environment variables for production:
- `CORS_ALLOWED_ORIGINS` = the real frontend origin (default is localhost only).
- `API_DOCS_ENABLED=false`.
- `TRUSTED_PROXY_HOPS` = 1 for App Runner; confirm with the check in `COST-LIMITS.md`.
- Leave `DEMO_DAILY_CHAT_CEILING` (100) and `DEMO_USER_DAILY_CHAT_LIMIT` (10) at their
  defaults unless you decide otherwise; set `OWNER_USER_ID` to your own account.
- API keys: `ANTHROPIC_API_KEY`, `GOOGLE_API_KEY`, `VOYAGE_API_KEY`, `SUPABASE_*`; ideally
  separate keys for the deployed app so they can be revoked without touching development.

Checks and alerts:
- The `X-Forwarded-For` check in `COST-LIMITS.md` (both halves).
- Alerts on the CRITICAL log lines `PROVIDER BUDGET EXHAUSTED` and `PROVIDER API KEY
  REJECTED` (pre-deploy section 6, monitoring).

Supabase settings (dashboard):
- Spend cap / usage alert (Organization → Billing).
- Authentication → Rate Limits: the anonymous sign-in limit (Supabase default: 30 per
  hour per IP). Each guest gets 10 questions, so a script that keeps creating guests is
  only held back by this, our 40/day per-IP limit and the 100/day global ceiling. Cost
  stays capped either way; the risk is someone using up the day's 100 questions so real
  visitors see "the demo has reached its daily limit". Supabase recommends CAPTCHA
  (Cloudflare Turnstile or hCaptcha) for anonymous sign-ins; worth adding if that
  happens, or before sharing the link widely.
- Authentication → Sign In / Providers → Email: "Prevent use of leaked passwords" (checks
  new passwords against HaveIBeenPwned). Supabase Pro plan and above only; only matters
  once real (non-guest) sign-ups are open.

Provider consoles: spend limits and alerts in Anthropic, Google and Voyage (checklist
in `COST-LIMITS.md`).

- Build the Docker image from a lock file (pip-tools / uv) as part of the slim serve
  image: requirements are floors with capped majors, not exact versions.

## After this branch merges
- Upgrade the shared venv (`apps/api/venv`, used by the main checkout): `pip install -U
  -r requirements-dev.txt`. It still has the old, vulnerable versions; this branch was
  tested in its own `apps/api/.venv` (Python 3.11).
- Add `API_DOCS_ENABLED=true` to the main checkout's `apps/api/.env` to keep `/docs`
  locally (it is now off by default).
- Worktree B: react-router 6.30.6 (done on feat/ui-polish), and the limit / "paused"
  notice styling.

## Known issues (pre-existing, not from this branch)
- `supabase db reset` fails on a fresh database: migrations 00001 and 001 both create
  the same policies without IF NOT EXISTS. 001 also inserts a *public* `videos` bucket
  (a public bucket serves files by URL whatever the policies say); 027 can't remove it
  because SQL can't delete buckets. Fix when convenient: delete 00001 (a duplicate of
  001) and drop the bucket insert from 001.
- `match_chunks` settings from 028 (search_path, service-role-only EXECUTE) are stored
  on the function: any `create or replace` must repeat them (noted in 023 and 028).
