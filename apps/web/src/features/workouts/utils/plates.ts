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

/**
 * Plates for one side of the bar, heaviest first, using the fewest plates.
 * Returns [] for an empty bar and null if the weight can't be loaded exactly.
 * (Greedy is not enough: with 1.25 and 0.5 kg plates, 23 kg needs 3 x 0.5 a side.)
 */
export function platesPerSide(total: number, system: PlateSystem = KG_PLATES): number[] | null {
  if (!Number.isFinite(total)) return null
  // Work in units of 0.25 (every plate in both systems is a whole multiple), so no float error.
  const half = (total - system.bar) / 2
  const perSide = Math.round(half * 4)
  if (perSide < 0 || Math.abs(half - perSide / 4) > 1e-9) return null
  const units = system.plates.map((p) => Math.round(p.weight * 4))
  // best[n] = fewest plates summing to n units; via[n] = last plate index used
  const best = new Array<number>(perSide + 1).fill(Infinity)
  const via = new Array<number>(perSide + 1).fill(-1)
  best[0] = 0
  for (let n = 1; n <= perSide; n++) {
    units.forEach((u, i) => {
      if (u <= n && best[n - u] + 1 < best[n]) {
        best[n] = best[n - u] + 1
        via[n] = i
      }
    })
  }
  if (best[perSide] === Infinity) return null
  const out: number[] = []
  for (let n = perSide; n > 0; n -= units[via[n]]) out.push(system.plates[via[n]].weight)
  return out.sort((a, b) => b - a)
}

export interface Loadout {
  system: PlateSystem
  /** the weight as the lifter loaded it, in the system's unit */
  total: number
  /** one side, heaviest first; never empty */
  plates: number[]
}

/**
 * How a stored weight (always kg) was loaded, in the lifter's own units.
 * Imperial weights are stored as lb x 0.453592, so they are rounded back to
 * the pound they were entered in. null for an empty bar or an unloadable weight.
 */
export function loadout(totalKg: number, units: 'metric' | 'imperial'): Loadout | null {
  const system = units === 'imperial' ? LB_PLATES : KG_PLATES
  const total = displayWeight(totalKg, units)
  const plates = platesPerSide(total, system)
  if (!plates || plates.length === 0) return null
  return { system, total, plates }
}
