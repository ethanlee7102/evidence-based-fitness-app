import { LogOut, Save } from 'lucide-react'
import { useId } from 'react'
import { useProfile } from '../../onboarding/hooks'
import { useDashboardNav } from '../../dashboard/hooks'
import { useUnitsSetting } from '../hooks'

const UNIT_OPTIONS = [
  { value: 'metric', label: 'kg' },
  { value: 'imperial', label: 'lb' },
] as const

export function ProfileScreen() {
  const { profile } = useProfile()
  const { isGuest, canSaveProgress, openSaveProgress, signOutAndLeave, signOutLabel } = useDashboardNav()
  const unitsSetting = useUnitsSetting()
  const units = profile?.unitsPreference ?? 'metric'
  const unitsLabelId = useId()

  return (
    <div className="max-w-4xl mx-auto">
      <h1 className="text-3xl font-medium mb-2">Profile</h1>
      <p className="text-fg-2 mb-8">Your details, units and account</p>

      <div className="space-y-6">
        <div className="bg-surface border border-line rounded-xl p-6">
          <h2 className="text-lg font-medium mb-4">Personal info</h2>
          <div className="grid gap-4 md:grid-cols-2">
            <div>
              <p className="text-sm text-fg-2 mb-1">Display name</p>
              <p className="text-fg">{profile?.displayName || 'Not set'}</p>
            </div>
            <div>
              <p className="text-sm text-fg-2 mb-1">Experience level</p>
              <p className="text-fg capitalize">{profile?.experienceLevel || 'Not set'}</p>
            </div>
            <div>
              <p className="text-sm text-fg-2 mb-1">Goal</p>
              <p className="text-fg capitalize">{profile?.goal?.replace(/_/g, ' ') || 'Not set'}</p>
            </div>
            <div>
              <p className="text-sm text-fg-2 mb-1">Workouts per week</p>
              <p className="text-fg">{profile?.workoutDaysPerWeek || 'Not set'}</p>
            </div>
          </div>
        </div>

        <div className="bg-surface border border-line rounded-xl p-6">
          <h2 className="text-lg font-medium mb-4">Preferences</h2>
          <div className="flex flex-wrap items-center justify-between gap-4">
            <div>
              <p id={unitsLabelId} className="text-fg">Weight units</p>
              <p className="text-sm text-fg-2">Every weight, volume and plate diagram uses these</p>
            </div>
            <div
              role="group"
              aria-labelledby={unitsLabelId}
              className="inline-flex rounded-lg border border-line-strong bg-raised p-1"
            >
              {UNIT_OPTIONS.map((option) => {
                const checked = units === option.value
                return (
                  <button
                    key={option.value}
                    type="button"
                    aria-pressed={checked}
                    disabled={!profile}
                    onClick={() => {
                      if (!checked) unitsSetting.mutate(option.value)
                    }}
                    className={`min-w-14 rounded-md px-4 py-1.5 font-mono text-sm transition-colors ${
                      checked ? 'bg-raised-2 text-fg' : 'text-fg-2 hover:text-fg'
                    }`}
                  >
                    {option.label}
                  </button>
                )
              })}
            </div>
          </div>
          {unitsSetting.isError && (
            <p role="alert" className="mt-3 text-sm text-negative">
              Couldn't save your units. Check your connection and try again.
            </p>
          )}
        </div>

        {/* On phones the sidebar (and its sign-out button) is hidden, so this is
            the only way out; on desktop it simply mirrors the sidebar. */}
        <div className="bg-surface border border-line rounded-xl p-6">
          <h2 className="text-lg font-medium mb-4">Account</h2>
          {isGuest && (
            <p className="text-sm text-fg-2 mb-4">
              This guest demo is cleared after 3 days. Save your progress to keep what you've logged.
            </p>
          )}
          <div className="flex flex-wrap gap-3">
            {canSaveProgress && (
              <button
                type="button"
                onClick={openSaveProgress}
                className="inline-flex items-center gap-2 px-4 py-2.5 rounded-lg bg-accent text-white font-medium hover:bg-accent-hover transition-colors"
              >
                <Save className="w-4 h-4" aria-hidden="true" />
                Save progress
              </button>
            )}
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
    </div>
  )
}
