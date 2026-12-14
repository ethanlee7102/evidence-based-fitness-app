-- Lock the demo athlete account (security fix, 2026-12-13).
--
-- apps/api/scripts/seed_demo_workouts.py created this account with a hard-coded
-- password, and the repository is public, so anyone could sign in as the owner of the
-- demo workouts and (since 029) the example chat copied to every new guest. The account
-- never needs to sign in: the seed script writes with the service role, and guests read
-- its demo rows through RLS policies that don't depend on the owner signing in.
--
-- Ban it (a banned account can't sign in or refresh a token). Its password was also
-- replaced with a random one that isn't stored anywhere (Supabase admin API, done once;
-- the old one stays in git history but no longer works), and the seed script no longer
-- sets a known password. 029 additionally makes the template read-only to its owner.
-- A finite far-future date, NOT 'infinity': the Supabase Auth server can't read an
-- infinite timestamp, and any request that loads this user (the admin user list, the
-- dashboard's Users page) then fails with "Database error finding users".
update auth.users
set banned_until = '2999-12-31 00:00:00+00'
where email = 'demo-athlete@evidence-fitness.internal';
