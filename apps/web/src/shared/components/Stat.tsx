interface StatPanelProps {
  /** grid columns per breakpoint, e.g. "grid-cols-2 lg:grid-cols-4" */
  columns?: string
  children: React.ReactNode
}

/** One panel of figures; gap-px over a line-coloured backing draws the hairlines between cells */
export function StatPanel({ columns = 'grid-cols-2 lg:grid-cols-4', children }: StatPanelProps) {
  return (
    <dl className={`grid ${columns} gap-px overflow-hidden rounded-xl border border-line bg-line`}>{children}</dl>
  )
}

interface StatProps {
  label: string
  value: string | null
  note?: string | null
  /** figures are set in mono; words like "2 days ago" are not */
  figure?: boolean
}

export function Stat({ label, value, note, figure = true }: StatProps) {
  return (
    <div className="bg-surface p-4 sm:p-5 min-w-0">
      <dt className="text-sm text-fg-2">{label}</dt>
      <dd className={`mt-1 h-7 text-xl text-fg truncate ${figure ? 'font-mono tabular-nums' : ''}`}>
        {value ?? '-'}
      </dd>
      {note !== undefined && (
        <dd className="mt-1 font-mono text-xs tabular-nums text-fg-3 truncate min-h-4">{note}</dd>
      )}
    </div>
  )
}
