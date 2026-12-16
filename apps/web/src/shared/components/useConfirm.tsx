import { useCallback, useEffect, useRef, useState } from 'react'
import { ConfirmDialog, type ConfirmOptions } from './ConfirmDialog'

interface Pending extends ConfirmOptions {
  /** a new dialog per question, so focus starts on Cancel again even when asks follow each other */
  id: number
  resolve: (ok: boolean) => void
}

let nextId = 0

/**
 * An in-app replacement for window.confirm. Render `dialog` somewhere in the
 * component, then `if (await confirm({...})) ...`. Escape, the backdrop and
 * Cancel all answer false; so does unmounting while it is open.
 */
export function useConfirm() {
  const [pending, setPending] = useState<Pending | null>(null)
  const pendingRef = useRef<Pending | null>(null)
  pendingRef.current = pending

  const confirm = useCallback(
    (options: ConfirmOptions) =>
      new Promise<boolean>((resolve) => {
        pendingRef.current?.resolve(false) // a second ask replaces the first
        const next = { ...options, id: ++nextId, resolve }
        pendingRef.current = next // now, not at the next render: two asks in a row must see each other
        setPending(next)
      }),
    [],
  )

  useEffect(() => () => pendingRef.current?.resolve(false), [])

  const answer = (ok: boolean) => {
    pending?.resolve(ok)
    setPending(null)
  }

  const dialog = pending ? <ConfirmDialog key={pending.id} {...pending} onAnswer={answer} /> : null
  return { confirm, dialog }
}

