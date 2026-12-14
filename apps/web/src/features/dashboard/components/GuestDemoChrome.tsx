import { useEffect, useId, useRef, useState } from 'react'
import { useLocation } from 'react-router-dom'
import { Dumbbell, MessageSquareText, X } from 'lucide-react'
import { useAuth, useIsGuest } from '../../auth/hooks'

const INTRO_SEEN_KEY = 'demo-intro-seen'
const BANNER_DISMISSED_KEY = 'demo-banner-dismissed'

// Flags are per guest account, not per browser: guest accounts are deleted after
// 3 days, and a new guest in the same browser should see the intro again.
function readFlag(key: string) {
  try {
    return localStorage.getItem(key) === '1'
  } catch {
    return false
  }
}

function setFlag(key: string) {
  try {
    localStorage.setItem(key, '1')
  } catch {
    /* ignore storage failures */
  }
}

/**
 * Guest-only chrome: a one-line "guest demo" notice (dismissible) plus a
 * one-time welcome dialog. Renders nothing for signed-in (non-anonymous) users.
 */
export function GuestDemoChrome() {
  const isGuest = useIsGuest()
  const { user } = useAuth()
  const location = useLocation()
  // The chat screen owns a full-height (viewport, negative-margin) layout, so an
  // in-flow banner above it overflows the viewport. Suppress the banner there; the
  // dialog below is position:fixed and unaffected.
  const onChat = location.pathname.startsWith('/dashboard/chat')
  const introKey = `${INTRO_SEEN_KEY}:${user?.id}`
  const bannerKey = `${BANNER_DISMISSED_KEY}:${user?.id}`
  // Local "dismissed this session" state; the stored flag covers reloads.
  const [introClosed, setIntroClosed] = useState(false)
  const [bannerClosed, setBannerClosed] = useState(false)

  if (!isGuest || !user) return null

  const showIntro = !introClosed && !readFlag(introKey)
  const bannerDismissed = bannerClosed || readFlag(bannerKey)

  const dismissIntro = () => {
    setFlag(introKey)
    setIntroClosed(true)
  }

  const dismissBanner = () => {
    setFlag(bannerKey)
    setBannerClosed(true)
  }

  return (
    <>
      {!onChat && !bannerDismissed && (
        <div className="mb-6 flex items-center gap-3 rounded-lg border border-line bg-surface pl-3 pr-1 py-1 text-sm text-fg-2">
          <span className="h-1.5 w-1.5 shrink-0 rounded-full bg-accent-text" aria-hidden="true" />
          <p className="flex-1 py-1">
            Guest demo with sample data, cleared after 3 days
          </p>
          <button
            type="button"
            onClick={dismissBanner}
            aria-label="Dismiss guest demo notice"
            className="p-2 rounded-md text-fg-3 hover:text-fg hover:bg-raised transition-colors"
          >
            <X className="w-4 h-4" />
          </button>
        </div>
      )}

      {showIntro && <WelcomeDialog onClose={dismissIntro} />}
    </>
  )
}

function WelcomeDialog({ onClose }: { onClose: () => void }) {
  const titleId = useId()
  const dialogRef = useRef<HTMLDialogElement>(null)
  // Latest onClose without re-running the mount effect on every parent render.
  const onCloseRef = useRef(onClose)
  onCloseRef.current = onClose

  // showModal() gives a focus trap, an inert page behind and Escape handling.
  // Focus returns to whatever had it before once the dialog goes away.
  useEffect(() => {
    const dialog = dialogRef.current
    if (!dialog) return
    const previouslyFocused = document.activeElement as HTMLElement | null
    dialog.showModal()
    return () => {
      if (dialog.open) dialog.close()
      previouslyFocused?.focus?.()
    }
  }, [])

  return (
    <dialog
      ref={dialogRef}
      aria-labelledby={titleId}
      onCancel={(e) => {
        // Escape: close through React state rather than the browser alone
        e.preventDefault()
        onCloseRef.current()
      }}
      onClick={(e) => {
        // A click on the dialog element itself is a click on the backdrop
        if (e.target === e.currentTarget) onCloseRef.current()
      }}
      className="m-auto w-[calc(100%-2rem)] max-w-md rounded-2xl border border-line bg-surface p-0 text-fg shadow-overlay backdrop:bg-black/60"
    >
      <div className="p-6">
        <h2 id={titleId} className="text-xl font-medium text-fg">
          Welcome to the demo
        </h2>
        <p className="mt-2 text-sm text-fg-2">
          You're signed in as a guest. No account needed.
        </p>

        <ul className="mt-5 space-y-4">
          <li className="flex gap-3">
            <MessageSquareText className="mt-0.5 h-[18px] w-[18px] shrink-0 text-fg-2" strokeWidth={1.5} aria-hidden="true" />
            <p className="text-sm text-fg-2">
              <span className="font-medium text-fg">Chat</span> has an example research
              conversation with cited papers. Ask your own questions too.
            </p>
          </li>
          <li className="flex gap-3">
            <Dumbbell className="mt-0.5 h-[18px] w-[18px] shrink-0 text-fg-2" strokeWidth={1.5} aria-hidden="true" />
            <p className="text-sm text-fg-2">
              <span className="font-medium text-fg">Workouts</span> has 12 weeks of sample
              training. Log your own sessions if you like.
            </p>
          </li>
        </ul>

        <button
          type="button"
          autoFocus
          onClick={() => onCloseRef.current()}
          className="mt-6 h-11 w-full rounded-lg bg-accent font-medium text-white transition-colors hover:bg-accent-hover"
        >
          Start exploring
        </button>
      </div>
    </dialog>
  )
}
