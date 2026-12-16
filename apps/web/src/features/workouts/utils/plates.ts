/**
 * Gym plates and bars per unit system, with sizes relative to a full bumper.
 * Kilos use competition (IWF) colours; pounds use the common bumper colours.
 * Change plates are drawn smaller.
 */

import { displayWeight } from './unitConversion'

export interface Plate {
  weight: number
  color: string
  /** % of a full bumper's diameter */
  height: number
  /** px at the small diagram size */
  width: number
}

export interface PlateSystem {
  unit: 'kg' | 'lb'
  bar: number
  plates: Plate[]
}

export const KG_PLATES: PlateSystem = {
  unit: 'kg',
  bar: 20,
  plates: [
    { weight: 25, color: 'bg-plate-red', height: 100, width: 7 },
    { weight: 20, color: 'bg-plate-blue', height: 100, width: 6 },
    { weight: 15, color: 'bg-plate-yellow', height: 100, width: 5 },
    { weight: 10, color: 'bg-plate-green', height: 100, width: 4 },
    { weight: 5, color: 'bg-fg', height: 62, width: 3 },
    { weight: 2.5, color: 'bg-plate-red', height: 50, width: 3 },
    { weight: 1.25, color: 'bg-fg-2', height: 42, width: 2 },
    { weight: 0.5, color: 'bg-fg-2', height: 34, width: 2 },
  ],
}

export const LB_PLATES: PlateSystem = {
  unit: 'lb',
  bar: 45,
  plates: [
    { weight: 45, color: 'bg-plate-blue', height: 100, width: 7 },
    { weight: 35, color: 'bg-plate-yellow', height: 100, width: 6 },
    { weight: 25, color: 'bg-plate-green', height: 100, width: 5 },
    { weight: 10, color: 'bg-fg', height: 62, width: 3 },
    { weight: 5, color: 'bg-fg-2', height: 50, width: 3 },
    { weight: 2.5, color: 'bg-fg-2', height: 42, width: 2 },
  ],
}

/** Heaviest weight worth drawing: keeps the search table small for typos like 99999 */
const MAX_TOTAL = { kg: 600, lb: 1300 } as const

/** Quarter units: every plate in both systems is a whole multiple of 0.25, so no float error */
const toUnits = (w: number) => Math.round(w * 4)

interface PlateTable {
  /** best[n] = the fewest plates summing to n quarter units on one side; Infinity if none do */
  best: number[]
  platesFor: (n: number) => number[]
}

const tables = new Map<PlateSystem, PlateTable>()

/**
 * The fewest-plates table for one side, up to MAX_TOTAL. Built once per plate system:
 * every barbell set row asks for it on each render. Greedy is not enough: with 1.25
 * and 0.5 kg plates, 1.5 kg a side needs 3 x 0.5.
 */
function plateTable(system: PlateSystem): PlateTable {
  const cached = tables.get(system)
  if (cached) return cached
  const maxUnits = toUnits((MAX_TOTAL[system.unit] - system.bar) / 2) + 1
  const units = system.plates.map((p) => toUnits(p.weight))
  const best = new Array<number>(maxUnits + 1).fill(Infinity)
  const via = new Array<number>(maxUnits + 1).fill(-1)
  best[0] = 0
  for (let n = 1; n <= maxUnits; n++) {
    units.forEach((u, i) => {
      if (u <= n && best[n - u] + 1 < best[n]) {
        best[n] = best[n - u] + 1
        via[n] = i
      }
    })
  }
  // via[n] = the plate index used last on the way to n
  const platesFor = (n: number) => {
    const out: number[] = []
    for (let m = n; m > 0; m -= units[via[m]]) out.push(system.plates[via[m]].weight)
    return out.sort((a, b) => b - a)
  }
  const table = { best, platesFor }
  tables.set(system, table)
  return table
}

/**
 * Plates for one side of the bar, heaviest first, using the fewest plates.
 * Returns [] for an empty bar and null if the weight can't be loaded exactly.
 */
