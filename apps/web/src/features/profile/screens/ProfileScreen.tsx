import { LogOut } from 'lucide-react'
import { useProfile } from '../../onboarding/hooks'
import { useDashboardNav } from '../../dashboard/hooks'

export function ProfileScreen() {
  const { profile } = useProfile()
  const { signOutAndLeave, signOutLabel } = useDashboardNav()

  return (
    <div className="max-w-4xl mx-auto">
      <h1 className="text-3xl font-medium mb-2">Profile</h1>
      <p className="text-fg-2 mb-8">Manage your account and preferences.</p>

      <div className="space-y-6">
        <div className="bg-surface border border-line rounded-xl p-6">
          <h2 className="text-lg font-semibold mb-4">Personal Info</h2>
          <div className="grid gap-4 md:grid-cols-2">
            <div>
              <label className="block text-sm text-fg-2 mb-1">Display Name</label>
              <p className="text-fg">{profile?.displayName || 'Not set'}</p>
            </div>
            <div>
              <label className="block text-sm text-fg-2 mb-1">Experience Level</label>
              <p className="text-fg capitalize">{profile?.experienceLevel || 'Not set'}</p>
            </div>
            <div>
              <label className="block text-sm text-fg-2 mb-1">Goal</label>
              <p className="text-fg capitalize">{profile?.goal?.replace(/_/g, ' ') || 'Not set'}</p>
            </div>
            <div>
              <label className="block text-sm text-fg-2 mb-1">Workouts per Week</label>
              <p className="text-fg">{profile?.workoutDaysPerWeek || 'Not set'}</p>
            </div>
          </div>
        </div>

        {/* On phones the sidebar (and its sign-out button) is hidden, so this is
            the only way out; on desktop it simply mirrors the sidebar. */}
        <div className="bg-surface border border-line rounded-xl p-6">
          <h2 className="text-lg font-semibold mb-4">Account</h2>
          <button
            type="button"
            onClick={signOutAndLeave}
            className="inline-flex items-center gap-2 px-4 py-2.5 rounded-lg border border-line-strong text-fg hover:bg-raised-2 transition-colors"
          >
            <LogOut className="w-4 h-4" aria-hidden="true" />
            {signOutLabel}
          </button>
        </div>
      </div>
    </div>
  )
}
