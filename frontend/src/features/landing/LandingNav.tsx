import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { Menu } from 'lucide-react'
import { Brand, Dialog, ThemeToggle } from '../../components/UI'

export const repository = 'https://github.com/Shreyas408315/ResearchOS'
const links = [
  { id: 'instrument', text: 'Constellation' },
  { id: 'features', text: 'Research map' },
  { id: 'product', text: 'Product overview' },
]

export function LandingNav({ signedIn }: { signedIn: boolean }) {
  const [open, setOpen] = useState(false)
  const [active, setActive] = useState(location.hash.slice(1))
  const setLocation = (id: string) => {
    setActive(id)
    setOpen(false)
  }
  useEffect(() => {
    const change = () => setActive(location.hash.slice(1))
    const desktop = matchMedia('(min-width: 961px)')
    const closeDesktop = () => {
      if (desktop.matches) setOpen(false)
    }
    window.addEventListener('hashchange', change)
    desktop.addEventListener('change', closeDesktop)
    return () => {
      window.removeEventListener('hashchange', change)
      desktop.removeEventListener('change', closeDesktop)
    }
  }, [])

  const anchors = links.map(({ id, text }) => (
    <a
      key={id}
      href={'#' + id}
      onClick={() => setLocation(id)}
      aria-current={active === id ? 'location' : undefined}
    >
      {text}
    </a>
  ))
  const primary = (
    <Link className="btn primary compact" to={signedIn ? '/dashboard' : '/register'}>
      {signedIn ? 'Open workspace' : 'Create workspace'}
    </Link>
  )

  return (
    <header className="research-nav field-theme">
      <div className="research-bound nav-inner">
        <Brand />
        <nav aria-label="Main navigation">{anchors}</nav>
        <div className="research-nav-actions">
          <ThemeToggle />
          {!signedIn && (
            <Link to="/login" className="nav-login">
              Log in
            </Link>
          )}
          <div className="nav-primary">{primary}</div>
          <button
            type="button"
            className="icon-btn research-menu"
            aria-label="Open site navigation"
            aria-expanded={open}
            onClick={() => setOpen(true)}
          >
            <Menu aria-hidden="true" />
          </button>
        </div>
      </div>
      {open && (
        <Dialog title="Explore ResearchOS" close={() => setOpen(false)}>
          <nav className="research-drawer" aria-label="Mobile site navigation">
            {anchors}
            {!signedIn && <Link to="/login">Log in</Link>}
            {primary}
          </nav>
        </Dialog>
      )}
    </header>
  )
}
