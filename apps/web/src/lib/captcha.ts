/**
 * Cloudflare Turnstile CAPTCHA for Supabase Auth sign-ins (guest demo, email sign-up,
 * email sign-in). Supabase verifies the token server-side once CAPTCHA protection is
 * switched on in the project (Authentication → Attack Protection).
 *
 * Off unless VITE_TURNSTILE_SITE_KEY is set: then getCaptchaToken() returns undefined
 * and the sign-in calls behave exactly as before. ORDER MATTERS when turning it on:
 * deploy the frontend with the site key first, then enable CAPTCHA in Supabase, or every
 * sign-in (including "Try the demo") is refused for lack of a token.
 *
 * Loaded from Cloudflare's script (no npm dependency). The widget is invisible unless
 * Cloudflare decides to show a challenge; then it appears in `.captcha-container` (a panel
 * at the bottom of the page, styled in index.css). Tokens are single-use, so each sign-in
 * gets a new one.
 * Test site keys (localhost): 1x00000000000000000000AA always passes,
 * 2x00000000000000000000AB always blocks, 3x00000000000000000000FF forces a challenge;
 * the matching always-pass secret for Supabase is 1x0000000000000000000000000000000AA.
 */

const SITE_KEY = import.meta.env.VITE_TURNSTILE_SITE_KEY as string | undefined
const SCRIPT_URL = 'https://challenges.cloudflare.com/turnstile/v0/api.js?render=explicit'
// Loading the script + an invisible check; paused while the visitor solves a challenge.
const TIMEOUT_MS = 30_000

interface TurnstileOptions {
  sitekey: string
  appearance?: 'always' | 'execute' | 'interaction-only'
  callback: (token: string) => void
  'error-callback': () => void
  'expired-callback': () => void
  'timeout-callback': () => void
  'before-interactive-callback': () => void
  'after-interactive-callback': () => void
}

declare global {
  interface Window {
    turnstile?: {
      render: (container: HTMLElement, options: TurnstileOptions) => string | undefined
      remove: (widgetId: string) => void
    }
  }
}

export const captchaEnabled = Boolean(SITE_KEY)

const FAILED = "We couldn't confirm you're not a bot. Please try again."

let scriptPromise: Promise<void> | null = null

function loadScript(): Promise<void> {
  if (window.turnstile) return Promise.resolve()
  if (!scriptPromise) {
    scriptPromise = new Promise((resolve, reject) => {
      const script = document.createElement('script')
      script.src = SCRIPT_URL
      script.async = true
      script.onload = () => {
        if (window.turnstile) {
          resolve()
        } else {
          forgetScript(script)
          reject(new Error(FAILED))
        }
      }
      script.onerror = () => {
        forgetScript(script)
        reject(new Error(FAILED))
      }
      document.head.appendChild(script)
    })
  }
  return scriptPromise
}

/** Drop a failed or stuck script so the next attempt loads it afresh. */
function forgetScript(script?: HTMLScriptElement) {
  scriptPromise = null
  ;(script ?? document.querySelector(`script[src="${SCRIPT_URL}"]`))?.remove()
}

/** Start loading Cloudflare's script early (e.g. when a sign-in screen mounts) so the
 * first click doesn't wait for it. Safe to call often; a no-op when CAPTCHA is off. */
export function preloadCaptcha(): void {
  if (SITE_KEY) loadScript().catch(() => {}) // a failure is retried on the real attempt
}

/** A fresh CAPTCHA token, or undefined when CAPTCHA is off. Throws a visitor-ready Error
 * if the check fails or takes too long. */
export async function getCaptchaToken(): Promise<string | undefined> {
  if (!SITE_KEY) return undefined
  const sitekey = SITE_KEY

  return new Promise((resolve, reject) => {
    let settled = false
    let widgetId: string | null = null
    let container: HTMLDivElement | null = null
    let timer = 0

    const finish = (fn: () => void) => {
      if (settled) return
      settled = true
      window.clearTimeout(timer)
      if (widgetId !== null) window.turnstile?.remove(widgetId)
      container?.remove()
      fn()
    }
    const fail = () => finish(() => reject(new Error(FAILED)))
    const startTimer = () => {
      window.clearTimeout(timer)
      timer = window.setTimeout(() => {
        if (!window.turnstile) forgetScript() // the script itself hung
        fail()
      }, TIMEOUT_MS)
    }

    startTimer() // covers loading the script too
    loadScript().then(() => {
      if (settled) return
      const turnstile = window.turnstile
      if (!turnstile) return fail()
      container = document.createElement('div')
      container.className = 'captcha-container' // placed and styled in index.css
      document.body.appendChild(container)
      try {
        widgetId =
          turnstile.render(container, {
            sitekey,
            appearance: 'interaction-only',
            callback: (token) => finish(() => resolve(token)),
            'error-callback': fail,
            'expired-callback': fail,
            'timeout-callback': fail,
            // A visible challenge: show its panel, and don't time the visitor out while
            // they solve it.
            'before-interactive-callback': () => {
              window.clearTimeout(timer)
              if (container) container.dataset.visible = 'true'
            },
            'after-interactive-callback': () => {
              if (container) delete container.dataset.visible
              startTimer()
            },
          }) ?? null
      } catch {
        fail()
      }
    }, fail)
  })
}
