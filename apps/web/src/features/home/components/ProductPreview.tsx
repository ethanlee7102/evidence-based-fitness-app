import { PlateDiagram } from '../../workouts/components/PlateDiagram'

/**
 * Landing-page hero visual: the product itself, built from real demo content.
 * The answer paraphrases what the research chat returns for this question,
 * citing papers that are in the corpus; the workout is the demo seed's final
 * Lower B session (deadlift top set). Decorative, so hidden from screen readers.
 */
export function ProductPreview() {
  return (
    <div className="relative lg:pb-12" aria-hidden="true">
      {/* Research answer */}
      {/* Extra bottom padding on lg leaves room for the overlapping workout card. */}
      <div className="rounded-2xl border border-line bg-surface p-5 sm:p-6 lg:pb-20">
        <div className="flex justify-end">
          <p className="max-w-[85%] rounded-xl rounded-tr-sm bg-accent/20 px-4 py-2.5 text-sm text-fg">
            What rep range is best for muscle growth?
          </p>
        </div>

        <div className="mt-5">
          <p className="text-sm font-medium text-accent-text">Bottom line</p>
          <p className="mt-1.5 text-[15px] leading-6 text-fg">
            Anywhere from about 6 to 30 reps builds similar muscle, as long as sets are taken
            close to failure and total sets are matched.{' '}
            <span className="text-accent-text">[Schoenfeld et al., 2021, p. 18]</span>
          </p>
        </div>

        <div className="mt-5 grid sm:grid-cols-2 gap-2">
          <Source title="Loading recommendations for muscle strength, hypertrophy, and local endurance" meta="Schoenfeld et al. (2021)" page="Conclusions · p. 18" />
          <Source className="hidden sm:block" title="Resistance training load effects on muscle hypertrophy and strength gain" meta="Lopez et al. (2021)" page="Discussion · p. 9–10" />
        </div>
      </div>

      {/* Logged session, overlapping the answer on large screens */}
      <div className="mt-3 lg:mt-0 lg:absolute lg:-left-10 lg:bottom-0 lg:w-80 rounded-xl border border-line-strong bg-raised p-4 lg:shadow-overlay">
        <div className="flex items-baseline justify-between">
          <p className="text-sm font-medium text-fg">Deadlift</p>
          <p className="text-xs text-fg-3">Top set</p>
        </div>
        <div className="mt-2 flex items-center justify-between gap-4">
          <p className="font-mono text-lg tabular-nums text-fg">
            127.5 kg <span className="text-fg-2">× 5</span>
          </p>
          <PlateDiagram totalKg={127.5} />
        </div>
        <p className="mt-1 text-xs text-fg-3">RPE 8 · 4 exercises, 13 sets</p>
      </div>
    </div>
  )
}

function Source({ title, meta, page, className = '' }: { title: string; meta: string; page: string; className?: string }) {
  return (
    <div className={`rounded-lg border border-line bg-canvas/40 px-3 py-2 min-w-0 ${className}`}>
      <p className="truncate text-sm text-accent-text">{title}</p>
      <p className="mt-0.5 text-xs text-fg-2">{meta}</p>
      <p className="mt-1 inline-flex items-center gap-1.5 text-xs text-fg-3">
        <span className="h-1.5 w-1.5 rounded-full bg-plate-red" />
        hypertrophy · {page}
      </p>
    </div>
  )
}
