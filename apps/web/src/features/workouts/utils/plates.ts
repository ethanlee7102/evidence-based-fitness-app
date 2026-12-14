/**
 * Standard gym plates in competition (IWF) colours, with sizes relative to a
 * full bumper. Change plates (5 kg and under) are drawn smaller.
 */

export const BAR_KG = 20

export const PLATES: { kg: number; color: string; height: number; width: number }[] = [
  { kg: 25, color: 'bg-plate-red', height: 100, width: 7 },
  { kg: 20, color: 'bg-plate-blue', height: 100, width: 6 },
  { kg: 15, color: 'bg-plate-yellow', height: 100, width: 5 },
  { kg: 10, color: 'bg-plate-green', height: 100, width: 4 },
  { kg: 5, color: 'bg-fg', height: 62, width: 3 },
  { kg: 2.5, color: 'bg-plate-red', height: 50, width: 3 },
  { kg: 1.25, color: 'bg-fg-2', height: 42, width: 2 },
  { kg: 0.5, color: 'bg-fg-2', height: 34, width: 2 },
]

/**
 * Plates for one side of the bar, heaviest first, using the fewest plates.
 * Returns [] for an empty bar and null if the weight can't be loaded exactly.
 * (Greedy is not enough: with 1.25 and 0.5 plates, 23 kg needs 3 x 0.5 a side.)
 */
export function platesPerSide(totalKg: number, barKg = BAR_KG): number[] | null {
  if (!Number.isFinite(totalKg)) return null
  // Work in units of 0.25 kg (every plate is a whole multiple), so no float error.
  const perSide = Math.round(((totalKg - barKg) / 2) * 4)
  if (perSide < 0 || Math.abs((totalKg - barKg) / 2 - perSide / 4) > 1e-9) return null
  const units = PLATES.map((p) => Math.round(p.kg * 4))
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
  for (let n = perSide; n > 0; n -= units[via[n]]) out.push(PLATES[via[n]].kg)
  return out.sort((a, b) => b - a)
}
