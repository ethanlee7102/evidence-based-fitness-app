import { createContext, useContext } from 'react'

interface SaveProgressContextType {
  /** Open the guest "save your progress" dialog. */
  openSaveProgress: () => void
}

export const SaveProgressContext = createContext<SaveProgressContextType | undefined>(undefined)

/** Opens the guest save-progress dialog, which lives at app level (SaveProgressProvider)
 * so it survives the redirect to onboarding that completing a save triggers. */
export function useSaveProgress() {
  const context = useContext(SaveProgressContext)
  if (context === undefined) {
    throw new Error('useSaveProgress must be used within a SaveProgressProvider')
  }
  return context
}
