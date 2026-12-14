-- A saved guest always goes through onboarding (fixes 032).
--
-- 032 only reset the profile while its name was still the 'Guest Lifter' placeholder.
-- A guest can change their own profile (RLS allows it), and one who renamed themselves
-- skipped onboarding on saving, keeping the placeholder goal and experience level
-- (018/029) as if they had chosen them. Guests never go through real onboarding, so
-- every saved guest does it now; a name they chose themselves is kept.

create or replace function public.reset_profile_for_saved_guest()
returns trigger
language plpgsql
security definer
set search_path = ''
as $$
begin
    update public.profiles
    set onboarding_completed = false,
        onboarding_completed_at = null,
        display_name = nullif(display_name, 'Guest Lifter'),
        experience_level = null,
        goal = null
    where id = new.id;
    return new;
end;
$$;

-- create or replace keeps the grants, but restate them so this file stands alone.
revoke execute on function public.reset_profile_for_saved_guest() from public, anon, authenticated;
