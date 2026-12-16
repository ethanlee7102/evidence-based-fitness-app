import { useEffect, useId, useRef, useState } from 'react'
import { Check, MoreVertical, type LucideIcon } from 'lucide-react'

export interface MenuItem {
  label: string
  icon?: LucideIcon
  onSelect: () => void
  destructive?: boolean
  /** set on every item of a pick-one menu: the chosen one is marked */
  checked?: boolean
}

interface MenuProps {
  /** names the trigger for screen readers, e.g. "Options for Back Squat" */
  label: string
  items: MenuItem[]
  /** the trigger's icon; a vertical ellipsis by default */
  icon?: LucideIcon
  /** classes for the trigger (padding, colour) */
  triggerClassName?: string
  /** shown beside the trigger's icon, e.g. the current choice */
  triggerText?: string
}

/**
 * A small action menu behind a button: arrow keys move, Escape or a click outside
 * closes it and focus goes back to the button. Escape is kept from reaching an
 * enclosing dialog, so it closes the menu, not the screen.
 */
export function Menu({
  label,
  items,
  icon: Icon = MoreVertical,
  triggerClassName = 'p-2 text-fg-3 hover:text-fg',
  triggerText,
}: MenuProps) {
  const [open, setOpen] = useState(false)
  const rootRef = useRef<HTMLDivElement>(null)
  const triggerRef = useRef<HTMLButtonElement>(null)
  const listRef = useRef<HTMLDivElement>(null)
  const menuId = useId()

  useEffect(() => {
    if (!open) return
    // Start on the chosen item of a pick-one menu, else the first
    const list = listRef.current
    ;(list?.querySelector<HTMLElement>('[aria-checked="true"]') ?? list?.querySelector<HTMLElement>('[role^="menuitem"]'))?.focus()
    const onPointerDown = (e: PointerEvent) => {
      if (!rootRef.current?.contains(e.target as Node)) setOpen(false)
    }
    document.addEventListener('pointerdown', onPointerDown)
    return () => document.removeEventListener('pointerdown', onPointerDown)
  }, [open])

  const close = (refocus: boolean) => {
    setOpen(false)
    if (refocus) triggerRef.current?.focus()
  }

  const onKeyDown = (e: React.KeyboardEvent) => {
    if (e.key === 'Escape') {
      e.preventDefault() // no cancel event for the dialog around us
      e.stopPropagation()
      close(true)
      return
    }
    if (e.key === 'Tab') {
      setOpen(false)
      return
    }
    if (e.key !== 'ArrowDown' && e.key !== 'ArrowUp' && e.key !== 'Home' && e.key !== 'End') return
    e.preventDefault()
    const els = Array.from(listRef.current?.querySelectorAll<HTMLElement>('[role^="menuitem"]') ?? [])
    const i = els.indexOf(document.activeElement as HTMLElement)
    const next =
      e.key === 'Home' ? 0
      : e.key === 'End' ? els.length - 1
      : e.key === 'ArrowDown' ? (i + 1) % els.length
      : (i - 1 + els.length) % els.length
    els[next]?.focus()
  }

  return (
    // Clicks inside never reach a clickable parent (e.g. a card that opens on click)
    <div ref={rootRef} className="relative" onClick={(e) => e.stopPropagation()} onKeyDown={open ? onKeyDown : undefined}>
      <button
        ref={triggerRef}
        type="button"
        aria-label={label}
        aria-haspopup="menu"
        aria-expanded={open}
        aria-controls={open ? menuId : undefined}
        onClick={() => setOpen((o) => !o)}
        className={`flex items-center gap-1 rounded-md transition-colors ${triggerClassName}`}
      >
        <Icon className="h-4 w-4" strokeWidth={1.5} aria-hidden="true" />
        {triggerText && <span className="font-mono text-xs tabular-nums">{triggerText}</span>}
      </button>
      {open && (
        <div
          ref={listRef}
          id={menuId}
          role="menu"
          aria-label={label}
          className="absolute right-0 top-full z-20 mt-1 min-w-36 rounded-lg border border-line-strong bg-raised py-1 shadow-overlay"
        >
          {items.map(({ label: itemLabel, icon: ItemIcon, onSelect, destructive, checked }, i) => (
            <button
              key={`${i}-${itemLabel}`}
              type="button"
              role={checked === undefined ? 'menuitem' : 'menuitemradio'}
              aria-checked={checked}
              tabIndex={-1}
              onClick={() => {
                close(true)
                onSelect()
              }}
              className={`flex w-full items-center gap-2 px-3 py-2 text-left text-sm transition-colors hover:bg-raised-2 focus:bg-raised-2 focus:outline-none ${
                destructive ? 'text-negative' : 'text-fg-2 hover:text-fg'
              }`}
            >
              {ItemIcon && <ItemIcon className="h-4 w-4" strokeWidth={1.5} aria-hidden="true" />}
              {itemLabel}
              {checked && <Check className="ml-auto h-4 w-4 text-accent-text" strokeWidth={1.5} aria-hidden="true" />}
            </button>
          ))}
        </div>
      )}
    </div>
  )
}
