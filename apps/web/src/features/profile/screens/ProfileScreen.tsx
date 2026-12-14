import { LogOut } from 'lucide-react'
import { useProfile } from '../../onboarding/hooks'
import { useDashboardNav } from '../../dashboard/hooks'

export function ProfileScreen() {
  const { profile } = useProfile()
  const { signOutAndLeave, signOutLabel } = useDashboardNav()

  return (
    <div className="max-w-4xl mx-auto">
      <h1 className="text-3xl font-bold mb-2">Profile</h1>
      <p className="text-gray-400 mb-8">Manage your account and preferences.</p>

      <div className="space-y-6">
        <div className="bg-gray-800/50 border border-gray-700 rounded-xl p-6">
          <h2 className="text-lg font-semibold mb-4">Personal Info</h2>
          <div className="grid gap-4 md:grid-cols-2">
            <div>
              <label className="block text-sm text-gray-400 mb-1">Display Name</label>
              <p className="text-white">{profile?.displayName || 'Not set'}</p>
            </div>
            <div>
              <label className="block text-sm text-gray-400 mb-1">Experience Level</label>
              <p className="text-white capitalize">{profile?.experienceLevel || 'Not set'}</p>
            </div>
            <div>
              <label className="block text-sm text-gray-400 mb-1">Goal</label>
              <p className="text-white capitalize">{profile?.goal?.replace(/_/g, ' ') || 'Not set'}</p>
            </div>
            <div>
              <label className="block text-sm text-gray-400 mb-1">Workouts per Week</label>
              <p className="text-white">{profile?.workoutDaysPerWeek || 'Not set'}</p>
            </div>
          </div>
        </div>

        {/* On phones the sidebar (and its sign-out button) is hidden, so this is
            the only way out; on desktop it simply mirrors the sidebar. */}
        <div className="bg-gray-800/50 border border-gray-700 rounded-xl p-6">
          <h2 className="text-lg font-semibold mb-4">Account</h2>
          <button
            type="button"
            onClick={signOutAndLeave}
            className="inline-flex items-center gap-2 px-4 py-2.5 rounded-lg border border-gray-600 text-gray-200 hover:bg-gray-700 transition-colors"
          >
            <LogOut className="w-4 h-4" aria-hidden="true" />
            {signOutLabel}
          </button>
        </div>
      </div>
    </div>
  )
}
