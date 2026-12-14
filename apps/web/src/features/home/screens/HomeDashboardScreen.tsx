import { useMemo, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { ChevronRight } from 'lucide-react'
import { useProfile } from '../../onboarding/hooks'
import { PlateDiagram } from '../../workouts/components/PlateDiagram'
import { WorkoutDetailModal } from '../../workouts/components/WorkoutDetailModal'
import { displayWeight, formatVolume, weightUnit } from '../../workouts/utils/unitConversion'
import { loadout } from '../../workouts/utils/plates'
import { WeeklyVolumeChart } from '../components/WeeklyVolumeChart'
import { useLatestTopSet, useRecentTraining } from '../hooks'
import type { TopSet } from '../hooks'
import { plural, relativeDay, weeklyTotals, WEEKS_SHOWN } from '../utils/weeks'

type Units = 'metric' | 'imperial'

export function HomeDashboardScreen() {
  const navigate = useNavigate()
  const { profile } = useProfile()
  const units: Units = profile?.unitsPreference ?? 'metric'
  const { workouts, isLoading, error } = useRecentTraining()
  const { topSet, isLoading: topSetLoading } = useLatestTopSet(workouts, !isLoading)
  const [viewWorkoutId, setViewWorkoutId] = useState<string | null>(null)

  const weeks = useMemo(() => weeklyTotals(workouts), [workouts])
  const thisWeek = weeks[weeks.length - 1]
  const lastWeek = weeks[weeks.length - 2]
  const totalVolume = useMemo(() => weeks.reduce((s, w) => s + w.volumeKg, 0), [weeks])
  const latest = workouts[0]
  const recent = workouts.slice(0, 5)
  const isEmpty = !isLoading && !error && workouts.length === 0
  // Hold the card's column while it may still appear, so the grid doesn't reflow
  const showTopSet = Boolean(topSet) || (topSetLoading && !isEmpty && !error)

  return (
    <div className="max-w-5xl mx-auto">
      <header className="flex items-start justify-between gap-4 mb-8">
        <div>
          <h1 className="text-3xl font-medium">Your training</h1>
          <p className="text-fg-2 mt-1">Last {WEEKS_SHOWN} weeks</p>
        </div>
        <button
          type="button"
          onClick={() => navigate('/dashboard/workouts')}
          className="shrink-0 inline-flex items-center h-10 px-4 rounded-lg bg-accent hover:bg-accent-hover text-white font-medium transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent-text"
        >
          Log workout
        </button>
      </header>

      {error && (
        <p role="alert" className="mb-6 text-sm text-negative">
          Could not load your workouts. {error}
        </p>
      )}

      {/* Compact stats: one panel, four figures */}
      {/* gap-px over a line-coloured backing draws the hairlines between cells */}
      <dl className="grid grid-cols-2 lg:grid-cols-4 gap-px overflow-hidden rounded-xl border border-line bg-line">
        <Stat
          label="Sessions this week"
          value={isLoading ? null : String(thisWeek.sessions)}
          note={isLoading ? null : `${lastWeek.sessions} last week`}
        />
        <Stat
          label="Volume this week"
          value={isLoading ? null : formatVolume(thisWeek.volumeKg, units)}
          note={isLoading ? null : `${formatVolume(lastWeek.volumeKg, units)} last week`}
        />
        <Stat
          label="Last session"
          figure={false}
          value={isLoading ? null : latest ? relativeDay(latest.started_at) : 'None yet'}
          note={isLoading || !latest ? null : plural(latest.set_count, 'set')}
        />
        <Stat
          label={`${WEEKS_SHOWN}-week volume`}
          value={isLoading ? null : formatVolume(totalVolume, units)}
          note={isLoading ? null : plural(workouts.length, 'session')}
        />
      </dl>

      {/* The one chart */}
      <section className="mt-6 rounded-xl border border-line bg-surface p-5 sm:p-6">
        <div className="flex items-baseline justify-between gap-4 mb-4">
          <h2 className="text-base font-medium">Weekly volume</h2>
          <p className="text-xs text-fg-3">{weightUnit(units)} lifted, Monday to Sunday</p>
        </div>
        {isLoading ? (
          <div className="h-56 sm:h-64" role="status" aria-label="Loading weekly volume" />
        ) : isEmpty ? (
          <div className="h-56 sm:h-64 flex flex-col items-center justify-center text-center">
            <p className="text-fg">No sessions in the last {WEEKS_SHOWN} weeks</p>
            <p className="mt-1 text-sm text-fg-2">Log a workout and your weekly volume shows up here</p>
          </div>
        ) : (
          <WeeklyVolumeChart weeks={weeks} units={units} />
        )}
      </section>

      <div className={`mt-6 grid gap-6 ${showTopSet ? 'lg:grid-cols-[3fr_2fr]' : ''}`}>
        <section className="rounded-xl border border-line bg-surface p-5 sm:p-6">
          <div className="flex items-baseline justify-between mb-2">
            <h2 className="text-base font-medium">Recent sessions</h2>
            {recent.length > 0 && (
              <button
                type="button"
                onClick={() => navigate('/dashboard/workouts/history')}
                className="text-sm text-accent-text hover:text-accent-text-hover transition-colors"
              >
                View all
              </button>
            )}
          </div>

          {isLoading ? (
            <p className="py-3 text-sm text-fg-3">Loading</p>
          ) : recent.length === 0 ? (
            <p className="py-3 text-sm text-fg-2">Sessions you finish are listed here</p>
          ) : (
            <ul className="-mx-2 divide-y divide-line">
              {recent.map((w) => (
                <li key={w.id}>
                  <button
                    type="button"
                    onClick={() => setViewWorkoutId(w.id)}
                    className="w-full h-14 px-2 rounded-md flex items-center gap-3 text-left hover:bg-raised transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent-text"
                  >
                    <span className="block min-w-0 flex-1">
                      <span className="block text-sm font-medium text-fg">
                        {new Date(w.started_at).toLocaleDateString(undefined, {
                          weekday: 'short',
                          month: 'short',
                          day: 'numeric',
                        })}
                      </span>
                      <span className="block text-xs text-fg-2 truncate">
                        {plural(w.exercise_count, 'exercise')} · {plural(w.set_count, 'set')}
                        {w.rating ? ` · rated ${w.rating}/5` : ''}
                      </span>
                    </span>
                    <span className="font-mono text-sm tabular-nums text-fg-2">
                      {formatVolume(w.total_volume_kg, units)}
                    </span>
                    <ChevronRight className="w-4 h-4 text-fg-3" strokeWidth={1.5} aria-hidden="true" />
                  </button>
                </li>
              ))}
            </ul>
          )}
        </section>

        {topSet ? (
          <TopSetCard topSet={topSet} units={units} />
        ) : showTopSet ? (
          <section
            className="rounded-xl border border-line bg-surface min-h-48"
            role="status"
            aria-label="Loading your latest top set"
          />
        ) : null}
      </div>

      {viewWorkoutId && (
        <WorkoutDetailModal workoutId={viewWorkoutId} onClose={() => setViewWorkoutId(null)} />
      )}
    </div>
  )
}

interface StatProps {
  label: string
  value: string | null
  note: string | null
  /** figures are set in mono; words like "2 days ago" are not */
  figure?: boolean
}

function Stat({ label, value, note, figure = true }: StatProps) {
  return (
    <div className="bg-surface p-4 sm:p-5 min-w-0">
      <dt className="text-sm text-fg-2">{label}</dt>
      <dd className={`mt-1 h-7 text-xl text-fg truncate ${figure ? 'font-mono tabular-nums' : ''}`}>
        {value ?? '-'}
      </dd>
      <dd className="mt-1 font-mono text-xs tabular-nums text-fg-3 truncate min-h-4">{note}</dd>
    </div>
  )
}

/** The latest barbell top set with its plates: the dashboard's one object */
function TopSetCard({ topSet, units }: { topSet: TopSet; units: Units }) {
  const date = new Date(topSet.startedAt).toLocaleDateString(undefined, { month: 'short', day: 'numeric' })
  const load = loadout(topSet.weightKg, units)
  return (
    <section className="rounded-xl border border-line bg-surface p-5 sm:p-6 flex flex-col">
      <div className="flex items-baseline justify-between gap-4">
        <h2 className="text-base font-medium truncate">{topSet.exerciseName}</h2>
        <p className="shrink-0 text-xs text-fg-3">Top set · {date}</p>
      </div>
      <p className="mt-4 font-mono text-3xl tabular-nums text-fg">
        {displayWeight(topSet.weightKg, units)} {weightUnit(units)}
        <span className="text-fg-2"> × {topSet.reps}</span>
      </p>
      {load && (
        <div className="mt-auto pt-6">
          <PlateDiagram totalKg={topSet.weightKg} units={units} size="lg" />
          <p className="mt-2 font-mono text-xs tabular-nums text-fg-3">
            {load.plates.join(' + ')} {load.system.unit} a side on a {load.system.bar} {load.system.unit} bar
          </p>
        </div>
      )}
    </section>
  )
}
