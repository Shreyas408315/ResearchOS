import { Link } from 'react-router-dom'
import { LibraryBig, ScanSearch, ShieldCheck, Layers3, PanelTop } from 'lucide-react'
import OrbitalPlate from '../components/OrbitalPlate'
import { Brand, ThemeToggle } from '../components/UI'
import { useSession } from '../lib/session'

const features = [
  {
    Icon: LibraryBig,
    name: 'Project library',
    text: 'Give every investigation a home. Keep project names, descriptions, and updates together.',
  },
  {
    Icon: ScanSearch,
    name: 'Workspace overview',
    text: 'Pick up where you left off with recent projects and a searchable view of your library.',
  },
  {
    Icon: ShieldCheck,
    name: 'Private by design',
    text: 'Your projects belong to your account. Sign in securely to access and manage your research.',
  },
]

export default function Landing() {
  const { user } = useSession()
  return (
    <div className="landing">
      <header className="public-nav wrap">
        <Brand />
        <nav aria-label="Main navigation">
          <a className="feature-link" href="#features">
            Features
          </a>
          <ThemeToggle />
          {user ? (
            <Link className="btn primary compact" to="/dashboard">
              Open workspace
            </Link>
          ) : (
            <>
              <Link className="nav-login" to="/login">
                Log in
              </Link>
              <Link className="btn primary compact" to="/register">
                Get started
              </Link>
            </>
          )}
        </nav>
      </header>
      <main id="main">
        <section className="hero wrap">
          <div className="hero-copy">
            <p className="kicker">
              <span className="kicker-rule" /> Research workspace
            </p>
            <h1>
              A home for
              <br />
              your <em>research.</em>
            </h1>
            <p className="lede">
              Organize your investigations, keep track of projects, and return to your work in one
              private workspace.
            </p>
            <div className="actions">
              <Link to={user ? '/dashboard' : '/register'} className="btn primary">
                <Layers3 size={18} />
                {user ? 'Open workspace' : 'Create workspace'}
              </Link>
              <a className="btn secondary" href="#features">
                Explore features
              </a>
            </div>
          </div>
          <OrbitalPlate />
        </section>
        <section id="features" className="features">
          <div className="wrap">
            <p className="kicker">
              <PanelTop size={16} /> Workspace features
            </p>
            <h2>Inside your workspace</h2>
            <div className="feature-grid">
              {features.map(({ Icon, name, text }) => (
                <article key={name}>
                  <span className="feature-icon">
                    <Icon size={23} />
                  </span>
                  <h3>{name}</h3>
                  <p>{text}</p>
                </article>
              ))}
            </div>
          </div>
        </section>
      </main>
      <footer className="wrap">
        <Brand />
        <span>Research project workspace</span>
      </footer>
    </div>
  )
}
