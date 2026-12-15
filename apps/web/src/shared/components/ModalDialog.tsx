import { useEffect, useRef } from 'react'

interface ModalDialogProps {
  /** id of the element that names the dialog (its heading) */
  labelledBy: string
  /** Escape or a backdrop click. Not called while `dismissible` is false. */
  onClose: () => void
  /** False while something is pending that the visitor shouldn't walk away from. */
  dismissible?: boolean
  /** center: a card in the middle of the screen. sheet: full height, from the left edge. */
  variant?: 'center' | 'sheet'
  children: React.ReactNode
}

const VARIANT_CLASSES = {
  center: 'm-auto w-[calc(100%-2rem)] max-w-md rounded-2xl border border-line',
  // The UA styles cap a dialog's size and centre it: undo both.
  sheet: 'm-0 mr-auto h-dvh max-h-none w-72 max-w-[85vw] border-r border-line',
} as const

/**
 * A native <dialog> opened with showModal(): focus trap, an inert page behind and
 * Escape handling come from the browser. Focus returns to whatever had it before once
 * the dialog unmounts. Render it to open it; unmount it to close it. Put data-autofocus
 * on the element that should get focus when it opens.
 */
export function ModalDialog({
  labelledBy,
  onClose,
  dismissible = true,
  variant = 'center',
  children,
}: ModalDialogProps) {
  const dialogRef = useRef<HTMLDialogElement>(null)
  // Latest values without re-running the mount effect on every parent render.
  const onCloseRef = useRef(onClose)
  onCloseRef.current = onClose
  const dismissibleRef = useRef(dismissible)
  dismissibleRef.current = dismissible
  // Set while React itself closes the dialog (unmount), to tell that apart from the
  // browser closing it.
  const closingRef = useRef(false)
  // Where the current click started: a drag from an input that ends on the backdrop
  // must not count as a backdrop click.
  const pressedOnBackdrop = useRef(false)

  useEffect(() => {
    const dialog = dialogRef.current
    if (!dialog) return
    closingRef.current = false // StrictMode runs this effect twice in development
    const previouslyFocused = document.activeElement as HTMLElement | null
    dialog.showModal()
    // showModal() focuses the first focusable element (often a close button), after
    // React's autoFocus already ran. Mark the intended first focus with data-autofocus.
    dialog.querySelector<HTMLElement>('[data-autofocus]')?.focus()
    return () => {
      closingRef.current = true
      if (dialog.open) dialog.close()
      // The opener may be gone by now (e.g. a route change while the dialog was open):
      // then land on the page's main content rather than <body>.
      const target = previouslyFocused?.isConnected
        ? previouslyFocused
        : document.querySelector<HTMLElement>('main, h1')
      if (target && target !== previouslyFocused && !target.hasAttribute('tabindex')) {
        target.setAttribute('tabindex', '-1')
      }
      target?.focus?.()
    }
  }, [])

  const requestClose = () => {
    if (dismissibleRef.current) onCloseRef.current()
  }

  return (
    <dialog
      ref={dialogRef}
      aria-labelledby={labelledBy}
      onCancel={(e) => {
        // Escape: close through React state rather than the browser alone
        e.preventDefault()
        requestClose()
      }}
      onClose={() => {
        // The browser closed it on its own: Chrome lets a second Escape through even
        // when the first was prevented. Keep React in charge: put it back while it
        // mustn't close, or else close it through state so it can be opened again.
        // The event is queued, so it can arrive after the dialog was shown again
        // (StrictMode's second effect run): then it's stale.
        if (closingRef.current || dialogRef.current?.open) return
        if (dismissibleRef.current) onCloseRef.current()
        else dialogRef.current?.showModal()
      }}
      onPointerDown={(e) => {
        pressedOnBackdrop.current = e.target === e.currentTarget
      }}
      onClick={(e) => {
        // A click on the dialog element itself is a click on the backdrop; it must
        // also have started there
        if (e.target === e.currentTarget && pressedOnBackdrop.current) requestClose()
        pressedOnBackdrop.current = false
      }}
      className={`${VARIANT_CLASSES[variant]} bg-surface p-0 text-fg shadow-overlay backdrop:bg-black/60`}
    >
      {children}
    </dialog>
  )
}
