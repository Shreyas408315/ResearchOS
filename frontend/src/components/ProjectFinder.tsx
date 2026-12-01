import { useEffect, useRef, useState } from 'react'
import { ArrowRight, Folder, Search } from 'lucide-react'
import { Link, useLocation } from 'react-router-dom'
import { useProjects } from '../lib/projects'
import { Dialog, formatDate } from './UI'
import { ProjectSearch } from './ProjectSearch'
import { RetryButton } from './WorkspaceUI'

function FinderDialog({ close, opener }: { close: () => void; opener: HTMLButtonElement | null }) {
  const [search, setSearch] = useState('')
  const list = useRef<HTMLUListElement>(null)
  const query = useProjects()
  const term = search.trim().toLocaleLowerCase()
  const results = [...(query.data ?? [])]
    .filter(({ name, description }) => (name + ' ' + description).toLocaleLowerCase().includes(term))
    .sort((a, b) => Date.parse(b.updated_at) - Date.parse(a.updated_at))
  const view = { libraryView: { search, days: 0, order: 'updated' } }

  return (
    <Dialog title="Find a project" close={close} returnFocus={opener}>
      <div className="project-finder">
        <ProjectSearch value={search} onChange={setSearch} initialFocus onKeyDown={(event) => {
          if (event.key !== 'ArrowDown' || event.nativeEvent.isComposing) return
          const first = list.current?.querySelector('a')
          if (!first) return
          event.preventDefault()
          first.focus()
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
            </output>
            {results.length ? (
              <ul ref={list} className="finder-results" aria-label="Matching projects">
                {results.slice(0, 6).map((project) => (
                  <li key={project.id}>
                    <Link to={'/projects/' + project.id} state={view} onClick={close}>
                      <Folder size={17} aria-hidden="true" />
                      <span>{project.name}</span>
                      <time dateTime={project.updated_at}>{formatDate(project.updated_at)}</time>
                    </Link>
                  </li>
                ))}
              </ul>
            ) : <p>{term ? 'Try a different project name or description.' : 'Your saved projects will appear here.'}</p>}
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
