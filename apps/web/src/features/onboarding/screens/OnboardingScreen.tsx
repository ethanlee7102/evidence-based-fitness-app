import { Navigate, useNavigate } from 'react-router-dom'
import {
  OnboardingLayout,
  StepBasicInfo,
  StepFitnessProfile,
  StepPhysicalStats,
  StepSchedule,
} from '../components'
import { useOnboarding, useProfile } from '../hooks'

export function OnboardingScreen() {
  const navigate = useNavigate()
  const {
    currentStep,
    totalSteps,
    formData,
    updateFormData,
    goToNextStep,
    goToPreviousStep,
    canGoNext,
    submitOnboarding,
    submitting,
    error,
  } = useOnboarding()

  const { profile, loading: profileLoading } = useProfile()

  const isLastStep = currentStep === totalSteps - 1

  const handleNext = async () => {
    if (isLastStep) {
      const success = await submitOnboarding()
      if (success) {
        navigate('/dashboard', { replace: true })
      }
    } else {
      goToNextStep()
    }
  }

  const renderStep = () => {
    switch (currentStep) {
      case 0:
        return <StepBasicInfo formData={formData} updateFormData={updateFormData} />
      case 1:
        return <StepPhysicalStats formData={formData} updateFormData={updateFormData} />
      case 2:
        return <StepFitnessProfile formData={formData} updateFormData={updateFormData} />
      case 3:
        return <StepSchedule formData={formData} updateFormData={updateFormData} />
      default:
        return null
    }
  }

  // Already onboarded (finished just now, or came back to this URL): nothing to fill in.
  // Hold the form until the profile is known so it doesn't flash before redirecting.
  if (profile?.onboardingCompleted) {
    return <Navigate to="/dashboard" replace />
  }
  if (profileLoading) return null

  return (
    <OnboardingLayout currentStep={currentStep}>
      {error && (
        <div className="mb-6 p-3 bg-negative/20 border border-negative/50 rounded-lg text-negative text-sm">
          {error}
        </div>
      )}

      {renderStep()}

      {/* Navigation buttons */}
      <div className="flex gap-3 mt-8">
        {currentStep > 0 && (
          <button
            type="button"
            onClick={goToPreviousStep}
            disabled={submitting}
            className="flex-1 py-3 bg-raised hover:bg-raised-2 disabled:bg-raised disabled:cursor-not-allowed rounded-lg font-medium transition-colors"
          >
            Back
          </button>
        )}
        <button
          type="button"
          onClick={handleNext}
          disabled={!canGoNext() || submitting}
          className="flex-1 py-3 bg-accent hover:bg-accent-hover disabled:bg-raised-2 disabled:cursor-not-allowed rounded-lg font-medium transition-colors"
        >
          {submitting ? 'Saving...' : isLastStep ? 'Complete Setup' : 'Continue'}
        </button>
      </div>
    </OnboardingLayout>
  )
}
