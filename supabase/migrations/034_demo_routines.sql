-- Demo routines: every guest starts with the demo athlete's four-day split as routines.
--
-- The templates are routines owned by the demo athlete with is_demo = true, written by
-- scripts/seed_demo_workouts.py from the same split as the demo history (so a routine's
-- "Previous" column fills from that history). They stay private to the demo athlete:
-- the routines RLS policies only show users their own rows. Each guest gets plain copies
-- at sign-up, so they can start, edit and delete them like routines of their own; the
-- anon-cleanup cron (020) removes them with the guest (routines cascade on user delete).
-- Same pattern as the example chat (029).

alter table public.routines
    add column if not exists is_demo boolean not null default false;

-- The sign-up trigger looks up the templates on every guest sign-in.
create index if not exists routines_demo_templates_idx
    on public.routines (created_at)
    where is_demo;

-- Copy the template routines (with their exercises and target sets) to one user.
-- The list shows newest first, so the copies get created_at a second apart in reverse:
-- the first template (Upper A) comes out on top.
create or replace function public.copy_demo_routines(p_user uuid)
returns void
language plpgsql
security definer
set search_path = ''
as $$
declare
    v_template record;
    v_exercise record;
    v_routine uuid;
    v_routine_exercise uuid;
begin
    for v_template in
        select id, name, row_number() over (order by created_at, id) as ord
        from public.routines
        where is_demo
        order by created_at, id
    loop
        insert into public.routines (user_id, name, created_at, updated_at)
        values (
            p_user, v_template.name,
            now() - make_interval(secs => v_template.ord),
            now() - make_interval(secs => v_template.ord)
        )
        returning id into v_routine;

        for v_exercise in
            select id, exercise_id, sort_order, rest_timer_seconds, notes
            from public.routine_exercises
            where routine_id = v_template.id
            order by sort_order
        loop
            insert into public.routine_exercises (routine_id, exercise_id, sort_order, rest_timer_seconds, notes)
            values (v_routine, v_exercise.exercise_id, v_exercise.sort_order,
                    v_exercise.rest_timer_seconds, v_exercise.notes)
            returning id into v_routine_exercise;

            insert into public.routine_sets (routine_exercise_id, set_number, target_reps, set_type)
            select v_routine_exercise, s.set_number, s.target_reps, s.set_type
            from public.routine_sets s
            where s.routine_exercise_id = v_exercise.id;
        end loop;
    end loop;
end;
$$;

-- Only the trigger below (and this migration's backfill) call it; never the API (028).
revoke execute on function public.copy_demo_routines(uuid) from public, anon, authenticated;

-- 029's trigger, plus the routine copy. Like the chat copy, a failed copy must never block
-- the guest's sign-in, so it runs in its own block and only logs a warning.
create or replace function public.handle_new_user()
returns trigger
language plpgsql
security definer
set search_path = ''
as $$
declare
    v_template record;
    v_session uuid;
begin
    if new.is_anonymous then
        insert into public.profiles (
            id, display_name, experience_level, goal,
            onboarding_completed, onboarding_completed_at
        )
        values (
            new.id, 'Guest Lifter', 'intermediate', 'build_muscle',
            true, now()
        );

        begin
            for v_template in
                select id, title from public.chat_sessions where is_demo order by created_at
            loop
                insert into public.chat_sessions (user_id, title, is_example)
                values (new.id, v_template.title, true)
                returning id into v_session;

                insert into public.chat_messages (session_id, role, content, citations, created_at)
                select v_session, m.role, m.content, m.citations,
                       now() - interval '1 hour'
                         + make_interval(secs => row_number() over (order by m.created_at))
                from public.chat_messages m
                where m.session_id = v_template.id;
            end loop;
        exception when others then
            raise warning 'handle_new_user: example chat copy failed for %: %', new.id, sqlerrm;
        end;

        begin
            perform public.copy_demo_routines(new.id);
        exception when others then
            raise warning 'handle_new_user: demo routine copy failed for %: %', new.id, sqlerrm;
        end;
    else
        insert into public.profiles (id)
        values (new.id);
    end if;
    return new;
end;
$$;

-- 028: a trigger function must not be callable through the API.
revoke execute on function public.handle_new_user() from public, anon, authenticated;

-- Guests who signed up before this migration get the routines too, unless they already
-- have any (theirs or an earlier copy). A no-op until the seed script has written the
-- templates; after seeding, run once more:  select public.backfill_demo_routines();
create or replace function public.backfill_demo_routines()
returns integer
language plpgsql
security definer
set search_path = ''
as $$
declare
    v_user uuid;
    v_count integer := 0;
begin
    if not exists (select 1 from public.routines where is_demo) then
        return 0;
    end if;
    for v_user in
        select u.id
        from auth.users u
        where u.is_anonymous
          and not exists (select 1 from public.routines r where r.user_id = u.id)
    loop
        perform public.copy_demo_routines(v_user);
        v_count := v_count + 1;
    end loop;
    return v_count;
end;
$$;

revoke execute on function public.backfill_demo_routines() from public, anon, authenticated;

select public.backfill_demo_routines();
