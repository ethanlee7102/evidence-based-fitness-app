import { useId } from 'react'
import { ModalDialog } from './ModalDialog'
import { Button } from './Button'

export interface ConfirmOptions {
  title: string
  body?: string
  confirmLabel: string
  /** red confirm button, for deletes */
  destructive?: boolean
}

/** A yes/no question in a modal. Open it with useConfirm() rather than directly. */
export function ConfirmDialog({
  title,
  body,
  confirmLabel,
  destructive = false,
  onAnswer,
}: ConfirmOptions & { onAnswer: (ok: boolean) => void }) {
  const titleId = useId()
  return (
    <ModalDialog labelledBy={titleId} onClose={() => onAnswer(false)}>
      <div className="p-6">
        <h2 id={titleId} className="text-lg font-medium">
          {title}
        </h2>
        {body && <p className="mt-2 text-sm text-fg-2">{body}</p>}
        <div className="mt-6 flex justify-end gap-3">
          {/* Cancel takes first focus: Enter on an unexpected dialog must not delete */}
          <Button variant="secondary" onClick={() => onAnswer(false)} data-autofocus>
            Cancel
          </Button>
          <Button variant={destructive ? 'danger' : 'primary'} onClick={() => onAnswer(true)}>
            {confirmLabel}
          </Button>
        </div>
      </div>
    </ModalDialog>
  )
}
