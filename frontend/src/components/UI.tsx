import { useId, useRef, type ReactNode } from 'react'
import { Link } from 'react-router-dom'
import { Dialog as DialogPrimitive } from '@base-ui/react/dialog'
import { Moon, Sun, X } from 'lucide-react'
import { setTheme, useActiveTheme } from '../lib/theme'

export function Brand({ workspace = false }: { workspace?: boolean }) {
  return (
    <Link
      to={workspace ? '/dashboard' : '/'}
      className="brand"
      aria-label={workspace ? 'ResearchOS dashboard' : 'ResearchOS home'}
    >
      <img width="33" height="33" src="/mark.svg" alt="" />
      <span>
        Research<span className="brand-os">OS</span>
      </span>
    </Link>
  )
}

export function ThemeToggle() {
  const theme = useActiveTheme()
  const next = theme === 'dark' ? 'light' : 'dark'
  return (
    <button
      type="button"
      className="icon-btn"
      aria-label={'Switch to ' + next + ' theme'}
      onClick={() => setTheme(next)}
    >
      {theme === 'dark' ? <Sun /> : <Moon />}
    </button>
  )
}

export function Field({
  label,
  error,
  help,
  children,
}: {
  label: string
  error?: string
  help?: string
  children: (id: string, hint?: string) => ReactNode
}) {
  const id = useId()
  const description = [error && id + '-error', help && id + '-help'].filter(Boolean).join(' ')
  return (
    <div className="field">
      <label htmlFor={id}>{label}</label>
      {children(id, description || undefined)}
      {error && (
        <span className="field-error" id={id + '-error'}>
          {error}
        </span>
      )}
      {help && (
        <span className="field-help" id={id + '-help'}>
          {help}
        </span>
      )}
    </div>
  )
}

export function Dialog({
  title,
  description,
  close,
  children,
  busy = false,
  drawer = false,
  returnFocus,
}: {
  title: string
  description?: string
  close: () => void
  children: ReactNode
  busy?: boolean
  drawer?: boolean
  returnFocus?: HTMLElement | null
}) {
  const active = document.activeElement as HTMLElement | null
  const triggerId = active?.closest('[role="menu"]')?.getAttribute('aria-labelledby')
  const opener = useRef(returnFocus ?? (triggerId ? document.getElementById(triggerId) : active))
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
          className={drawer ? 'dialog workspace-drawer' : 'dialog'}
          data-slot="dialog-content"
          ref={popup}
          finalFocus={() =>
            opener.current?.isConnected
              ? opener.current
              : document.querySelector<HTMLElement>('[data-create-project]')
          }
          initialFocus={(source) =>
            source === 'touch' &&
            !drawer &&
            !popup.current?.querySelector('[data-initial-focus="true"][type="button"]')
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
          {description && (
            <DialogPrimitive.Description className="dialog-description">
              {description}
            </DialogPrimitive.Description>
          )}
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
