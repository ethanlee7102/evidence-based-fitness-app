/**
 * The is_anonymous claim of a Supabase access token, or null if it can't be read.
 *
 * This is what the database's row-level security sees (auth.jwt() ->> 'is_anonymous'),
 * so it, not user.is_anonymous, decides what a guest can do. The two disagree while a
 * guest saves with email: the user object stops being anonymous at the email step, but
 * the token keeps saying "guest" until the session is refreshed after the password step.
 */
export function tokenIsGuest(accessToken: string | undefined): boolean | null {
  if (!accessToken) return null
  try {
    const payload = accessToken.split('.')[1].replace(/-/g, '+').replace(/_/g, '/')
    const claims = JSON.parse(atob(payload.padEnd(payload.length + ((4 - (payload.length % 4)) % 4), '=')))
    return typeof claims.is_anonymous === 'boolean' ? claims.is_anonymous : null
  } catch {
    return null
  }
}
