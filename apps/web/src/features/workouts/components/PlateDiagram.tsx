/**
 * Load Theory's signature detail: one barbell sleeve loaded with the plates
 * for a given weight, in the lifter's own unit system. Shown only next to a
 * featured barbell weight, such as a top set.
 */

import { describePlates, describeRounding, loadout, type Loadout } from '../utils/plates'

interface PlateDiagramProps {
  /** a stored weight (kg), drawn in the lifter's units ... */
  totalKg?: number
  units?: 'metric' | 'imperial'
  /** ... or a loadout already worked out (e.g. from a weight being typed) */
  load?: Loadout | null
  /** xs sits under a set's weight field; sm inline beside a figure; lg is the featured object of a card */
  size?: 'xs' | 'sm' | 'lg'
  className?: string
}

const SIZES = {
  xs: { box: 'h-4', scale: 0.85, end: 'h-0.5 w-2', collar: 'h-2.5 w-0.5', sleeve: 'h-1 w-1.5' },
  sm: { box: 'h-8', scale: 1, end: 'h-1 w-3', collar: 'h-3 w-1', sleeve: 'h-1.5 w-2' },
  lg: { box: 'h-20', scale: 2.5, end: 'h-2 w-8', collar: 'h-7 w-2', sleeve: 'h-3 w-5' },
} as const

export function PlateDiagram({ totalKg, units = 'metric', load: given, size = 'sm', className = '' }: PlateDiagramProps) {
  const sz = SIZES[size]
  const load = given !== undefined ? given : totalKg != null ? loadout(totalKg, units) : null
  if (!load) return null
  const { system, total, plates } = load

  const rounding = describeRounding(load)
  const label = `${total} ${system.unit}: ${describePlates(load)}${rounding ? `. ${rounding}` : ''}`

  return (
    <div className={`flex items-center ${sz.box} ${className}`} role="img" aria-label={label} title={label}>
      {/* bar end and collar */}
      <div className={`${sz.end} bg-fg-3 rounded-l-sm`} />
      <div className={`${sz.collar} bg-fg-2 rounded-sm mr-px`} />
      {plates.map((w, i) => {
        const p = system.plates.find((x) => x.weight === w)!
        return (
          <div
            key={i}
            className={`${p.color} rounded-[1px] mr-px`}
            style={{ height: `${p.height}%`, width: p.width * sz.scale }}
          />
        )
      })}
      {/* sleeve end */}
      <div className={`${sz.sleeve} bg-fg-3 rounded-r-sm`} />
    </div>
  )
}
