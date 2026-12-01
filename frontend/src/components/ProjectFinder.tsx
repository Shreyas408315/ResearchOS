import { useEffect, useRef, useState, type KeyboardEvent as ReactKeyboardEvent } from 'react'
import { ArrowRight, Folder, Search } from 'lucide-react'
import { Link, useLocation } from 'react-router-dom'
import { useProjects } from '../lib/projects'
import { Dialog, formatDate } from './UI'
import { ProjectSearch } from './ProjectSearch'
import { RetryButton } from './WorkspaceUI'

function FinderDialog({ close, opener }: { close: () => void; opener: HTMLButtonElement | null }) {
  const [search, setSearch] = useState('')
  const controls = useRef<HTMLDivElement>(null)
  const list = useRef<HTMLUListElement>(null)
  const query = useProjects()
  const term = search.trim().toLocaleLowerCase()
  const rank = (name: string) => {
    const normalized = name.toLocaleLowerCase()
    if (normalized === term) return 3
    if (normalized.startsWith(term)) return 2
    return normalized.includes(term) ? 1 : 0
  }
  const results = [...(query.data ?? [])]
    .filter(({ name, description }) => (name + ' ' + description).toLocaleLowerCase().includes(term))
    .sort((a, b) => rank(b.name) - rank(a.name) || Date.parse(b.updated_at) - Date.parse(a.updated_at))
  const view = { libraryView: { search, days: 0, order: 'updated' } }
  const visible = results.slice(0, 6)

  function moveResult(event: ReactKeyboardEvent<HTMLUListElement>) {
    const links = Array.from(list.current?.querySelectorAll('a') ?? [])
    const current = links.findIndex((link) => link === event.target)
    if (current < 0 || !['ArrowUp', 'ArrowDown', 'Home', 'End'].includes(event.key)) return
    event.preventDefault()
    if (event.key === 'ArrowUp' && current === 0) {
      controls.current?.querySelector('input')?.focus()
      return
    }
    const next = event.key === 'Home' ? 0 : event.key === 'End' ? links.length - 1
      : current + (event.key === 'ArrowDown' ? 1 : -1)
    links[next]?.focus()
  }

  return (
    <Dialog title="Find a project" close={close} returnFocus={opener}>
      <div className="project-finder" ref={controls}>
        <ProjectSearch value={search} onChange={setSearch} initialFocus onKeyDown={(event) => {
          if (!['ArrowDown', 'ArrowUp'].includes(event.key) || event.nativeEvent.isComposing) return
          const first = list.current?.querySelector('a')
          if (!first) return
          event.preventDefault()
          if (event.key === 'ArrowUp') list.current?.querySelector<HTMLAnchorElement>('li:last-child a')?.focus()
          else first.focus()
        }} />
        {query.isPending ? (
          <output>Loading projects…</output>
        ) : query.isError ? (
          <div className="finder-state">
            <p role="alert">Project search is unavailable.</p>
            <RetryButton retry={() => void query.refetch()} />
          </div>
        ) : (
          <>
            <output className="finder-caption">
              {term ? `${results.length} ${results.length === 1 ? 'match' : 'matches'}` : 'Recently saved'}
              {results.length > visible.length && ` · Showing ${visible.length}`}
            </output>
            {results.length ? (
              <ul ref={list} className="finder-results" aria-label="Matching projects" onKeyDown={moveResult}>
                {visible.map((project) => (
                  <li key={project.id}>
                    <Link to={'/projects/' + project.id} state={view} onClick={close}>
                      <Folder size={17} aria-hidden="true" />
                      <span className="finder-result-copy">
                        <strong>{project.name}</strong>
                        {project.description && <small>{project.description}</small>}
                      </span>
                      <time dateTime={project.updated_at}>{formatDate(project.updated_at)}</time>
                    </Link>
                  </li>
                ))}
              </ul>
            ) : <p className="finder-empty">{term ? 'No matching projects. Try a word from the name or description.' : 'Your saved projects will appear here.'}</p>}
          </>
        )}
        <Link className="arrow-link" to="/projects" state={view} onClick={close}>
          Open project library <ArrowRight size={16} aria-hidden="true" />
        </Link>
      </div>
    </Dialog>
  )
}

export function ProjectFinder() {
  const { key } = useLocation()
  const [openedAt, setOpenedAt] = useState<string>()
  const opener = useRef<HTMLButtonElement>(null)
  const open = openedAt === key
  useEffect(() => {
    function handleKey(event: KeyboardEvent) {
      if (event.defaultPrevented || event.repeat || event.altKey || event.shiftKey ||
        !(event.ctrlKey || event.metaKey) || event.key.toLowerCase() !== 'k' ||
        document.querySelector('[role="dialog"], [role="menu"]')) return
      event.preventDefault()
      setOpenedAt(key)
    }
    window.addEventListener('keydown', handleKey)
    return () => window.removeEventListener('keydown', handleKey)
  }, [key])

  return (
    <>
      <div className="finder-tools">
        <button ref={opener} type="button" className="btn secondary finder-trigger"
          aria-label="Find a project" aria-haspopup="dialog" aria-expanded={open}
          aria-keyshortcuts="Control+K Meta+K" onClick={() => setOpenedAt(key)}>
          <Search size={17} aria-hidden="true" /> <span>Find a project</span>
        </button>
        <kbd aria-hidden="true">{/Mac/i.test(navigator.platform) ? '⌘ K' : 'Ctrl K'}</kbd>
      </div>
      {open && <FinderDialog opener={opener.current} close={() => setOpenedAt(undefined)} />}
    </>
  )
}
