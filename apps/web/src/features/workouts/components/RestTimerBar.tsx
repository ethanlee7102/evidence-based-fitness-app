import { useState, useEffect, useRef } from 'react'

interface RestTimerBarProps {
  exerciseName: string
  durationSeconds: number
  onSkip: () => void
  onComplete: () => void
}

export function RestTimerBar({
  exerciseName,
  durationSeconds,
  onSkip,
  onComplete,
}: RestTimerBarProps) {
  const [remaining, setRemaining] = useState(durationSeconds)
  const onCompleteRef = useRef(onComplete)
  onCompleteRef.current = onComplete

  // Reset when a new timer starts (different exercise or duration)
  useEffect(() => {
    setRemaining(durationSeconds)
  }, [durationSeconds, exerciseName])

  useEffect(() => {
    const interval = setInterval(() => {
      setRemaining((prev) => {
        if (prev <= 1) {
          clearInterval(interval)
          setTimeout(() => onCompleteRef.current(), 0)
          return 0
        }
        return prev - 1
      })
    }, 1000)

    return () => clearInterval(interval)
  }, [durationSeconds, exerciseName])

  const mins = Math.floor(remaining / 60)
  const secs = remaining % 60
  const display = `${String(mins).padStart(2, '0')}:${String(secs).padStart(2, '0')}`
  const left = durationSeconds > 0 ? remaining / durationSeconds : 0

  return (
    <div className="fixed inset-x-0 bottom-0 z-10 border-t border-line bg-raised">
      {/* Rest left, shrinking once a second */}
      <div className="h-0.5 bg-line" aria-hidden="true">
        <div
          className="h-full origin-left bg-accent transition-transform duration-1000 ease-linear"
          style={{ transform: `scaleX(${left})` }}
        />
      </div>
      <div className="mx-auto flex max-w-2xl items-center justify-between gap-4 px-4 py-3">
        <div className="min-w-0 flex-1">
          <p className="truncate text-xs text-fg-2">Rest · {exerciseName}</p>
          <p className="font-mono text-2xl tabular-nums" role="timer">
            <span className="sr-only">Rest left </span>
            {display}
          </p>
        </div>
        <button
          type="button"
          onClick={onSkip}
          className="rounded-lg bg-raised-2 px-4 py-2 text-sm font-medium text-fg-2 transition-colors hover:bg-line-strong hover:text-fg"
        >
          Skip
        </button>
      </div>
    </div>
  )
}
