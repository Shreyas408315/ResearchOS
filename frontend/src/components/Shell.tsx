import { useEffect, useRef, useState } from 'react'
import { Link, NavLink, Navigate, Outlet, useLocation, useMatch, useNavigate } from 'react-router-dom'
import {
  ChevronDown,
  ChevronRight,
  Folders,
  LayoutDashboard,
  LogOut,
  Menu,
  Settings,
} from 'lucide-react'
import { Brand, ThemeToggle, Dialog } from './UI'
import { restore, useSession } from '../lib/session'
import { useLogout } from '../lib/useLogout'
import { isProjectId, useProject } from '../lib/projects'
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from './ui/dropdown-menu'
import { Skeleton } from './ui/skeleton'
import { ProjectFinder } from './ProjectFinder'

const links = [
  { path: '/dashboard', label: 'Dashboard', Icon: LayoutDashboard },
  { path: '/projects', label: 'Project library', Icon: Folders },
]

function WorkspaceShell({ fullName, email }: { fullName: string; email: string }) {
  const { pathname, state, key } = useLocation()
  const [drawerPath, setDrawerPath] = useState<string>()
  const trigger = useRef<HTMLButtonElement>(null)
  const mobile = drawerPath === key
  const close = () => setDrawerPath(undefined)
  const navigate = useNavigate()
  const { logout, busy } = useLogout()
  const projectRoute = useMatch('/projects/:projectId')
  const projectId = projectRoute?.params.projectId ?? ''
  const project = useProject(projectId, isProjectId(projectId))
  useEffect(() => {
    const narrow = matchMedia('(max-width: 720px)')
    const closeWide = () => { if (!narrow.matches) setDrawerPath(undefined) }
    narrow.addEventListener('change', closeWide)
    return () => narrow.removeEventListener('change', closeWide)
  }, [])
  const initials = fullName
    .trim()
    .split(/\s+/)
    .slice(0, 2)
    .map((part) => Array.from(part)[0])
    .join('')
    .toUpperCase()
  const projectName = project.isSuccess ? project.data?.name : undefined
  const current =
    pathname === '/profile'
      ? 'Account settings'
      : links.find((item) => item.path === pathname)?.label
  const navigation = (
    <nav aria-label="Workspace navigation">
      {links.map(({ path, label, Icon }) => (
        <NavLink to={path} key={path} onClick={close}>
          <Icon size={18} aria-hidden="true" /> {label}
        </NavLink>
      ))}
      <NavLink to="/profile" onClick={close}>
        <Settings size={18} aria-hidden="true" /> Account settings
      </NavLink>
    </nav>
  )
  return (
    <div className="shell">
      <aside className="sidebar">
        <Brand workspace />
        <p className="sidebar-caption">Workspace</p>
        {navigation}
        <div className="sidebar-foot">
          <span className="avatar" aria-hidden="true">{initials}</span>
          <div>
            <strong>{fullName}</strong>
            <small>Personal workspace</small>
          </div>
        </div>
      </aside>
      {mobile && (
        <Dialog
          drawer
          title="Workspace"
          description="Navigate your ResearchOS workspace."
          close={close}
          returnFocus={trigger.current}
        >
          <div className="mobile-links">{navigation}</div>
        </Dialog>
      )}
      <div className="work-area">
        <header className="work-nav">
          <button
            type="button"
            ref={trigger}
            className="icon-btn mobile-toggle"
            aria-label="Toggle workspace navigation"
            aria-expanded={mobile}
            aria-haspopup="dialog"
            onClick={() => setDrawerPath(key)}
          >
            <Menu aria-hidden="true" />
          </button>
          <nav className="workspace-breadcrumb" aria-label="Breadcrumb">
            {projectRoute ? (
              <>
                <Link to="/projects" state={state}>
                  Project library
                </Link>
                <ChevronRight size={15} aria-hidden="true" />
                <span aria-current="page" title={projectName}>{projectName ?? 'Project workspace'}</span>
              </>
            ) : (
              <span aria-current="page">{current}</span>
            )}
          </nav>
          <div className="nav-tools">
            <ProjectFinder />
            <ThemeToggle />
            <DropdownMenu>
              <DropdownMenuTrigger
                className="account-trigger"
                aria-label={initials + ' · Account menu'}
              >
                <span className="avatar" aria-hidden="true">
                  {initials}
                </span>
                <ChevronDown size={15} aria-hidden="true" />
              </DropdownMenuTrigger>
              <DropdownMenuContent>
                <div className="menu-identity">
                  <strong>{fullName}</strong>
                  <small>{email}</small>
                </div>
                <DropdownMenuItem onClick={() => navigate('/profile')}>
                  <Settings size={16} aria-hidden="true" /> Account settings
                </DropdownMenuItem>
                <DropdownMenuItem disabled={busy} onClick={() => void logout()}>
                  <LogOut size={16} aria-hidden="true" /> {busy ? 'Logging out…' : 'Log out'}
                </DropdownMenuItem>
              </DropdownMenuContent>
            </DropdownMenu>
          </div>
        </header>
        <main id="main" className="workspace-main" tabIndex={-1}>
          <Outlet />
        </main>
      </div>
    </div>
  )
}

export default function Shell() {
  const { user, status } = useSession()
  const { pathname } = useLocation()
  if (status === 'loading')
    return (
      <main id="main" className="center-state" tabIndex={-1} data-route-loading>
        <Skeleton className="skeleton-heading" /> <output>Opening your workspace…</output>
      </main>
    )
  if (status === 'error')
    return (
      <main id="main" className="center-state" tabIndex={-1}>
        <h1>Connection unavailable</h1>
        <p>Check your connection and try opening the workspace again.</p>
        <button
          type="button"
          className="btn secondary"
          onClick={() => void restore().catch(() => {})}
        >
          Try again
        </button>
      </main>
    )
  if (!user) return <Navigate to="/login" state={{ from: pathname }} replace />
  return <WorkspaceShell key={user.id} fullName={user.full_name} email={user.email} />
}
