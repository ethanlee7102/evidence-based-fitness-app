import { Link } from 'react-router-dom'
import { BookOpenCheck, History, NotebookPen } from 'lucide-react'
import { useAuth, useStartDemo } from '../../auth/hooks'
import { ProductPreview } from '../components'

const FEATURES = [
  {
    icon: NotebookPen,
    title: 'Log every set',
    body: 'Weight, reps and RPE, with your last session shown beside each set as you lift.',
  },
  {
    icon: History,
    title: 'See your history',
    body: 'Every workout with its volume and rating, filterable by date, exercise and rating.',
  },
  {
    icon: BookOpenCheck,
    title: 'Ask with sources',
    body: 'Training questions answered from sports-science papers, citing the paper and page.',
  },
]

export function HomeScreen() {
  const { user, loading } = useAuth()

  return (
    <div className="max-w-6xl mx-auto px-4 sm:px-6">
      {/* Hero: text left, the product itself right */}
      <section className="grid lg:grid-cols-[5fr_6fr] gap-12 lg:gap-16 items-center pt-12 pb-16 sm:pt-16 lg:pt-24 lg:pb-24">
        <div>
          <h1 className="text-[2.5rem] leading-[1.05] sm:text-[3.5rem] font-medium tracking-[-0.03em] text-fg">
            Lift with your data and the evidence
          </h1>
          <p className="mt-5 text-lg leading-7 text-fg-2 max-w-xl">
            Log your workouts, see your progress, and ask training questions answered from
            sports-science papers, with the sources.
          </p>
          {/* Fixed height so nothing jumps while the session loads; no sign-in
              actions until we know the visitor isn't already signed in. */}
          <div className="mt-8 min-h-12">
            {loading ? null : user ? (
              <Link
                to="/dashboard"
                className="inline-flex items-center h-12 px-5 rounded-lg bg-accent hover:bg-accent-hover text-white font-medium transition-colors"
              >
                Open the app
              </Link>
            ) : (
              <HeroActions />
            )}
          </div>
        </div>

        <ProductPreview />
      </section>

      {/* What it does, plainly */}
      <section className="grid sm:grid-cols-3 gap-8 sm:gap-6 py-12 border-t border-line">
        {FEATURES.map(({ icon: Icon, title, body }) => (
          <div key={title}>
            <Icon className="w-[18px] h-[18px] text-fg-2" strokeWidth={1.5} aria-hidden="true" />
            <h2 className="mt-3 text-[15px] font-medium text-fg">{title}</h2>
            <p className="mt-1 text-sm leading-5 text-fg-2">{body}</p>
          </div>
        ))}
      </section>

      {!loading && !user && (
        <section className="py-16 border-t border-line flex flex-col sm:flex-row sm:items-center sm:justify-between gap-6">
          <div>
            <h2 className="text-2xl font-medium text-fg">Try it with a sample training history</h2>
            <p className="mt-2 text-fg-2">
              The demo comes with 12 weeks of logged training, so every screen is filled in. No account needed.
            </p>
          </div>
          <DemoButton className="shrink-0" />
        </section>
      )}
    </div>
  )
}

function HeroActions() {
  return (
    <div className="flex flex-wrap items-center gap-3">
      <DemoButton />
      <Link
        to="/signup"
        className="inline-flex items-center h-12 px-5 rounded-lg bg-raised hover:bg-raised-2 border border-line text-fg font-medium transition-colors"
      >
        Sign up
      </Link>
    </div>
  )
}

function DemoButton({ className = '' }: { className?: string }) {
  const { startDemo, loading, error } = useStartDemo()
  return (
    <div className={className}>
      <button
        type="button"
        onClick={startDemo}
        disabled={loading}
        className="inline-flex items-center h-12 px-5 rounded-lg bg-accent hover:bg-accent-hover text-white font-medium transition-colors disabled:opacity-60"
      >
        {loading ? 'Starting demo...' : 'Try the live demo'}
      </button>
      {error && (
        <p role="alert" className="mt-2 text-sm text-negative">
          {error}
        </p>
      )}
    </div>
  )
}
