import { describe, expect, it } from 'vitest'
import {
  KG_PLATES,
  LB_PLATES,
  closestLoadout,
  describeLoadLine,
  describePlates,
  describePlatesShort,
  describeRounding,
  loadout,
  plateSystem,
  platesPerSide,
  type PlateSystem,
} from './plates'
import { inputToKg } from './unitConversion'

const sum = (plates: number[]) => plates.reduce((a, b) => a + b, 0)
const isHeaviestFirst = (plates: number[]) => plates.every((p, i) => i === 0 || plates[i - 1] >= p)

/** Every total a system can load, from the bar up to `max`, found by brute force */
function loadableTotals(system: PlateSystem, max: number): Set<number> {
  const perSide = new Set<number>([0])
  const weights = system.plates.map((p) => p.weight)
  const limit = (max - system.bar) / 2
  // Breadth-first over plate sums, in quarter units to keep the arithmetic exact
  let frontier = [0]
  const seen = new Set<number>([0])
  while (frontier.length) {
    const next: number[] = []
    for (const q of frontier) {
      for (const w of weights) {
        const n = q + Math.round(w * 4)
        if (n / 4 <= limit && !seen.has(n)) {
          seen.add(n)
          perSide.add(n / 4)
          next.push(n)
        }
      }
    }
    frontier = next
  }
  return new Set([...perSide].map((side) => system.bar + side * 2))
}

describe('platesPerSide', () => {
  it('loads exact weights with the fewest plates, heaviest first', () => {
    expect(platesPerSide(60)).toEqual([20])
    expect(platesPerSide(140)).toEqual([25, 25, 10])
    expect(platesPerSide(135, LB_PLATES)).toEqual([45])
    expect(platesPerSide(225, LB_PLATES)).toEqual([45, 45])
    expect(platesPerSide(315, LB_PLATES)).toEqual([45, 45, 45])
  })

  it('beats a greedy pick where the biggest plate first goes wrong', () => {
    // 1.5 kg a side: 1.25 first leaves 0.25, which no plate makes; three 0.5s do
    expect(platesPerSide(23)).toEqual([0.5, 0.5, 0.5])
  })

  it('uses the fewest plates, not the biggest first', () => {
    // 60 lb a side: biggest first is 45 + 10 + 5 (three plates); 35 + 25 is two
    expect(platesPerSide(165, LB_PLATES)).toEqual([35, 25])
  })

  it('gives an empty bar no plates', () => {
    expect(platesPerSide(20)).toEqual([])
    expect(platesPerSide(45, LB_PLATES)).toEqual([])
  })

  it('returns null for weights the plates cannot make', () => {
    expect(platesPerSide(21.25)).toBeNull() // 0.625 a side
    expect(platesPerSide(227, LB_PLATES)).toBeNull() // 91 lb a side
    expect(platesPerSide(10)).toBeNull() // lighter than the bar
    expect(platesPerSide(Number.NaN)).toBeNull()
    expect(platesPerSide(5000)).toBeNull() // past the table
  })

  it.each([
    ['kg', KG_PLATES, 300],
    ['lb', LB_PLATES, 700],
  ] as const)('adds up and is ordered for every loadable %s total', (_unit, system, max) => {
    for (const total of loadableTotals(system, max)) {
      const plates = platesPerSide(total, system)
      expect(plates, `${total}`).not.toBeNull()
      expect(system.bar + 2 * sum(plates!)).toBeCloseTo(total, 9)
      expect(isHeaviestFirst(plates!)).toBe(true)
    }
  })
})

