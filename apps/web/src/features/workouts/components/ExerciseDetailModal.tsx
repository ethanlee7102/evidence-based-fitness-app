import { useId } from 'react'
import { useQuery } from '@tanstack/react-query'
import { X } from 'lucide-react'
import { useQueryScope } from '../../../shared/query'
import { Loading, ModalDialog } from '../../../shared/components'
import { useProfile } from '../../onboarding/hooks/useProfile'
import { displayWeight, weightUnit } from '../utils/unitConversion'
import { exerciseDetailQuery, exerciseStatsQuery } from '../queries'
import {
  ResponsiveContainer,
  LineChart,
  Line,
  XAxis,
  YAxis,
  Tooltip,
  CartesianGrid,
} from 'recharts'
import { chartTheme } from '../../../shared/chartTheme'

interface ExerciseDetailModalProps {
  exerciseId: string
  onClose: () => void
}

const ACTIVATION_CONFIG: Record<string, { label: string; color: string; dot: string }> = {
  // An ordered scale, so one hue in steps (not category or status colours).
  maximum: { label: 'Maximum', color: 'text-accent-text', dot: 'bg-accent-text' },
  high: { label: 'High', color: 'text-accent-text/80', dot: 'bg-accent-text/70' },
  medium: { label: 'Medium', color: 'text-fg-2', dot: 'bg-accent-text/40' },
  partial: { label: 'Partial', color: 'text-fg-2', dot: 'bg-fg-3' },
}

const ACTIVATION_ORDER = ['maximum', 'high', 'medium', 'partial']

