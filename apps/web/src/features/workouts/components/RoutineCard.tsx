import { Play, Pencil, Copy, Trash2 } from 'lucide-react'
import type { RoutineSummary } from '../types'
import { Menu } from '../../../shared/components'

interface RoutineCardProps {
  routine: RoutineSummary
  onStart: (id: string) => void
  onEdit: (id: string) => void
  onDuplicate: (id: string) => void
  onDelete: (id: string) => void
}

function formatRelativeTime(dateStr: string | null): string {
  if (!dateStr) return 'Never used'
  const diff = Date.now() - new Date(dateStr).getTime()
  const days = Math.floor(diff / 86400000)
  if (days === 0) return 'Used today'
  if (days === 1) return 'Used yesterday'
  if (days < 7) return `Used ${days} days ago`
  if (days < 30) return `Used ${Math.floor(days / 7)} week${days < 14 ? '' : 's'} ago`
  return `Used ${Math.floor(days / 30)} month${days < 60 ? '' : 's'} ago`
}

export function RoutineCard({ routine, onStart, onEdit, onDuplicate, onDelete }: RoutineCardProps) {
  return (
    <div className="rounded-xl border border-line bg-surface p-4 transition-colors hover:border-line-strong">
      <div className="flex items-start justify-between gap-2">
        <div className="min-w-0 flex-1">
          <h3 className="truncate font-medium">{routine.name}</h3>
          <p className="mt-0.5 font-mono text-sm tabular-nums text-fg-2">
            {routine.exercise_count} exercises · {routine.total_sets} sets
          </p>
          <p className="mt-2 text-xs text-fg-3">
            {formatRelativeTime(routine.last_used_at)}
            {routine.use_count > 0 && ` · ${routine.use_count} time${routine.use_count !== 1 ? 's' : ''} in all`}
          </p>
        </div>

        <div className="flex shrink-0 items-center gap-1">
          <button
            type="button"
            onClick={() => onStart(routine.id)}
            aria-label={`Start ${routine.name}`}
            className="flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-sm font-medium text-accent-text transition-colors hover:bg-accent/10 hover:text-accent-text-hover"
          >
            <Play className="h-3.5 w-3.5" strokeWidth={1.5} aria-hidden="true" />
            Start
          </button>
          <Menu
            label={`Options for ${routine.name}`}
            items={[
              { label: 'Edit', icon: Pencil, onSelect: () => onEdit(routine.id) },
              { label: 'Duplicate', icon: Copy, onSelect: () => onDuplicate(routine.id) },
              { label: 'Delete', icon: Trash2, destructive: true, onSelect: () => onDelete(routine.id) },
            ]}
          />
        </div>
      </div>
    </div>
  )
}
