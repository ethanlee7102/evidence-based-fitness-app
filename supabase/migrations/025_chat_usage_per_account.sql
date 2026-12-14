-- Per-account daily chat cap for the public demo, checked together with the global
-- daily ceiling (migration 019) in one atomic call.
--
-- Why per account: the global ceiling bounds the total bill, but one visitor could
-- still spend the whole day's budget. The per-IP throttle is in-memory and
-- best-effort, so the per-account count lives in the DB. Anonymous accounts can be
-- rotated, which is why the IP throttle and the global ceiling stay as well.

create table public.api_usage_user_daily (
    user_id uuid not null references auth.users (id) on delete cascade,
    day date not null default current_date,
    chat_requests integer not null default 0 check (chat_requests >= 0),
    primary key (user_id, day)
);

-- RLS on, no policies: only the service-role backend (which bypasses RLS) touches
-- this table. anon/authenticated get deny-all (defense in depth).
alter table public.api_usage_user_daily enable row level security;

-- Charge one chat to p_user_id IFF both the account's and today's global count are
-- under their limits. Both counters move together or neither does, so a request
-- refused by the global ceiling doesn't cost the visitor one of their questions.
-- Row locks are always taken in the same order (account row, then the global row),
-- so concurrent callers serialize without deadlocks; at most p_user_limit chats per
-- account and p_global_limit chats in total succeed per day.
--   reason: null when allowed, else 'user_limit' or 'global_limit'.
--   used:   the account's count after this call.
--   resets_at: the next midnight in the database's time zone, when both counts reset.
create or replace function public.bump_chat_usage(
    p_user_id uuid,
    p_user_limit integer,
    p_global_limit integer
)
returns table (allowed boolean, reason text, used integer, resets_at timestamptz)
language plpgsql
security definer
set search_path = ''
as $$
declare
    v_user integer;
    v_global integer;
    v_resets timestamptz := date_trunc('day', now()) + interval '1 day';
begin
    insert into public.api_usage_user_daily (user_id, day)
    values (p_user_id, current_date)
    on conflict do nothing;

    select u.chat_requests into v_user
    from public.api_usage_user_daily u
    where u.user_id = p_user_id and u.day = current_date
    for update;

    if v_user >= p_user_limit then
        return query select false, 'user_limit'::text, v_user, v_resets;
        return;
    end if;

    insert into public.api_usage_daily (day)
    values (current_date)
    on conflict do nothing;

    select g.chat_requests into v_global
    from public.api_usage_daily g
    where g.day = current_date
    for update;

    if v_global >= p_global_limit then
        return query select false, 'global_limit'::text, v_user, v_resets;
        return;
    end if;

    update public.api_usage_daily
    set chat_requests = chat_requests + 1
    where day = current_date;

    update public.api_usage_user_daily
    set chat_requests = chat_requests + 1
    where user_id = p_user_id and day = current_date;

    return query select true, null::text, v_user + 1, v_resets;
end;
$$;

-- Today's usage for the "N of 10 left today" display. Read-only.
--   resets_at: the next midnight in the database's time zone, when both counts reset.
create or replace function public.get_chat_usage(p_user_id uuid)
returns table (used integer, global_used integer, resets_at timestamptz)
language sql
stable
security definer
set search_path = ''
as $$
    select
        coalesce((select u.chat_requests from public.api_usage_user_daily u
                  where u.user_id = p_user_id and u.day = current_date), 0),
        coalesce((select g.chat_requests from public.api_usage_daily g
                  where g.day = current_date), 0),
        date_trunc('day', now()) + interval '1 day';
$$;

-- Only the backend (service_role) may call these: the functions take a user id as
-- an argument, so callable by clients they would let anyone charge or read any account.
revoke execute on function public.bump_chat_usage(uuid, integer, integer)
    from public, anon, authenticated;
grant execute on function public.bump_chat_usage(uuid, integer, integer) to service_role;
revoke execute on function public.get_chat_usage(uuid)
    from public, anon, authenticated;
grant execute on function public.get_chat_usage(uuid) to service_role;

-- bump_daily_chat_usage (migration 019) is superseded by bump_chat_usage. It is kept
-- until this backend is deployed everywhere; drop it in a later migration.
