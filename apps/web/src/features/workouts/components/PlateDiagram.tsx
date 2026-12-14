/**
 * Load Theory's signature detail: one barbell sleeve loaded with the plates
 * for a given weight, in competition colours. Shown only next to a
 * featured barbell weight, such as a top set.
 */

import { BAR_KG, PLATES, platesPerSide } from '../utils/plates'

interface PlateDiagramProps {
  totalKg: number
  className?: string
}

export function PlateDiagram({ totalKg, className = '' }: PlateDiagramProps) {
  const plates = platesPerSide(totalKg)
  if (!plates || plates.length === 0) return null

  const label = `${totalKg} kg: ${plates.join(' + ')} kg per side on a ${BAR_KG} kg bar`

  return (
    <div className={`flex items-center h-8 ${className}`} role="img" aria-label={label}>
      {/* bar end and collar */}
      <div className="h-1 w-3 bg-fg-3 rounded-l-sm" />
      <div className="h-3 w-1 bg-fg-2 rounded-sm mr-px" />
      {plates.map((kg, i) => {
        const p = PLATES.find((x) => x.kg === kg)!
        return (
          <div
            key={i}
            className={`${p.color} rounded-[1px] mr-px`}
            style={{ height: `${p.height}%`, width: p.width }}
          />
        )
      })}
      {/* sleeve end */}
      <div className="h-1.5 w-2 bg-fg-3 rounded-r-sm" />
    </div>
  )
}
