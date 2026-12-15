import { Star, Trash2 } from 'lucide-react'
import type { WorkoutSummary } from '../types'
import { formatDuration, formatVolume } from '../utils/unitConversion'
import { useProfile } from '../../onboarding/hooks/useProfile'
import { useAuth, useIsGuest } from '../../auth/hooks'

interface WorkoutHistoryCardProps {
  workout: WorkoutSummary
  onView: (id: string) => void
  onResume: (id: string) => void
  onDelete: (id: string) => void
}

export function WorkoutHistoryCard({ workout, onView, onResume, onDelete }: WorkoutHistoryCardProps) {
  const { profile } = useProfile()
  const units = profile?.unitsPreference ?? 'metric'
  const { user } = useAuth()
  const isGuest = useIsGuest()
  // Guests may delete their OWN logged workouts, but the seeded demo history is
  // owned by the demo athlete, so hide delete there (it would 404 anyway).
  const canDelete = !isGuest || workout.user_id === user?.id

  const date = new Date(workout.started_at)
  const dateStr = date.toLocaleDateString('en-US', { weekday: 'short', month: 'short', day: 'numeric' })
  const timeStr = date.toLocaleTimeString('en-US', { hour: 'numeric', minute: '2-digit' })

  const isComplete = workout.completed_at !== null
  const open = () => (isComplete ? onView(workout.id) : onResume(workout.id))

  const figures = [
    `${workout.exercise_count} exercise${workout.exercise_count === 1 ? '' : 's'}`,
    `${workout.set_count} set${workout.set_count === 1 ? '' : 's'}`,
    workout.duration_seconds ? formatDuration(workout.duration_seconds) : null,
    workout.total_volume_kg > 0 ? formatVolume(workout.total_volume_kg, units) : null,
  ].filter(Boolean)

  return (
    <div className="group relative rounded-xl border border-line bg-surface p-4 transition-colors hover:border-line-strong">
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          {/* The whole card opens the workout: the button's ::after covers it */}
          <button
            type="button"
            onClick={open}
            className="text-left font-medium after:absolute after:inset-0 after:rounded-xl focus-visible:outline-none focus-visible:after:ring-2 focus-visible:after:ring-accent"
          >
            {dateStr}
            <span className="font-normal text-fg-3">{` · ${timeStr}`}</span>
            <span className="sr-only">{isComplete ? ', view workout' : ', resume workout'}</span>
          </button>
          <p className="mt-1 font-mono text-sm tabular-nums text-fg-2">{figures.join(' · ')}</p>
        </div>

        {/* relative: above the card-wide button */}
        <div className="relative flex shrink-0 items-center gap-1">
          {workout.rating != null && (
            <span
              className="mr-1 flex items-center gap-0.5 text-fg-2"
              role="img"
              aria-label={`Rated ${workout.rating} of 5`}
            >
              {Array.from({ length: workout.rating }, (_, i) => (
                <Star key={i} className="h-3 w-3 fill-current" strokeWidth={1.5} aria-hidden="true" />
              ))}
            </span>
          )}
          {!isComplete && (
            <>
              <span className="text-xs text-warning">In progress</span>
              <button
                type="button"
                onClick={() => onResume(workout.id)}
                className="rounded-lg px-3 py-1.5 text-sm font-medium text-accent-text transition-colors hover:bg-accent/10 hover:text-accent-text-hover"
              >
                Resume
              </button>
            </>
          )}
          {canDelete && (
            <button
              type="button"
              aria-label={`Delete workout from ${dateStr}`}
              onClick={() => onDelete(workout.id)}
              // Pointer devices show it on hover; touch screens always show it
              className="rounded-md p-2 text-fg-3 transition-[color,opacity] hover:text-negative focus-visible:opacity-100 group-hover:opacity-100 [@media(hover:hover)]:opacity-0"
            >
              <Trash2 className="h-4 w-4" strokeWidth={1.5} aria-hidden="true" />
            </button>
          )}
        </div>
      </div>
    </div>
  )
}
