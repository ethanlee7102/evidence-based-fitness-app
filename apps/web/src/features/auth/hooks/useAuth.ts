import { createContext, useContext, useEffect, useState } from 'react'
import { AuthError, User, Session, isAuthRetryableFetchError } from '@supabase/supabase-js'
import { supabase } from '../../../lib/supabase'
import { getCaptchaToken } from '../../../lib/captcha'

interface AuthContextType {
  user: User | null
  session: Session | null
  loading: boolean
  signUp: (email: string, password: string) => Promise<void>
  signIn: (email: string, password: string) => Promise<void>
  signInAsGuest: () => Promise<void>
  /** Sign in or sign up with Google (redirects to Google and back). */
  signInWithGoogle: () => Promise<void>
  /** Guest only: keep this account (same user id, so its workouts and chats stay) by
   * linking a Google identity. Redirects to Google and back. */
  saveGuestWithGoogle: () => Promise<void>
  /** Guest only: keep this account by giving it an email + password. */
  saveGuestWithEmail: (email: string, password: string) => Promise<void>
  /** A visitor-ready message when a Google redirect came back with an error, else null. */
  redirectError: string | null
  clearRedirectError: () => void
  signOut: () => Promise<void>
}

export const AuthContext = createContext<AuthContextType | undefined>(undefined)

export function useAuth() {
  const context = useContext(AuthContext)
  if (context === undefined) {
    throw new Error('useAuth must be used within an AuthProvider')
  }
  return context
}

/** True when the current session is an anonymous (guest demo) user. */
export function useIsGuest() {
  const { user } = useAuth()
  return user?.is_anonymous === true
}

// Supabase error codes -> text a visitor can act on. Anything else keeps Supabase's own
// message, which is already readable (e.g. "Password should be at least 6 characters").
const FRIENDLY: Record<string, string> = {
  captcha_failed: "We couldn't confirm you're not a bot. Please try again.",
  email_exists: 'That email already has an account. Sign in instead.',
  user_already_exists: 'That email already has an account. Sign in instead.',
  identity_already_exists: 'That Google account already has its own account. Sign in with Google instead.',
  manual_linking_disabled: "Saving your progress isn't available right now. Please try again later.",
  anonymous_provider_disabled: "The demo isn't available right now. Please try again later.",
  signup_disabled: "Sign-ups aren't available right now. Please try again later.",
  invalid_credentials: 'Wrong email or password.',
  over_request_rate_limit: 'Too many attempts. Please wait a minute and try again.',
  over_email_send_rate_limit: 'Too many attempts. Please wait a minute and try again.',
}
const GUEST_DATA_NOTE = " This guest session's data stays here."
const OFFLINE = "Couldn't reach the server. Check your connection and try again."
const MIN_PASSWORD = 6 // Supabase's default minimum; the server enforces the real rule

function friendly(error: AuthError | { code?: string; message: string }): Error {
  if (error instanceof Error && isAuthRetryableFetchError(error)) return new Error(OFFLINE)
  return new Error((error.code && FRIENDLY[error.code]) || error.message)
}

/** For the guest-save flows: the same messages, plus that nothing was lost. */
function friendlyForGuest(error: AuthError): Error {
  const e = friendly(error)
  return error.code && ['email_exists', 'user_already_exists', 'identity_already_exists'].includes(error.code)
    ? new Error(e.message + GUEST_DATA_NOTE)
    : e
}

const REDIRECT_PARAMS = ['error', 'error_code', 'error_description']

// Errors that come back in the URL: from Google sign-in, and from Supabase's email
// links (confirmation, magic link), which use the same parameters.
const REDIRECT_FRIENDLY: Record<string, string> = {
  ...FRIENDLY,
  otp_expired: 'That link has expired or was already used. Please try again.',
  flow_state_expired: 'Sign-in took too long. Please try again.',
}

/** An OAuth redirect that failed comes back with error details in the URL (hash and/or
 * query). Read them, then remove just those parameters, keeping the router's state.
 * Called once at module load: React StrictMode runs state initialisers twice in dev,
 * and the second call would find the URL already cleaned. */
function takeRedirectError(): string | null {
  if (typeof window === 'undefined') return null
  const url = new URL(window.location.href)
  const hash = new URLSearchParams(url.hash.slice(1))
  const code = hash.get('error_code') ?? url.searchParams.get('error_code')
  const error = hash.get('error') ?? url.searchParams.get('error')
  if (!code && !error) return null
  REDIRECT_PARAMS.forEach((p) => {
    hash.delete(p)
    url.searchParams.delete(p)
  })
  url.hash = hash.toString()
  window.history.replaceState(window.history.state, '', url)
  // A provider's own wording (e.g. Google's "access_denied" when the visitor cancels)
  // isn't written for visitors: known codes get our text, the rest a fixed message.
  return (code && REDIRECT_FRIENDLY[code]) || "Sign-in didn't complete. Please try again."
}

const initialRedirectError = takeRedirectError()

