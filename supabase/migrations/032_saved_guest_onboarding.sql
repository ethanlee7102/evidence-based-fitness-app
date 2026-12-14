-- A guest who saves their progress goes through onboarding.
--
-- Guests get a placeholder profile that is already marked complete (handle_new_user,
-- latest in 029: "Guest Lifter", intermediate, build_muscle), so they skip onboarding. When a guest
-- keeps their account (Google linked, or an email + password added: the same user id,
-- is_anonymous turns false), that placeholder would otherwise become their real profile.
-- Clear the placeholder values and mark onboarding as not done, so the app's onboarding
-- guard sends them through it next (it fills in name, goal, experience and the rest).
-- Their own workouts and chats are untouched (the shared demo workouts are visible to
-- guests only, so they disappear). Only a profile still holding the guest placeholder is
-- reset: a guest who really filled in onboarding keeps their answers.
--
-- Fires only on the guest -> permanent change, whichever way it happens.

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
        display_name = null,
        experience_level = null,
        goal = null
    where id = new.id
      and display_name = 'Guest Lifter';
    return new;
end;
$$;

-- A trigger fires without the caller needing EXECUTE; nobody should call it via the API.
revoke execute on function public.reset_profile_for_saved_guest() from public, anon, authenticated;

drop trigger if exists on_guest_saved on auth.users;
create trigger on_guest_saved
    after update of is_anonymous on auth.users
    for each row
    when (old.is_anonymous and not new.is_anonymous)
    execute function public.reset_profile_for_saved_guest();
