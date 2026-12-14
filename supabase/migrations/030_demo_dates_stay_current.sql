-- Keep the demo athlete's training history current.
--
-- The demo workouts (migration 017) were dated May-August 2026, so the guest dashboard
-- looked abandoned ("last workout: Aug 7"). A daily job moves them forward so the most
-- recent one is always within the past week.
--
-- It shifts by whole WEEKS only, so the weekly pattern (which weekdays are trained) is
-- unchanged, and never into the future: the latest workout lands between 7 days ago and
-- yesterday. When the data is already current it changes nothing, so running it more
-- than once is harmless.

create or replace function public.shift_demo_dates()
returns integer
language plpgsql
security definer
set search_path = ''
as $$
declare
    v_latest date;
    v_shift interval;
begin
    select max(started_at)::date into v_latest from public.workouts where is_demo;
    if v_latest is null then
        return 0;
    end if;

    -- whole weeks between the latest workout and yesterday
    v_shift := make_interval(weeks => ((current_date - 1) - v_latest) / 7);
    if v_shift <= interval '0' then
        return 0;
    end if;

    update public.workout_sets s
    set completed_at = s.completed_at + v_shift,
        created_at = s.created_at + v_shift
    from public.workout_exercises we
    join public.workouts w on w.id = we.workout_id
    where s.workout_exercise_id = we.id and w.is_demo;

    update public.workouts
    set started_at = started_at + v_shift,
        completed_at = completed_at + v_shift,
        created_at = created_at + v_shift
    where is_demo;

    return extract(day from v_shift)::integer;
end;
$$;

-- Only the scheduled job (runs as postgres) calls it.
revoke execute on function public.shift_demo_dates() from public, anon, authenticated;

select cron.schedule('shift-demo-dates', '5 0 * * *', 'select public.shift_demo_dates()');

-- Bring the data current now instead of waiting for the first run.
select public.shift_demo_dates();
