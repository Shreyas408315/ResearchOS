import { useId, useRef, useState, type ReactNode } from 'react'
import { Link } from 'react-router-dom'
import { Dialog as DialogPrimitive } from '@base-ui/react/dialog'
import { Moon, Sun, X } from 'lucide-react'

export function Brand() {
  return (
    <Link to="/" className="brand" aria-label="ResearchOS home">
      <img width="33" height="33" src="/mark.svg" alt="" />
      <span>
        Research<span className="brand-os">OS</span>
      </span>
    </Link>
  )
}

export function ThemeToggle() {
  const [theme, setTheme] = useState(document.documentElement.dataset.theme || 'light')
  const next = theme === 'dark' ? 'light' : 'dark'
  return (
    <button
      type="button"
      className="icon-btn"
      aria-label={'Switch to ' + next + ' theme'}
      onClick={() => {
        document.documentElement.dataset.theme = next
        try {
          localStorage.setItem('researchos-theme', next)
        } catch {
          /* Storage may be disabled. */
        }
        setTheme(next)
      }}
    >
      {theme === 'dark' ? <Sun /> : <Moon />}
    </button>
  )
}

export function Field({
  label,
  error,
  children,
}: {
  label: string
  error?: string
  children: (id: string, hint?: string) => ReactNode
}) {
  const id = useId()
  return (
    <div className="field">
      <label htmlFor={id}>{label}</label>
      {children(id, error ? id + '-error' : undefined)}
      {error && (
        <span className="field-error" id={id + '-error'}>
          {error}
        </span>
      )}
    </div>
  )
}

export function Dialog({
  title,
  close,
  children,
  busy = false,
}: {
  title: string
  close: () => void
  children: ReactNode
  busy?: boolean
}) {
  const active = document.activeElement as HTMLElement | null
  const triggerId = active?.closest('[role="menu"]')?.getAttribute('aria-labelledby')
  const opener = useRef(triggerId ? document.getElementById(triggerId) : active)
  const popup = useRef<HTMLDivElement>(null)
  return (
    <DialogPrimitive.Root
      open
      onOpenChange={(open) => {
        if (!open && !busy) close()
      }}
    >
      <DialogPrimitive.Portal>
        <DialogPrimitive.Backdrop className="dialog-backdrop" />
        <DialogPrimitive.Popup
          className="dialog"
          data-slot="dialog-content"
          ref={popup}
          finalFocus={() =>
            opener.current?.isConnected
              ? opener.current
              : document.querySelector<HTMLElement>('[data-create-project]')
          }
          initialFocus={(source) =>
            source === 'touch'
              ? popup.current
              : popup.current?.querySelector<HTMLElement>('[data-initial-focus]') || true
          }
        >
          <div className="dialog-head">
            <DialogPrimitive.Title>{title}</DialogPrimitive.Title>
            <DialogPrimitive.Close className="icon-btn" disabled={busy} aria-label="Close dialog">
              <X />
            </DialogPrimitive.Close>
          </div>
          {children}
        </DialogPrimitive.Popup>
      </DialogPrimitive.Portal>
    </DialogPrimitive.Root>
  )
}

export const dateFormat = new Intl.DateTimeFormat(undefined, {
  year: 'numeric',
  month: 'short',
  day: 'numeric',
})
export const formatDate = (value: string) => dateFormat.format(new Date(value))
