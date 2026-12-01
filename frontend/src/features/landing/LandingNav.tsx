import { useRef } from 'react'
import { Link } from 'react-router-dom'
import { Dialog } from '@base-ui/react/dialog'
import { ArrowRight, ArrowUpRight, Menu, X } from 'lucide-react'
import { Brand, ThemeToggle } from '../../components/UI'
import { ConstellationProjection } from '../visualization/ConstellationProjection'
import { publicSections, type LandingSection } from './landing-sections'

export const repository = 'https://github.com/Shreyas408315/ResearchOS'

export function LandingNav({
  signedIn, section, open, setOpen,
}: {
  signedIn: boolean
  section: LandingSection
  open: boolean
  setOpen: (open: boolean) => void
}) {
  const trigger = useRef<HTMLButtonElement>(null)
  const close = useRef<HTMLButtonElement>(null)
  const destination = useRef<string | undefined>(undefined)
  const workspace = signedIn ? '/dashboard' : '/register'
  const workspaceLabel = signedIn ? 'Open workspace' : 'Create workspace'
  const primary = (
    <Link className="btn primary compact" to={workspace}>
      {workspaceLabel}
    </Link>
  )

  return (
    <header className="research-nav field-theme">
      <div className="research-bound nav-inner">
        <Brand />
        <nav aria-label="Main navigation">
          {publicSections.filter(({ id }) => id !== 'examples').map(({ id, text }) => (
            <a key={id} href={'#' + id} aria-current={section === id ? 'location' : undefined}>{text}</a>
          ))}
        </nav>
        <div className="research-nav-actions">
          <ThemeToggle />
          {!signedIn && <Link to="/login" className="nav-login">Log in</Link>}
          <div className="nav-primary">{primary}</div>
          <Dialog.Root open={open} onOpenChange={setOpen}>
            <Dialog.Trigger ref={trigger} className="icon-btn research-menu" aria-label="Open site navigation"
              onClick={() => { destination.current = undefined }}>
              <Menu aria-hidden="true" />
            </Dialog.Trigger>
            <Dialog.Portal>
              <Dialog.Backdrop className="landing-menu-backdrop" />
              <Dialog.Popup className="landing-menu field-theme" initialFocus={close}
                finalFocus={() => {
                  if (!destination.current) return trigger.current
                  return document.getElementById(destination.current) ?? trigger.current
                }}>
                <div className="landing-menu-header">
                  <Brand />
                  <Dialog.Close ref={close} className="icon-btn" aria-label="Close site navigation">
                    <X aria-hidden="true" />
                  </Dialog.Close>
                </div>
                <Dialog.Title>Explore ResearchOS</Dialog.Title>
                <div className="landing-menu-poster specimen-field" aria-hidden="true">
                  <ConstellationProjection stage={3} overview />
                </div>
                <nav className="research-drawer" aria-label="Site destinations">
                  {publicSections.map(({ id, text, description }) => (
                    <a key={id} href={'#' + id}
                      aria-current={section === id ? 'location' : undefined}
                      onClick={() => {
                        destination.current = id
                        setOpen(false)
                      }}>
                      <span>
                        <strong>{text}</strong>
                        <small>{description}</small>
                      </span>
                      <ArrowRight size={18} aria-hidden="true" />
                    </a>
                  ))}
                </nav>
                <div className="landing-menu-actions">
                  <Link className="btn primary" to={workspace}>
                    {workspaceLabel} <ArrowUpRight size={16} aria-hidden="true" />
                  </Link>
                  {!signedIn && <Link className="btn secondary" to="/login">Log in</Link>}
                </div>
              </Dialog.Popup>
            </Dialog.Portal>
          </Dialog.Root>
        </div>
      </div>
    </header>
  )
}
