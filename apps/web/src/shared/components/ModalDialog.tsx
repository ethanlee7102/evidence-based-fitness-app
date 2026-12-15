import { useEffect, useRef } from 'react'

interface ModalDialogProps {
  /** id of the element that names the dialog (its heading) */
  labelledBy: string
  /**
   * Escape or a backdrop click: a request, which may be declined (e.g. to ask first).
   * The dialog closes only when the parent unmounts it. Not called while `dismissible` is false.
   */
  onClose: () => void
  /** False while something is pending that the visitor shouldn't walk away from. */
  dismissible?: boolean
  /**
   * center: a card in the middle of the screen. sheet: full height, from the left edge.
   * fullscreen: a whole screen of its own (a workout being logged, a workout's detail).
   */
  variant?: 'center' | 'sheet' | 'fullscreen'
  children: React.ReactNode
}

const VARIANT_CLASSES = {
  center: 'm-auto w-[calc(100%-2rem)] max-w-md rounded-2xl border border-line bg-surface shadow-overlay',
  // The UA styles cap a dialog's size and centre it: undo both.
  sheet: 'm-0 mr-auto h-dvh max-h-none w-72 max-w-[85vw] border-r border-line bg-surface shadow-overlay',
  fullscreen: 'm-0 h-dvh max-h-none w-full max-w-none bg-canvas',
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
  // Set when a cancel already passed the close request on, so the close that may follow
  // (Chrome closes anyway on a repeated Escape) doesn't ask a second time
  const cancelledRef = useRef(false)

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
      // The opener may be gone by now (e.g. a route change while the dialog was open).
      // Then land on the page's main content rather than <body>, unless focus already
      // went somewhere (an enclosing dialog closing in the same commit refocused its own
      // opener) or another dialog is still open (the page behind is inert; that dialog
      // keeps focus).
      let target: HTMLElement | null = previouslyFocused
      if (!previouslyFocused?.isConnected) {
        const focusElsewhere = document.activeElement && document.activeElement !== document.body
        if (focusElsewhere || document.querySelector('dialog[open]')) return
        target = document.querySelector<HTMLElement>('main, h1')
      }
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
      onKeyDown={(e) => {
        // Escape is handled here, with the browser's default prevented, so the browser
        // never closes the dialog itself (Chrome does on a repeated Escape, even when its
        // cancel is prevented). Only the dialog the key happened in acts: keydown bubbles
        // out of nested dialogs, and a menu inside stops Escape before it gets here.
        cancelledRef.current = false // a fresh key press: any earlier cancel is spent
        if (e.key !== 'Escape' || e.defaultPrevented) return
        // Held down (auto-repeat would answer the confirm it just opened), or ending an
        // IME composition: not a request to close
        if (e.repeat || e.nativeEvent.isComposing) return
        const target = e.target as Element
        if (target.closest('dialog') !== e.currentTarget) return
        // The browser's first Escape in a filled search box clears it; let it
        if (target instanceof HTMLInputElement && target.type === 'search' && target.value) return
        e.preventDefault()
        requestClose()
      }}
      onCancel={(e) => {
        // Other ways to cancel (e.g. a phone's back gesture). React passes a nested
        // dialog's cancel and close up the component tree: those belong to the inner one.
        if (e.target !== e.currentTarget) return
        e.preventDefault()
        cancelledRef.current = true
        requestClose()
      }}
      onClose={(e) => {
        if (e.target !== e.currentTarget) return
        const askedAlready = cancelledRef.current
        cancelledRef.current = false
        // The browser closed it on its own. Keep React in charge: put it back, and pass
        // the request on unless the cancel before it already did. The parent may decline
        // (or ask first); if it unmounts the dialog, the cleanup closes it again. The
        // event is queued, so it can arrive after the dialog was shown again (StrictMode's
        // second effect run): then it's stale.
        if (closingRef.current || dialogRef.current?.open) return
        dialogRef.current?.showModal()
        // Showing it again put it above any dialog opened inside it: raise those back
        dialogRef.current?.querySelectorAll<HTMLDialogElement>('dialog[open]').forEach((inner) => {
          inner.close()
          inner.showModal()
        })
        if (!askedAlready) requestClose()
      }}
      onPointerDown={(e) => {
        cancelledRef.current = false
        pressedOnBackdrop.current = e.target === e.currentTarget
      }}
      onClick={(e) => {
        // A click on the dialog element itself is a click on the backdrop; it must
        // also have started there. A fullscreen dialog has no backdrop: a click beside
        // its centred column lands on the dialog too, and must not close it.
        if (variant !== 'fullscreen' && e.target === e.currentTarget && pressedOnBackdrop.current) requestClose()
        pressedOnBackdrop.current = false
      }}
      className={`${VARIANT_CLASSES[variant]} p-0 text-fg backdrop:bg-black/60`}
    >
      {children}
    </dialog>
  )
}
