import { Bar, BarChart, CartesianGrid, Cell, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { chartTheme } from '../../../shared/chartTheme'
import { displayWeight, formatVolume, weightUnit } from '../../workouts/utils/unitConversion'
import { plural } from '../utils/weeks'
import type { WeekTotal } from '../utils/weeks'

type Units = 'metric' | 'imperial'

interface Point {
  label: string
  value: number
  volumeKg: number
  sessions: number
  isCurrent: boolean
}

const weekLabel = (d: Date) => d.toLocaleDateString(undefined, { month: 'short', day: 'numeric' })

/** 14000 -> "14k", 1500 -> "1.5k", 900 -> "900": axis ticks only, the tooltip has the full value */
function compact(n: number): string {
  return n >= 1000 ? `${+(n / 1000).toFixed(1)}k` : String(Math.round(n))
}

/**
 * Volume per training week. The current week carries the accent; past weeks
 * are neutral context. Weeks without training are drawn as empty slots.
 */
export function WeeklyVolumeChart({ weeks, units }: { weeks: WeekTotal[]; units: Units }) {
  const data: Point[] = weeks.map((w) => ({
    label: weekLabel(w.start),
    value: displayWeight(w.volumeKg, units),
    volumeKg: w.volumeKg,
    sessions: w.sessions,
    isCurrent: w.isCurrent,
  }))

  const summary = data
    .map((p) => `Week of ${p.label}: ${formatVolume(p.volumeKg, units)}, ${plural(p.sessions, 'session')}`)
    .join('; ')

  return (
    <div className="h-56 sm:h-64" role="img" aria-label={`Weekly volume in ${weightUnit(units)}. ${summary}`}>
      <ResponsiveContainer width="100%" height="100%">
        <BarChart accessibilityLayer={false} data={data} margin={{ top: 4, right: 0, bottom: 0, left: 0 }} barCategoryGap="24%">
          <CartesianGrid vertical={false} stroke={chartTheme.grid} />
          <XAxis
            dataKey="label"
            tick={{ fontSize: 11, fill: chartTheme.tick, fontFamily: chartTheme.fontMono }}
            tickLine={false}
            axisLine={{ stroke: chartTheme.axis }}
            interval="preserveStartEnd"
            minTickGap={16}
          />
          <YAxis
            tick={{ fontSize: 11, fill: chartTheme.tick, fontFamily: chartTheme.fontMono }}
            tickLine={false}
            axisLine={false}
            tickFormatter={compact}
            width={40}
          />
          <Tooltip
            cursor={{ fill: chartTheme.cursor }}
            content={({ active, payload }) => {
              const p = active && payload?.[0] ? (payload[0].payload as Point) : null
              if (!p) return null
              return (
                <div className="rounded-lg border border-line-strong bg-raised px-3 py-2 text-xs shadow-overlay">
                  <p className="text-fg-2">Week of {p.label}</p>
                  <p className="mt-1 font-mono tabular-nums text-fg">
                    {formatVolume(p.volumeKg, units)}
                    <span className="text-fg-3">
                      {' · '}
                      {plural(p.sessions, 'session')}
                    </span>
                  </p>
                </div>
              )
            }}
          />
          <Bar dataKey="value" radius={[4, 4, 0, 0]} isAnimationActive={false}>
            {data.map((p) => (
              <Cell key={p.label} fill={p.isCurrent ? chartTheme.series : chartTheme.seriesMuted} />
            ))}
          </Bar>
        </BarChart>
      </ResponsiveContainer>
    </div>
  )
}
