import type { WorkoutSummary } from '../types'
import { WorkoutHistoryCard } from './WorkoutHistoryCard'
import { Button } from '../../../shared/components/Button'

interface WorkoutHistoryListProps {
  workouts: WorkoutSummary[]
  /** a heading above the list; leave out when the page title already names it */
  title?: string
  isLoadingMore: boolean
  hasMore: boolean
  onLoadMore: () => void
  onView: (id: string) => void
  onResume: (id: string) => void
  onDelete: (id: string) => void
}

export function WorkoutHistoryList({
  workouts,
  title,
  isLoadingMore,
  hasMore,
  onLoadMore,
  onView,
  onResume,
  onDelete,
}: WorkoutHistoryListProps) {
  if (workouts.length === 0) {
    return null
  }

  return (
    <section>
      {title && <h2 className="mb-3 text-base font-medium text-fg-2">{title}</h2>}
      <ul className="space-y-3">
        {workouts.map((workout) => (
          <li key={workout.id}>
            <WorkoutHistoryCard workout={workout} onView={onView} onResume={onResume} onDelete={onDelete} />
          </li>
        ))}
      </ul>
      {hasMore && (
        <div className="pt-4 text-center">
          <Button variant="secondary" size="sm" onClick={onLoadMore} disabled={isLoadingMore}>
            {isLoadingMore ? 'Loading…' : 'Load more'}
          </Button>
        </div>
      )}
    </section>
  )
}