export function ExerciseDetailModal({ exerciseId, onClose }: ExerciseDetailModalProps) {
  const { uid, enabled } = useQueryScope()
  const exerciseQuery = useQuery({ ...exerciseDetailQuery(uid, exerciseId), enabled })
  const statsQuery = useQuery({ ...exerciseStatsQuery(uid, exerciseId), enabled })
  const exercise = exerciseQuery.data ?? null
  const stats = statsQuery.data ?? null
  // Shown once both have arrived, as before; a failure falls through to the empty states
  const isLoading = exerciseQuery.isPending || statsQuery.isPending
  const { profile } = useProfile()
  const units = profile?.unitsPreference ?? 'metric'
  const unit = weightUnit(units)
  const titleId = useId()
  // Stats come in kg; show them in the lifter's units (volume is weight x reps, so it converts the same way)
  const volumeHistory = stats?.volume_history.map((p) => ({ ...p, volume: displayWeight(p.volume, units) })) ?? []

  // Group muscles by activation level
  const muscleGroups = exercise
    ? ACTIVATION_ORDER.map((level) => ({
        level,
        config: ACTIVATION_CONFIG[level],
        muscles: exercise.muscles
          .filter((m) => m.activation_level === level)
          .map((m) => m.muscle_group_name),
      })).filter((g) => g.muscles.length > 0)
    : []

  const metadataItems = exercise
    ? [
        { label: 'Equipment', value: exercise.equipment },
        { label: 'Movement', value: exercise.movement_pattern },
        { label: 'Body region', value: exercise.body_region },
        { label: 'Force type', value: exercise.force_type },
        { label: 'Laterality', value: exercise.laterality },
        { label: 'Type', value: exercise.is_compound ? 'Compound' : 'Isolation' },
      ].filter((item) => item.value != null)
    : []

  return (
    <ModalDialog labelledBy={titleId} onClose={onClose} variant="fullscreen">
      <div className="mx-auto flex h-full w-full max-w-2xl flex-col">
        {/* Header */}
        <div className="flex items-center justify-between gap-4 border-b border-line p-4">
          <button
            type="button"
            onClick={onClose}
            aria-label="Close"
            className="-m-2 rounded-md p-2 text-fg-2 transition-colors hover:text-fg"
          >
            <X className="h-5 w-5" strokeWidth={1.5} aria-hidden="true" />
          </button>
          <h2 id={titleId} className="truncate text-lg font-medium">
            {exercise?.name || (isLoading ? 'Loading…' : 'Exercise')}
          </h2>
          <div className="w-5" />
        </div>

        {/* Content */}
        {isLoading ? (
          <Loading className="flex-1" />
        ) : exercise ? (
          <div className="flex-1 space-y-6 overflow-y-auto p-4">
            {/* Metadata grid */}
            {metadataItems.length > 0 && (
              <div className="grid grid-cols-2 gap-2 sm:grid-cols-3">
                {metadataItems.map((item) => (
                  <div
                    key={item.label}
                    className="bg-surface border border-line rounded-lg p-3"
                  >
                    <p className="text-xs text-fg-3 mb-0.5">{item.label}</p>
                    <p className="text-sm capitalize">{item.value}</p>
                  </div>
                ))}
              </div>
            )}

            {/* Muscles worked */}
            {muscleGroups.length > 0 && (
              <div>
                <h3 className="text-sm font-medium text-fg-2 mb-3">Muscles worked</h3>
                <div className="space-y-3">
                  {muscleGroups.map((group) => (
                    <div key={group.level}>
                      <div className="flex items-center gap-2 mb-1.5">
                        <div className={`w-2 h-2 rounded-full ${group.config.dot}`} />
                        <span className={`text-xs font-medium ${group.config.color}`}>
                          {group.config.label}
                        </span>
                      </div>
                      <div className="flex flex-wrap gap-1.5 ml-4">
                        {group.muscles.map((name) => (
                          <span
                            key={name}
                            className="bg-raised rounded-full px-3 py-1 text-xs text-fg-2"
                          >
                            {name}
                          </span>
                        ))}
                      </div>
                    </div>
                  ))}
                </div>
              </div>
            )}

            {/* Instructions */}
            <div>
              <h3 className="text-sm font-medium text-fg-2 mb-3">Instructions</h3>
              {exercise.instructions.length > 0 ? (
                <div className="space-y-2.5">
                  {exercise.instructions.map((step, i) => (
                    <div key={i} className="flex gap-3">
                      <div className="w-6 h-6 rounded-full bg-raised text-xs flex items-center justify-center text-fg-2 shrink-0 mt-0.5">
                        {i + 1}
                      </div>
                      <p className="text-sm text-fg-2 leading-relaxed">{step}</p>
                    </div>
                  ))}
                </div>
              ) : (
                <p className="text-sm text-fg-3">No instructions for this exercise yet</p>
              )}
            </div>

            {/* Your Stats */}
            <div>
              <h3 className="text-sm font-medium text-fg-2 mb-3">Your stats</h3>

              {stats && stats.recent_sets.length > 0 ? (
                <div className="space-y-4">
                  {/* Recent sets table */}
                  <div>
                    <p className="text-xs text-fg-3 mb-2">Recent sets</p>
                    <div className="bg-surface border border-line rounded-lg overflow-hidden">
                      <table className="w-full text-sm">
                        <thead>
                          <tr className="border-b border-line text-xs text-fg-3">
                            <th scope="col" className="text-left py-2 px-3 font-normal">Date</th>
                            <th scope="col" className="text-right py-2 px-3 font-normal">Weight</th>
                            <th scope="col" className="text-right py-2 px-3 font-normal">Reps</th>
                            <th scope="col" className="text-right py-2 px-3 font-normal">RPE</th>
                            <th scope="col" className="text-right py-2 px-3 font-normal">Volume</th>
                          </tr>
                        </thead>
                        <tbody className="font-mono tabular-nums">
                          {stats.recent_sets.map((set, i) => (
                            <tr
                              key={i}
                              className={i < stats.recent_sets.length - 1 ? 'border-b border-line' : ''}
                            >
                              <td className="py-2 px-3 text-fg-2">{set.date}</td>
                              <td className="py-2 px-3 text-right text-fg-2">
                                {set.weight_kg != null ? `${displayWeight(set.weight_kg, units)} ${unit}` : '-'}
                              </td>
                              <td className="py-2 px-3 text-right text-fg-2">
                                {set.reps ?? '-'}
                              </td>
                              <td className="py-2 px-3 text-right text-fg-2">
                                {set.rpe ?? '-'}
                              </td>
                              <td className="py-2 px-3 text-right text-fg-2">
                                {set.volume > 0 ? displayWeight(set.volume, units).toLocaleString('en-US') : '-'}
                              </td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  </div>

                  {/* Volume chart */}
                  {volumeHistory.length > 1 && (
                    <div>
                      <p className="text-xs text-fg-3 mb-2">Volume over time</p>
                      <div className="bg-surface border border-line rounded-lg p-3">
                        <ResponsiveContainer width="100%" height={200}>
                          <LineChart data={volumeHistory}>
                            <CartesianGrid strokeDasharray="3 3" stroke={chartTheme.grid} />
                            <XAxis
                              dataKey="date"
                              tick={{ fontSize: 11, fill: chartTheme.tick, fontFamily: chartTheme.fontMono }}
                              tickLine={false}
                              axisLine={{ stroke: chartTheme.axis }}
                            />
                            <YAxis
                              tick={{ fontSize: 11, fill: chartTheme.tick, fontFamily: chartTheme.fontMono }}
                              tickLine={false}
                              axisLine={{ stroke: chartTheme.axis }}
                              width={50}
                            />
                            <Tooltip
                              contentStyle={{
                                backgroundColor: chartTheme.tooltipBg,
                                border: `1px solid ${chartTheme.axis}`,
                                borderRadius: '0.5rem',
                                fontSize: '0.75rem',
                              }}
                              labelStyle={{ color: chartTheme.label }}
                              formatter={(value) => [`${Number(value).toLocaleString('en-US')} ${unit}`, 'Volume']}
                            />
                            <Line
                              type="monotone"
                              dataKey="volume"
                              stroke={chartTheme.series}
                              strokeWidth={2}
                              dot={{ r: 4, fill: chartTheme.series }}
                              activeDot={{ r: 6 }}
                            />
                          </LineChart>
                        </ResponsiveContainer>
                      </div>
                    </div>
                  )}
                </div>
              ) : (
                <div className="bg-surface border border-dashed border-line rounded-xl p-6 text-center">
                  <p className="text-sm text-fg-3">
                    No stats yet. Log this exercise and your sets and volume show up here.
                  </p>
                </div>
              )}
            </div>
          </div>
        ) : (
          <div className="flex items-center justify-center flex-1">
            <p role="alert" className="text-fg-3">Exercise not found</p>
          </div>
        )}
      </div>
    </ModalDialog>
  )
}
