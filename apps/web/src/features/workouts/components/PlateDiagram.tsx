/**
 * Load Theory's signature detail: one barbell sleeve loaded with the plates
 * for a given weight, in the lifter's own unit system. Shown only next to a
 * featured barbell weight, such as a top set.
 */

import { loadout } from '../utils/plates'

interface PlateDiagramProps {
  totalKg: number
  units?: 'metric' | 'imperial'
  /** sm sits inline beside a figure; lg is the featured object of a card */
  size?: 'sm' | 'lg'
  className?: string
}

const SIZES = {
  sm: { box: 'h-8', scale: 1, end: 'h-1 w-3', collar: 'h-3 w-1', sleeve: 'h-1.5 w-2' },
  lg: { box: 'h-20', scale: 2.5, end: 'h-2 w-8', collar: 'h-7 w-2', sleeve: 'h-3 w-5' },
} as const

export function PlateDiagram({ totalKg, units = 'metric', size = 'sm', className = '' }: PlateDiagramProps) {
  const sz = SIZES[size]
  const load = loadout(totalKg, units)
  if (!load) return null
  const { system, total, plates } = load

  const label = `${total} ${system.unit}: ${plates.join(' + ')} ${system.unit} per side on a ${system.bar} ${system.unit} bar`

  return (
    <div className={`flex items-center ${sz.box} ${className}`} role="img" aria-label={label}>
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
