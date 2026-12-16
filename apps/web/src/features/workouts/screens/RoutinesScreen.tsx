import { useState, useCallback, useRef } from 'react'
import { useQueryClient } from '@tanstack/react-query'
import { Link } from 'react-router-dom'
import { ChevronLeft, Plus } from 'lucide-react'
import { useAuth } from '../../auth/hooks/useAuth'
import { useRoutines } from '../hooks/useRoutines'
import { RoutineCard } from '../components/RoutineCard'
import { RoutineBuilderModal } from '../components/RoutineBuilderModal'
import { startWorkoutFromRoutine } from '../services/workoutService'
import { routineDetailQuery } from '../queries'
import { useQueryScope } from '../../../shared/query'
import { ActiveWorkoutModal } from '../components/ActiveWorkoutModal'
import type { Routine } from '../types'
import { Button, Loading, useConfirm } from '../../../shared/components'

export function RoutinesScreen() {
  const { session: authSession } = useAuth()
  const token = authSession?.access_token
  const client = useQueryClient()
  const { uid } = useQueryScope()

  const { routines, isLoading, error, deleteRoutine, duplicateRoutine } = useRoutines()

  const [showBuilder, setShowBuilder] = useState(false)
  const [editRoutine, setEditRoutine] = useState<Routine | null>(null)
  const [showActiveWorkout, setShowActiveWorkout] = useState(false)
  const [resumeWorkoutId, setResumeWorkoutId] = useState<string | null>(null)
  const [startingRoutineId, setStartingRoutineId] = useState<string | null>(null)

  const handleNewRoutine = useCallback(() => {
    setEditRoutine(null)
    setShowBuilder(true)
  }, [])

  const handleEditRoutine = useCallback(async (routineId: string) => {
    if (!token) return
    try {
      const full = await client.fetchQuery(routineDetailQuery(uid, routineId))
      setEditRoutine(full)
      setShowBuilder(true)
    } catch (e) {
      console.error('Failed to load routine:', e)
    }
  }, [token, client, uid])

  const { confirm, dialog: confirmDialog } = useConfirm()
  const headingRef = useRef<HTMLHeadingElement>(null)
  const handleDeleteRoutine = useCallback(async (routineId: string) => {
    const name = routines.find((r) => r.id === routineId)?.name
    const ok = await confirm({
      title: name ? `Delete ${name}?` : 'Delete this routine?',
      body: 'Workouts you logged from it stay in your history.',
      confirmLabel: 'Delete routine',
      destructive: true,
    })
    if (!ok) return
    deleteRoutine(routineId)
    // The deleted card took the focused menu button with it: land on the page heading
    requestAnimationFrame(() => headingRef.current?.focus())
  }, [confirm, deleteRoutine, routines])

  const handleStartFromRoutine = useCallback(async (routineId: string) => {
    if (!token) return
    try {
      setStartingRoutineId(routineId)
      const workout = await startWorkoutFromRoutine(token, routineId)
      setResumeWorkoutId(workout.id)
      setShowActiveWorkout(true)
    } catch (e) {
      console.error('Failed to start workout from routine:', e)
    } finally {
      setStartingRoutineId(null)
    }
  }, [token])

  // The active workout refreshes history, stats and routine usage itself when it closes
  const handleWorkoutDone = useCallback(() => {
    setShowActiveWorkout(false)
    setResumeWorkoutId(null)
  }, [])

  const header = (
    <>
      <Link to="/dashboard/workouts" className="mb-4 inline-flex items-center text-sm text-fg-2 hover:text-fg">
        <ChevronLeft className="mr-1 h-4 w-4" strokeWidth={1.5} aria-hidden="true" />
        Back to workouts
      </Link>
      <div className="mb-6 flex items-center justify-between gap-4">
        <div className="min-w-0">
          <h1 ref={headingRef} tabIndex={-1} className="mb-1 text-3xl font-medium focus:outline-none">Routines</h1>
          <p className="text-fg-2">Workout templates you can start from</p>
        </div>
        {/* The empty state has its own button */}
        {!isLoading && routines.length > 0 && (
          <Button onClick={handleNewRoutine} className="flex shrink-0 items-center gap-2 whitespace-nowrap">
            <Plus className="h-4 w-4" strokeWidth={1.5} aria-hidden="true" />
            New routine
          </Button>
        )}
      </div>
    </>
  )

  if (isLoading) {
    return (
      <div className="max-w-4xl mx-auto">
        {header}
        <Loading className="py-12" />
      </div>
    )
  }

  return (
    <div className="max-w-4xl mx-auto">
      {header}

      {error && (
        <div className="bg-negative/10 border border-negative/40 rounded-lg p-3 mb-4 text-sm text-negative">
          {error}
        </div>
      )}

      {routines.length === 0 ? (
        <div className="bg-surface border border-line rounded-xl p-8 text-center">
          <h2 className="text-xl font-medium mb-2">No routines yet</h2>
          <p className="text-fg-2 mb-6">
            Save the exercises and sets you repeat, then start a workout from them in one tap.
          </p>
          <Button size="lg" onClick={handleNewRoutine}>
            Create your first routine
          </Button>
        </div>
      ) : (
        <ul className="space-y-3">
          {routines.map((r) => (
            <li key={r.id}>
              <RoutineCard
                routine={r}
                onStart={handleStartFromRoutine}
                onEdit={handleEditRoutine}
                onDuplicate={duplicateRoutine}
                onDelete={handleDeleteRoutine}
              />
            </li>
          ))}
        </ul>
      )}

      {startingRoutineId && (
        <div className="fixed inset-0 z-40 flex items-center justify-center bg-canvas/60">
          <Loading text="Starting workout…" />
        </div>
      )}

      {showBuilder && (
        <RoutineBuilderModal
          routine={editRoutine}
          onSave={() => {
            setShowBuilder(false)
            setEditRoutine(null)
          }}
          onClose={() => {
            setShowBuilder(false)
            setEditRoutine(null)
          }}
        />
      )}

      {showActiveWorkout && (
        <ActiveWorkoutModal
          resumeWorkoutId={resumeWorkoutId}
          onComplete={handleWorkoutDone}
          onClose={handleWorkoutDone}
        />
      )}

      {confirmDialog}
    </div>
  )
}
