import { useState, useCallback } from 'react'
import { useQueryClient } from '@tanstack/react-query'
import { useAuth } from '../../auth/hooks/useAuth'
import { qk, useQueryScope } from '../../../shared/query'
import { saveWorkoutAsRoutine } from '../services/workoutService'

interface SaveAsRoutineModalProps {
  workoutId: string
  onSaved: () => void
  onClose: () => void
}

export function SaveAsRoutineModal({ workoutId, onSaved, onClose }: SaveAsRoutineModalProps) {
  const { session: authSession } = useAuth()
  const token = authSession?.access_token
  const client = useQueryClient()
  const { uid } = useQueryScope()

  const [name, setName] = useState('')
  const [isSaving, setIsSaving] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const handleSave = useCallback(async () => {
    if (!token || !name.trim()) {
      setError('Enter a routine name')
      return
    }

    setIsSaving(true)
    setError(null)

    try {
      await saveWorkoutAsRoutine(token, workoutId, name.trim())
      void client.invalidateQueries({ queryKey: qk.routines.all(uid) })
      onSaved()
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Failed to save routine')
    } finally {
      setIsSaving(false)
    }
  }, [token, workoutId, name, onSaved, client, uid])

  return (
    <div className="fixed inset-0 z-[60] flex items-center justify-center">
      <div className="absolute inset-0 bg-black/60" onClick={onClose} />

      <div className="relative z-10 bg-surface border border-line rounded-2xl w-full max-w-sm mx-4 p-6">
        <h2 className="text-lg font-semibold mb-4">Save as Routine</h2>

        {error && (
          <div className="bg-negative/10 border border-negative/40 rounded-lg p-2 mb-3 text-xs text-negative">
            {error}
          </div>
        )}

        <input
          type="text"
          value={name}
          onChange={(e) => setName(e.target.value)}
          placeholder="Routine name (e.g. Push Day)"
          maxLength={100}
          autoFocus
          className="w-full bg-raised border border-line rounded-lg px-4 py-2.5 text-sm placeholder-fg-3 focus:outline-none focus:border-accent mb-4"
          onKeyDown={(e) => {
            if (e.key === 'Enter') handleSave()
          }}
        />

        <div className="flex gap-3">
          <button
            type="button"
            onClick={onClose}
            className="flex-1 py-2 text-sm text-fg-2 hover:text-fg border border-line rounded-lg transition-colors"
          >
            Cancel
          </button>
          <button
            type="button"
            onClick={handleSave}
            disabled={isSaving || !name.trim()}
            className="flex-1 py-2 text-sm font-medium bg-accent hover:bg-accent-hover text-white rounded-lg transition-colors disabled:opacity-50"
          >
            {isSaving ? 'Saving...' : 'Save'}
          </button>
        </div>
      </div>
    </div>
  )
}
