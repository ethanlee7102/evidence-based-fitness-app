import { useCallback, useEffect, useId, useMemo, useRef, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { X } from 'lucide-react'
import { ModalDialog } from '../../../shared/components'
import { useAuth, useGuestSaveState } from '../hooks'
import { SaveProgressContext } from '../hooks/useSaveProgress'
import { GoogleButton } from './GoogleButton'

/**
 * Owns the guest save-progress dialog. Mounted at app level, above the route guards:
 * completing a save resets the profile, and OnboardingRoute then sends the visitor to
 * /onboarding. A dialog inside the dashboard would unmount at that moment, before
 * telling them the save worked; here it stays open over the onboarding screen.
 */
export function SaveProgressProvider({ children }: { children: React.ReactNode }) {
  const [open, setOpen] = useState(false)
  const openSaveProgress = useCallback(() => setOpen(true), [])
  const close = useCallback(() => setOpen(false), [])

  // An email save stopped after its first step (closed mid-save, or a reload): the
  // account has an email but no password, and signing out would lock it. Bring the
  // dialog back once per page load so they can finish; they can still close it.
  const saveState = useGuestSaveState()
  const offeredToFinish = useRef(false)
  useEffect(() => {
    if (saveState === 'needs-password' && !offeredToFinish.current) {
      offeredToFinish.current = true
      setOpen(true)
    }
  }, [saveState])
  const value = useMemo(() => ({ openSaveProgress }), [openSaveProgress])

  return (
    <SaveProgressContext.Provider value={value}>
      {children}
      {open && <SaveProgressDialog onClose={close} />}
    </SaveProgressContext.Provider>
  )
}

/** form -> (finish: saved, but the session refresh failed) -> done */
type Phase = 'form' | 'finish' | 'done'
type Pending = 'google' | 'email' | 'finish' | null

const INPUT =
  'w-full px-4 py-2 bg-raised border border-line rounded-lg focus:outline-none focus:border-accent transition-colors disabled:opacity-60'
const PRIMARY =
  'h-11 w-full rounded-lg bg-accent font-medium text-white transition-colors hover:bg-accent-hover disabled:cursor-not-allowed disabled:bg-raised-2 disabled:text-fg-2'

function SaveProgressDialog({ onClose }: { onClose: () => void }) {
  const { user, saveGuestWithGoogle, saveGuestWithEmail, refreshSession } = useAuth()
  const saveState = useGuestSaveState()
  const navigate = useNavigate()
  const titleId = useId()
  const emailId = useId()
  const passwordId = useId()

  // Opened on an unfinished save: saved but not refreshed goes straight to Finish
  // (asking for the password again would silently replace it); email saved but no
  // password fills in the email, which can't change now. Captured at open: mid-save
  // the state moves on its own and must not reshape the form under the visitor.
  const [phase, setPhase] = useState<Phase>(saveState === 'needs-refresh' ? 'finish' : 'form')
  const [resuming] = useState(saveState === 'needs-password')
  const [pending, setPending] = useState<Pending>(null)
  const [error, setError] = useState<string | null>(null)
  const [email, setEmail] = useState(() => (saveState === 'needs-password' ? user?.email ?? '' : ''))
  const [password, setPassword] = useState('')
  const emailRef = useRef<HTMLInputElement>(null)
  const passwordRef = useRef<HTMLInputElement>(null)

  // Waiting on Finish while the session refreshed by itself: nothing left to do.
  useEffect(() => {
    if (phase === 'finish' && saveState === 'none' && pending === null) setPhase('done')
  }, [phase, saveState, pending])

  // The inputs are disabled while a request runs, which drops keyboard focus; after a
  // failure put it back on the form (the error itself is announced via role="alert").
  useEffect(() => {
    if (error && phase === 'form') (resuming ? passwordRef : emailRef).current?.focus()
  }, [error, phase, resuming])

  // Signed out underneath us (e.g. in another tab): nothing left to save.
  useEffect(() => {
    if (!user) onClose()
  }, [user, onClose])

  const busy = pending !== null

  const fail = (err: unknown, fallback: string) => {
    setError(err instanceof Error ? err.message : fallback)
  }

  const saveWithGoogle = async () => {
    setError(null)
    setPending('google')
    try {
      await saveGuestWithGoogle() // on success the browser leaves for Google
    } catch (err) {
      fail(err, "Couldn't open Google. Please try again.")
      setPending(null)
    }
  }

  const saveWithEmail = async (e: React.FormEvent) => {
    e.preventDefault()
    setError(null)
    setPending('email')
    try {
      const { refreshed } = await saveGuestWithEmail(email, password)
      setPhase(refreshed ? 'done' : 'finish')
    } catch (err) {
      fail(err, "Couldn't save your progress. Please try again.")
    } finally {
      setPending(null)
    }
  }

  const finish = async () => {
    setError(null)
    setPending('finish')
    try {
      await refreshSession()
      setPhase('done')
    } catch (err) {
      fail(err, "Couldn't finish signing you in. Please try again.")
    } finally {
      setPending(null)
    }
  }

  const goToSetup = () => {
    onClose()
    navigate('/onboarding', { replace: true })
  }

  if (phase === 'done') {
    return (
      <ModalDialog labelledBy={titleId} onClose={goToSetup}>
        <div className="p-6">
          <h2 id={titleId} className="text-xl font-medium text-fg">
            Progress saved
          </h2>
          <p className="mt-2 text-sm text-fg-2">
            {user?.email ? (
              <>
                Your account is <span className="text-fg">{user.email}</span>.{' '}
              </>
            ) : null}
            Next, a short setup so answers fit your training.
          </p>
          <button type="button" autoFocus data-autofocus onClick={goToSetup} className={`mt-6 ${PRIMARY}`}>
            Continue
          </button>
        </div>
      </ModalDialog>
    )
  }

  return (
    <ModalDialog labelledBy={titleId} onClose={onClose} dismissible={!busy}>
      <div className="p-6">
        <div className="flex items-start justify-between gap-4">
          <h2 id={titleId} className="text-xl font-medium text-fg">
            {phase === 'finish' ? 'Almost done' : 'Save your progress'}
          </h2>
          <button
            type="button"
            onClick={onClose}
            disabled={busy}
            aria-label="Close"
            className="-mr-2 -mt-1 rounded-md p-2 text-fg-3 transition-colors hover:bg-raised hover:text-fg disabled:opacity-40"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        {phase === 'finish' ? (
          <>
            <p className="mt-2 text-sm text-fg-2">
              Your progress is saved, but we couldn't finish signing you in.
            </p>
            {error && <ErrorBox message={error} />}
            <button type="button" autoFocus data-autofocus onClick={finish} disabled={busy} className={`mt-6 ${PRIMARY}`}>
              {pending === 'finish' ? 'Finishing...' : 'Finish'}
            </button>
          </>
        ) : (
          <>
            <p className="mt-2 text-sm text-fg-2">
              {resuming
                ? 'Your email is saved. Enter a password to finish.'
                : "Keep the workouts you've logged and your chats. The sample training goes away, and a short setup tailors answers to you."}
            </p>

            {error && <ErrorBox message={error} />}

            {/* Linking Google needs a guest account; part-way through an email save it
                isn't one any more, so only the email form can finish. */}
            {user?.is_anonymous && (
              <>
                <div className="mt-5">
                  <GoogleButton onClick={saveWithGoogle} pending={pending === 'google'} disabled={busy} />
                </div>
                <div className="mt-5 flex items-center">
                  <div className="flex-grow border-t border-line" />
                  <span className="mx-3 text-xs text-fg-3">or use email</span>
                  <div className="flex-grow border-t border-line" />
                </div>
              </>
            )}

            <form onSubmit={saveWithEmail} className="mt-5 space-y-4">
              <div>
                <label htmlFor={emailId} className="mb-1 block text-sm font-medium text-fg-2">
                  Email
                </label>
                <input
                  ref={emailRef}
                  id={emailId}
                  type="email"
                  autoComplete="email"
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  required
                  readOnly={resuming}
                  disabled={busy}
                  className={INPUT}
                />
              </div>
              <div>
                <label htmlFor={passwordId} className="mb-1 block text-sm font-medium text-fg-2">
                  Password
                </label>
                <input
                  ref={passwordRef}
                  data-autofocus={resuming || undefined}
                  id={passwordId}
                  type="password"
                  autoComplete="new-password"
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  required
                  minLength={6}
                  disabled={busy}
                  className={INPUT}
                />
              </div>
              <button type="submit" disabled={busy} className={PRIMARY}>
                {pending === 'email' ? 'Saving...' : 'Save with email'}
              </button>
            </form>
          </>
        )}
      </div>
    </ModalDialog>
  )
}

function ErrorBox({ message }: { message: string }) {
  return (
    <div role="alert" className="mt-4 rounded-lg border border-negative/50 bg-negative/20 p-3 text-sm text-negative">
      {message}
    </div>
  )
}
