import { createRoot } from 'react-dom/client'
import {
  BrowserRouter,
  Link,
  Route,
  Routes,
  useLocation,
  useNavigationType,
} from 'react-router-dom'
import { QueryClientProvider } from '@tanstack/react-query'
import { lazy, Suspense, useEffect, useRef } from 'react'
import '@fontsource-variable/geist'
import { Toaster } from 'sonner'
import './tokens.css'
import './style.css'
import './workspace.css'
const Landing = lazy(() => import('./pages/Landing'))
const Auth = lazy(() => import('./pages/Auth'))
const Projects = lazy(() => import('./pages/Projects'))
const Dashboard = lazy(() => import('./pages/Dashboard'))
const NewProject = lazy(() => import('./pages/NewProject'))
const ProjectDetail = lazy(() => import('./pages/ProjectDetail'))
const Profile = lazy(() => import('./pages/Profile'))
const Shell = lazy(() => import('./components/Shell'))
import { queryClient, restore } from './lib/session'

function App() {
  const { pathname } = useLocation()
  const navigation = useNavigationType()
  const previousPath = useRef('')
  useEffect(() => {
    if (previousPath.current === pathname) return
    previousPath.current = pathname
    const title =
      pathname === '/'
        ? 'Research workspace'
        : pathname === '/projects/new'
          ? 'New investigation'
          : pathname.startsWith('/projects/')
            ? 'Project workspace'
            : pathname === '/profile'
              ? 'Account settings'
              : pathname.slice(1).replace(/^./, (s) => s.toUpperCase())
    document.title = title + ' · ResearchOS'
    if (pathname !== '/' || !window.location.hash) window.scrollTo(0, 0)
    if (navigation !== 'POP') {
      const frame = requestAnimationFrame(() =>
        document.getElementById('main')?.focus({ preventScroll: true }),
      )
      return () => cancelAnimationFrame(frame)
    }
  }, [pathname, navigation])
  return (
    <>
      <a className="skip" href="#main">
        Skip to content
      </a>
      <Suspense
        fallback={
          <main className="center-state" id="main">
            <output>Opening page…</output>
          </main>
        }
      >
        <Routes>
          <Route path="/" element={<Landing />} />
          <Route path="/login" element={<Auth key="login" />} />
          <Route path="/register" element={<Auth key="register" registerMode />} />
          <Route element={<Shell />}>
            <Route path="/dashboard" element={<Dashboard />} />
            <Route path="/projects" element={<Projects />} />
            <Route path="/projects/new" element={<NewProject />} />
            <Route path="/projects/:projectId" element={<ProjectDetail />} />
            <Route path="/profile" element={<Profile />} />
          </Route>
          <Route
            path="*"
            element={
              <main className="center-state" id="main">
                <h1>Page not found</h1>
                <Link to="/" className="btn secondary">
                  Return home
                </Link>
              </main>
            }
          />
        </Routes>
      </Suspense>
      <Toaster
        expand
        visibleToasts={1}
        position="bottom-right"
        closeButton
        toastOptions={{ className: 'research-toast' }}
      />
    </>
  )
}

void restore().catch(() => {})
createRoot(document.getElementById('root')!).render(
  <QueryClientProvider client={queryClient}>
    <BrowserRouter>
      <App />
    </BrowserRouter>
  </QueryClientProvider>,
)
