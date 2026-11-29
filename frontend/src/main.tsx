import { createRoot } from 'react-dom/client'
import { BrowserRouter, Link, Route, Routes, useLocation } from 'react-router-dom'
import { QueryClientProvider } from '@tanstack/react-query'
import { lazy, Suspense, useEffect } from 'react'
import '@fontsource-variable/geist'
import { Toaster } from 'sonner'
import './tokens.css'
import './style.css'
import Landing from './pages/Landing'
const Auth = lazy(() => import('./pages/Auth'))
const Projects = lazy(() => import('./pages/Projects'))
const Profile = lazy(() => import('./pages/Profile'))
const Shell = lazy(() => import('./components/Shell'))
import { queryClient, restore } from './lib/session'

function App() {
  const { pathname } = useLocation()
  useEffect(() => {
    const title =
      pathname === '/'
        ? 'Research workspace'
        : pathname.slice(1).replace(/^./, (s) => s.toUpperCase())
    document.title = title + ' · ResearchOS'
    const section = pathname === '/' && document.getElementById(window.location.hash.slice(1))
    if (section) section.scrollIntoView()
    else window.scrollTo(0, 0)
  }, [pathname])
  return (
    <>
      <a className="skip" href="#main">
        Skip to content
      </a>
      <Suspense
        fallback={
          <main className="center-state" id="main" role="status">
            Opening page…
          </main>
        }
      >
        <Routes>
          <Route path="/" element={<Landing />} />
          <Route path="/login" element={<Auth key="login" />} />
          <Route path="/register" element={<Auth key="register" registerMode />} />
          <Route element={<Shell />}>
            <Route path="/dashboard" element={<Projects key="dashboard" dashboard />} />
            <Route path="/projects" element={<Projects key="projects" />} />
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
