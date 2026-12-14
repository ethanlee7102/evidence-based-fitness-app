-- Give back the chat unit of an answer that failed on our side (a provider out of
-- credit, an outage, a bug), so the visitor's "N of 10 left today" only counts answers
-- actually delivered. Only the ACCOUNT count: the global ceiling (api_usage_daily)
-- tracks spend, and a failed answer was still paid for (gate, retrieval, part of the
-- writer), so refunding it there would let failures run past the daily cost cap.
--
-- Uses today's row: a chat charged just before midnight and refunded just after
-- refunds the new day (a free question at worst). Never goes below zero.
create or replace function public.refund_chat_usage(p_user_id uuid)
returns void
language sql
security definer
set search_path = ''
as $$
    update public.api_usage_user_daily
    set chat_requests = chat_requests - 1
    where user_id = p_user_id and day = current_date and chat_requests > 0;
$$;

-- Only the backend (service_role) may call it: callable by clients, it would let
-- anyone reset any account's count.
revoke execute on function public.refund_chat_usage(uuid) from public, anon, authenticated;
grant execute on function public.refund_chat_usage(uuid) to service_role;
