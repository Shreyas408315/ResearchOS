import { useEffect, useState } from 'react'
import { NavLink, Navigate, Outlet, useLocation, useNavigate } from 'react-router-dom'
import { ChevronDown, Folders, LayoutDashboard, LogOut, Menu, UserRound } from 'lucide-react'
import { Brand, ThemeToggle, Dialog } from './UI'
import { restore, signOut, useSession } from '../lib/session'

import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from './ui/dropdown-menu'
import { Skeleton } from './ui/skeleton'

const links = [
  { path: '/dashboard', label: 'Dashboard', Icon: LayoutDashboard },
  { path: '/projects', label: 'Projects', Icon: Folders },
  { path: '/profile', label: 'Profile', Icon: UserRound },
]
export default function Shell() {
  const { user, status } = useSession()
  const { pathname } = useLocation()
  const [mobile, setMobile] = useState(false)
  const [error, setError] = useState('')
  const navigate = useNavigate()
  const navigation = (
    <nav aria-label="Workspace navigation">
      {links.map(({ path, label, Icon }) => (
        <NavLink to={path} key={path} onClick={() => setMobile(false)}>
          <Icon size={18} />
          {label}
        </NavLink>
      ))}
    </nav>
  )
  useEffect(() => {
    setMobile(false)
  }, [pathname])
  if (status === 'loading')
    return (
      <main id="main" className="center-state" role="status">
        <Skeleton className="skeleton-heading" />
        Opening your workspace…
      </main>
    )
  if (status === 'error')
    return (
      <main id="main" className="center-state">
        <h1>Connection unavailable</h1>
        <button
          className="btn secondary"
          onClick={() => {
            void restore().catch(() => {})
          }}
        >
          Try again
        </button>
      </main>
    )
  if (!user) return <Navigate to="/login" state={{ from: pathname }} replace />
  const initials = user.full_name
    .trim()
    .split(/\s+/)
    .slice(0, 2)
    .map((s) => s[0])
    .join('')
    .toUpperCase()
  return (
    <div className="shell">
      <aside className="sidebar">
        <Brand />
        <p className="kicker">Workspace</p>
        {navigation}
        <div className="sidebar-foot">
          <span className="avatar">{initials}</span>
          <div>
            <strong>{user.full_name}</strong>
            <small>Personal workspace</small>
          </div>
        </div>
      </aside>
      {mobile && (
        <Dialog title="Workspace" close={() => setMobile(false)}>
          <div className="mobile-links">{navigation}</div>
        </Dialog>
      )}
      <div className="work-area">
        <header className="work-nav">
          <button
            className="icon-btn mobile-toggle"
            aria-label="Toggle workspace navigation"
            aria-expanded={mobile}
            onClick={() => setMobile(!mobile)}
          >
            <Menu />
          </button>
          <span className="breadcrumb">
            Workspace <span>/</span> <b>{links.find((x) => x.path === pathname)?.label}</b>
          </span>
          <div className="nav-tools">
            <ThemeToggle />
            <DropdownMenu>
              <DropdownMenuTrigger
                className="account-trigger"
                aria-label={initials + ' · Account menu'}
              >
                <span className="avatar">{initials}</span>
                <ChevronDown size={15} />
              </DropdownMenuTrigger>
              <DropdownMenuContent>
                <div className="menu-identity">
                  <strong>{user.full_name}</strong>
                  <small>{user.email}</small>
                </div>
                <DropdownMenuItem onClick={() => navigate('/profile')}>
                  <UserRound size={16} />
                  Profile
                </DropdownMenuItem>
                <DropdownMenuItem onClick={() => signOut().catch((e) => setError(e.message))}>
                  <LogOut size={16} />
                  Log out
                </DropdownMenuItem>
              </DropdownMenuContent>
            </DropdownMenu>
          </div>
        </header>
        <main id="main" className="workspace-main">
          {error && (
            <p role="alert" className="error">
              {error}
            </p>
          )}
          <Outlet />
        </main>
      </div>
    </div>
  )
}