export function platesPerSide(total: number, system: PlateSystem = KG_PLATES): number[] | null {
  if (!Number.isFinite(total)) return null
  const half = (total - system.bar) / 2
  const perSide = toUnits(half)
  if (perSide < 0 || Math.abs(half - perSide / 4) > 1e-9) return null
  const { best, platesFor } = plateTable(system)
  if (perSide >= best.length) return null
  return best[perSide] === Infinity ? null : platesFor(perSide)
}

export interface Loadout {
  system: PlateSystem
  /** the weight as the lifter logged it, in the system's unit */
  logged: number
  /** the closest weight the plates can make, in the system's unit */
  total: number
  /** one side, heaviest first; [] for an empty bar */
  plates: number[]
  /** total === logged */
  exact: boolean
}

/**
 * The closest weight the plates can make to `logged` (in the system's own unit), and
 * the plates for it. A tie rounds down to the lighter load.
 * null below the bar (a lighter bar was used) or past MAX_TOTAL.
 */
export function closestLoadout(logged: number, system: PlateSystem): Loadout | null {
  if (!Number.isFinite(logged) || logged < system.bar || logged > MAX_TOTAL[system.unit]) return null
  const target = ((logged - system.bar) / 2) * 4 // quarter units a side, may be fractional
  const smallest = toUnits(Math.min(...system.plates.map((p) => p.weight)))
  const { best, platesFor } = plateTable(system)
  // Nothing past one smallest plate above the target can be closer than what is below it
  const last = Math.min(Math.ceil(target) + smallest, best.length - 1)
  let pick = 0
  for (let n = 1; n <= last; n++) {
    // strictly closer only, so a tie keeps the lighter load found first
    if (best[n] !== Infinity && Math.abs(n - target) < Math.abs(pick - target) - 1e-9) pick = n
  }
  const total = system.bar + (pick / 4) * 2
  return { system, logged, total, plates: platesFor(pick), exact: Math.abs(total - logged) < 1e-9 }
}

/**
 * How a stored weight (always kg) loads, in the lifter's own units. Imperial weights
 * are stored as lb x 0.453592, so they are rounded back to the pound they were
 * entered in first.
 */
export function loadout(totalKg: number, units: 'metric' | 'imperial'): Loadout | null {
  return closestLoadout(displayWeight(totalKg, units), plateSystem(units))
}

const fmt = (n: number) => String(Math.round(n * 100) / 100)

/** "25 + 20 kg per side on a 20 kg bar", or "Empty 20 kg bar" */
export function describePlates(load: Loadout): string {
  const { system, plates } = load
  if (plates.length === 0) return `Empty ${system.bar} ${system.unit} bar`
  return `${plates.map(fmt).join(' + ')} ${system.unit} per side on a ${system.bar} ${system.unit} bar`
}

/** "25 + 20 per side": the short form under a set's weight field. "Empty bar" with no plates. */
export function describePlatesShort(load: Loadout): string {
  if (load.plates.length === 0) return 'Empty bar'
  return `${load.plates.map(fmt).join(' + ')} per side`
}

/**
 * One line beside a featured diagram: "25 + 20 kg per side", plus "· loads 110" when the
 * weight had to be rounded to something the plates can make. The bar is in the drawing.
 */
export function describeLoadLine(load: Loadout): string {
  const { system, plates } = load
  const base = plates.length === 0 ? 'Empty bar' : `${plates.map(fmt).join(' + ')} ${system.unit} per side`
  return load.exact ? base : `${base} · loads ${fmt(load.total)}`
}

/** null when exact; else "Closest: 225 lb (2 lb under)" */
export function describeRounding(load: Loadout): string | null {
  if (load.exact) return null
  const diff = load.total - load.logged
  const dir = diff < 0 ? 'under' : 'over'
  return `Closest: ${fmt(load.total)} ${load.system.unit} (${fmt(Math.abs(diff))} ${load.system.unit} ${dir})`
}

/** The plates and bar for the lifter's unit setting */
export function plateSystem(units: 'metric' | 'imperial'): PlateSystem {
  return units === 'imperial' ? LB_PLATES : KG_PLATES
}
