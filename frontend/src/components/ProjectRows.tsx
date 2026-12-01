import { useRef, type RefObject } from 'react'
import { Link } from 'react-router-dom'
import { Ellipsis, Folder, Pencil, Trash2 } from 'lucide-react'
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from './ui/dropdown-menu'
import { formatDate } from './UI'
import type { Project } from '../lib/api'
import type { LibraryView } from '../lib/libraryView'
import type { ProjectAction } from './ProjectDialog'
type OpenProjectAction = (
  action: ProjectAction,
  opener?: RefObject<HTMLButtonElement | null>,
) => void

export function ProjectMenu({
  project,
  open,
  deleteOnly = false,
}: {
  project: Project
  open: OpenProjectAction
  deleteOnly?: boolean
}) {
  const trigger = useRef<HTMLButtonElement>(null)
  return (
    <DropdownMenu>
      <DropdownMenuTrigger
        ref={trigger}
        className="icon-btn"
        aria-label={'Actions for ' + project.name}
      >
        <Ellipsis size={20} />
      </DropdownMenuTrigger>
      <DropdownMenuContent>
        {!deleteOnly && (
          <DropdownMenuItem onClick={() => open({ kind: 'edit', project }, trigger)}>
            <Pencil size={16} aria-hidden="true" /> Edit project
          </DropdownMenuItem>
        )}
        <DropdownMenuItem
          className="delete-item"
          onClick={() => open({ kind: 'delete', project }, trigger)}
        >
          <Trash2 size={16} aria-hidden="true" /> Delete project
        </DropdownMenuItem>
      </DropdownMenuContent>
    </DropdownMenu>
  )
}

export function ProjectRows({
  projects,
  label,
  open,
  libraryView,
}: {
  projects: readonly Project[]
  label: string
  open: OpenProjectAction
  libraryView: LibraryView
}) {
  return (
    <ul className="project-rows" aria-label={label}>
      {projects.map((project) => (
        <li key={project.id} className="workspace-project-row">
          <div className="workspace-project-content">
            <span className="project-symbol">
              <Folder size={18} aria-hidden="true" />
            </span>
            <div className="workspace-project-info">
              <Link
                to={'/projects/' + project.id}
                state={{ libraryView }}
                className="workspace-project-link"
              >
                {project.name}
              </Link>
              {project.description && <p>{project.description}</p>}
              <time className="project-date-inline" dateTime={project.updated_at}>
                Updated {formatDate(project.updated_at)}
              </time>
            </div>
            <time className="project-date-wide" dateTime={project.updated_at}>
              <span className="sr-only">Updated </span>
              {formatDate(project.updated_at)}
            </time>
          </div>
          <ProjectMenu project={project} open={open} />
        </li>
      ))}
    </ul>
  )
}