describe('closestLoadout', () => {
  it('keeps a loadable weight as it is', () => {
    const load = closestLoadout(225, LB_PLATES)!
    expect(load).toMatchObject({ logged: 225, total: 225, plates: [45, 45], exact: true })
  })

  it('rounds to the closest weight the plates make', () => {
    expect(closestLoadout(227, LB_PLATES)).toMatchObject({ total: 225, exact: false })
    expect(closestLoadout(228, LB_PLATES)).toMatchObject({ total: 230, plates: [45, 45, 2.5] })
    expect(closestLoadout(21.5, KG_PLATES)).toMatchObject({ total: 21, plates: [0.5] })
  })

  it('rounds a tie down to the lighter load', () => {
    // 47.5 lb is 2.5 from both 45 (empty bar) and 50
    expect(closestLoadout(47.5, LB_PLATES)).toMatchObject({ total: 45, plates: [], exact: false })
    // 232.5 lb is 2.5 from both 230 and 235
    expect(closestLoadout(232.5, LB_PLATES)).toMatchObject({ total: 230 })
  })

  it('finds loads that only the change plates make', () => {
    expect(closestLoadout(22.5, KG_PLATES)).toMatchObject({ total: 22.5, plates: [1.25], exact: true })
  })

  it('returns null below the bar, past the maximum, and for non-numbers', () => {
    expect(closestLoadout(19, KG_PLATES)).toBeNull()
    expect(closestLoadout(35, LB_PLATES)).toBeNull()
    expect(closestLoadout(601, KG_PLATES)).toBeNull()
    expect(closestLoadout(1301, LB_PLATES)).toBeNull()
    expect(closestLoadout(Number.NaN, KG_PLATES)).toBeNull()
    expect(closestLoadout(Number.POSITIVE_INFINITY, LB_PLATES)).toBeNull()
  })

  it('still works at the maximum', () => {
    const load = closestLoadout(600, KG_PLATES)!
    expect(load.exact).toBe(true)
    expect(20 + 2 * sum(load.plates)).toBe(600)
  })

  it.each([
    ['kg', KG_PLATES, 300, 0.1],
    ['lb', LB_PLATES, 700, 1],
  ] as const)('is never beaten by another loadable %s total', (_unit, system, max, step) => {
    const loadable = [...loadableTotals(system, max)].sort((a, b) => a - b)
    for (let logged = system.bar; logged <= max - 5; logged = Math.round((logged + step) * 10) / 10) {
      const load = closestLoadout(logged, system)!
      const best = Math.min(...loadable.map((t) => Math.abs(t - logged)))
      expect(Math.abs(load.total - logged), `${logged}`).toBeCloseTo(best, 9)
      // what it draws is what it says it loads
      expect(system.bar + 2 * sum(load.plates)).toBeCloseTo(load.total, 9)
    }
  })
})

describe('loadout (stored kg, shown in the lifter units)', () => {
  it('uses the plates and bar of the unit setting', () => {
    expect(plateSystem('metric')).toBe(KG_PLATES)
    expect(plateSystem('imperial')).toBe(LB_PLATES)
    expect(loadout(100, 'metric')).toMatchObject({ total: 100, plates: [25, 15] })
  })

  it('reads a weight entered in pounds back as that pound value', () => {
    // 225 lb is stored as 102.058... kg; it must load as 225 lb, not 224.99
    const stored = inputToKg(225, 'imperial')
    expect(loadout(stored, 'imperial')).toMatchObject({ logged: 225, total: 225, exact: true })
  })

  it('rounds a kg history shown in pounds', () => {
    // 127.5 kg is 281 lb; the closest lb load is 280
    expect(loadout(127.5, 'imperial')).toMatchObject({ logged: 281, total: 280, exact: false })
  })
})

describe('plate wording', () => {
  const exact = closestLoadout(110, KG_PLATES)!
  const rounded = closestLoadout(228, LB_PLATES)!
  const empty = closestLoadout(45, LB_PLATES)!

  it('describes the full loadout', () => {
    expect(describePlates(exact)).toBe('25 + 20 kg per side on a 20 kg bar')
    expect(describePlates(empty)).toBe('Empty 45 lb bar')
  })

  it('has a short form for set rows', () => {
    expect(describePlatesShort(exact)).toBe('25 + 20 per side')
    expect(describePlatesShort(rounded)).toBe('45 + 45 + 2.5 per side')
    expect(describePlatesShort(empty)).toBe('Empty bar')
  })

  it('adds the loaded total to the one-line form only when it was rounded', () => {
    expect(describeLoadLine(exact)).toBe('25 + 20 kg per side')
    expect(describeLoadLine(rounded)).toBe('45 + 45 + 2.5 lb per side · loads 230')
  })

  it('explains a rounding, and stays quiet when exact', () => {
    expect(describeRounding(exact)).toBeNull()
    expect(describeRounding(rounded)).toBe('Closest: 230 lb (2 lb over)')
    expect(describeRounding(closestLoadout(227, LB_PLATES)!)).toBe('Closest: 225 lb (2 lb under)')
  })
})
