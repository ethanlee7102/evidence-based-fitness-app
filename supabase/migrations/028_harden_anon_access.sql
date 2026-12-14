-- Pre-deploy security hardening (audit 2026-12-13).
--
-- 1. The `anon` role (a visitor who hasn't signed in, using the public publishable key)
--    needs no table access: the web app only calls Supabase Auth directly, and all data
--    goes through the API as the signed-in user (`authenticated`, guests included).
--    RLS already returned nothing to anon, but Supabase's default grants still let it
--    list every table through the GraphQL API. Revoke it, now and for future objects.
revoke all on all tables in schema public from anon;
revoke all on all sequences in schema public from anon;
alter default privileges for role postgres in schema public revoke all on tables from anon;
alter default privileges for role postgres in schema public revoke all on sequences from anon;
alter default privileges for role postgres in schema public revoke execute on functions from anon;
-- New functions also get EXECUTE for PUBLIC (which anon belongs to) from Postgres's
-- built-in, GLOBAL default; a per-schema default can only add to it, so the revoke has
-- to be global. Verified: a new function is then executable by authenticated and
-- service_role (Supabase's explicit defaults) but not anon. Still revoke per function
-- for SECURITY DEFINER functions only the backend should call (as 019/025/026 do).
alter default privileges for role postgres revoke execute on functions from public;

-- 2. handle_new_user() is the auth.users insert trigger (profile row for new accounts).
--    It was callable through /rest/v1/rpc/handle_new_user by anyone. A trigger fires
--    without the caller needing EXECUTE, so revoking it doesn't affect sign-ups.
revoke execute on function public.handle_new_user() from public, anon, authenticated;

-- 3. match_chunks: pin its search_path (Supabase advisor "function_search_path_mutable":
--    a caller-controlled search_path could resolve its unqualified names elsewhere).
--    `vector` and the corpus tables live in public. Only the backend calls it, with the
--    service-role client: a signed-in guest calling the RPC directly would bypass the
--    API's limits (and could ask for an expensive ef_search), so only service_role.
--    NOTE: ALTER FUNCTION ... SET is stored on the function; a later CREATE OR REPLACE
--    of match_chunks drops it, so a redefinition must repeat `set search_path = public`.
alter function public.match_chunks(vector, integer, double precision, text, integer)
    set search_path = public;
revoke execute on function public.match_chunks(vector, integer, double precision, text, integer)
    from public, anon, authenticated;
grant execute on function public.match_chunks(vector, integer, double precision, text, integer)
    to service_role;