export function useAuthProvider() {
  const [user, setUser] = useState<User | null>(null)
  const [session, setSession] = useState<Session | null>(null)
  const [loading, setLoading] = useState(true)
  const [redirectError, setRedirectError] = useState<string | null>(initialRedirectError)

  useEffect(() => {
    supabase.auth.getSession()
      .then(({ data: { session } }) => {
        setSession(session)
        setUser(session?.user ?? null)
      })
      .catch((error) => {
        console.error('Failed to get session:', error)
      })
      .finally(() => {
        setLoading(false)
      })

    const {
      data: { subscription },
    } = supabase.auth.onAuthStateChange((_event, session) => {
      setSession(session)
      setUser(session?.user ?? null)
    })

    return () => subscription.unsubscribe()
  }, [])

  const signUp = async (email: string, password: string) => {
    const captchaToken = await getCaptchaToken()
    const { error } = await supabase.auth.signUp({
      email: email.trim(),
      password,
      options: { captchaToken },
    })
    if (error) throw friendly(error)
  }

  const signIn = async (email: string, password: string) => {
    const captchaToken = await getCaptchaToken()
    const { error } = await supabase.auth.signInWithPassword({
      email: email.trim(),
      password,
      options: { captchaToken },
    })
    if (error) throw friendly(error)
  }

  const signInAsGuest = async () => {
    const captchaToken = await getCaptchaToken()
    const { error } = await supabase.auth.signInAnonymously({ options: { captchaToken } })
    if (error) throw friendly(error)
  }

  const signInWithGoogle = async () => {
    // Back to the app after Google; must be listed in Supabase → Authentication →
    // URL Configuration → Redirect URLs.
    const { error } = await supabase.auth.signInWithOAuth({
      provider: 'google',
      options: { redirectTo: `${window.location.origin}/dashboard/home` },
    })
    if (error) throw friendly(error)
  }

  const requireGuest = () => {
    if (!user?.is_anonymous) throw new Error('This is only for demo guests.')
  }

  const saveGuestWithGoogle = async () => {
    requireGuest()
    // Same user id afterwards: is_anonymous becomes false, the guest cleanup (72 h) no
    // longer applies, and their workouts and chats stay. Needs "Allow manual linking".
    // A fixed path: redirectTo must match Supabase's Redirect URLs allow-list.
    const { error } = await supabase.auth.linkIdentity({
      provider: 'google',
      options: { redirectTo: `${window.location.origin}/dashboard/home` },
    })
    if (error) throw friendlyForGuest(error)
  }

  const saveGuestWithEmail = async (rawEmail: string, password: string) => {
    const email = rawEmail.trim()
    // Checked BEFORE step 1: once the email is set the account is no longer a guest, so
    // a password rejected at step 2 would leave it with no way to sign in.
    if (password.length < MIN_PASSWORD) {
      throw new Error(`Use a password of at least ${MIN_PASSWORD} characters.`)
    }
    // A retry after step 2 failed: step 1 already made this a permanent account with
    // this email, so it is no longer a guest. Go straight to the password. (Any signed-in
    // user may set their own password, so this allows nothing new.)
    const finishingSave =
      user !== null && !user.is_anonymous && user.email?.toLowerCase() === email.toLowerCase()
    if (finishingSave) {
      await setPasswordAndRefresh(password)
      return
    }
    // The same retry, with the email typed differently: the address can't change now.
    if (user && !user.is_anonymous && user.email) {
      throw new Error(`Your progress is saved as ${user.email}. Enter that email to set its password.`)
    }
    requireGuest()
    // Supabase only lets an anonymous user set a password once its email counts as
    // verified, so: email first, then password. With "Confirm email" off the email is
    // verified immediately; with it on, step 1 only records a pending address and sends
    // an email Supabase's built-in mailer can't deliver to visitors, so say so instead
    // of failing at step 2 with a confusing error.
    const { data, error } = await supabase.auth.updateUser({ email })
    if (error) throw friendlyForGuest(error)
    if (data.user?.email?.toLowerCase() !== email.toLowerCase()) {
      console.warn('saveGuestWithEmail: email change is pending confirmation ("Confirm email" is on)')
      throw new Error("Saving with email isn't available right now. Please use Google instead.")
    }
    await setPasswordAndRefresh(password)
  }

  /** Step 2 of saving with email (and its retry). */
  const setPasswordAndRefresh = async (password: string) => {
    const { error: passwordError } = await supabase.auth.updateUser({ password })
    if (passwordError) {
      throw new Error(`${friendly(passwordError).message} Your email is saved: try the password again to finish.`)
    }
    // The access token still says is_anonymous: true until it's refreshed; refresh now so
    // the app (and RLS) treat this as the permanent account straight away. The save
    // itself succeeded, so a failed refresh isn't the visitor's problem: retry once, and
    // otherwise the next automatic refresh (within the hour) catches up.
    for (let attempt = 1; attempt <= 2; attempt++) {
      const { error } = await supabase.auth.refreshSession()
      if (!error) return
      if (attempt === 2) console.warn('saveGuestWithEmail: session refresh failed after saving:', error)
    }
  }

  const signOut = async () => {
    const { error } = await supabase.auth.signOut()
    if (error) throw friendly(error)
  }

  return {
    user,
    session,
    loading,
    signUp,
    signIn,
    signInAsGuest,
    signInWithGoogle,
    saveGuestWithGoogle,
    saveGuestWithEmail,
    redirectError,
    clearRedirectError: () => setRedirectError(null),
    signOut,
  }
}
