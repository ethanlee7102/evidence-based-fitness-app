import { useState, useCallback, useId } from 'react'
import { useQueryClient } from '@tanstack/react-query'
import { useAuth } from '../../auth/hooks/useAuth'
import { qk, useQueryScope } from '../../../shared/query'
import { saveWorkoutAsRoutine } from '../services/workoutService'
import { Button, ModalDialog } from '../../../shared/components'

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

  const titleId = useId()

  return (
    <ModalDialog labelledBy={titleId} onClose={onClose} dismissible={!isSaving}>
      <form
        className="p-6"
        onSubmit={(e) => {
          e.preventDefault()
          void handleSave()
        }}
      >
        <h2 id={titleId} className="mb-4 text-lg font-medium">
          Save as routine
        </h2>

        {error && (
          <p role="alert" className="mb-3 rounded-lg border border-negative/40 bg-negative/10 p-2 text-sm text-negative">
            {error}
          </p>
        )}

        <label htmlFor={`${titleId}-name`} className="mb-1 block text-sm text-fg-2">
          Routine name
        </label>
        <input
          id={`${titleId}-name`}
          type="text"
          value={name}
          onChange={(e) => setName(e.target.value)}
          placeholder="e.g. Push day"
          maxLength={100}
          data-autofocus
          className="mb-6 w-full rounded-lg border border-line bg-raised px-4 py-2.5 text-base placeholder-fg-3 focus:border-accent focus:outline-none sm:text-sm"
        />

        <div className="flex gap-3">
          <Button type="button" variant="secondary" className="flex-1" onClick={onClose} disabled={isSaving}>
            Cancel
          </Button>
          <Button type="submit" className="flex-1" disabled={isSaving || !name.trim()}>
            {isSaving ? 'Saving…' : 'Save'}
          </Button>
        </div>
      </form>
    </ModalDialog>
  )
}
