import type { ReactNode } from 'react'
import { Button } from './ui/button'
import { Skeleton } from './ui/skeleton'

export function PageTitle({
  title,
  description,
  actions,
}: {
  title: string
  description?: string
  actions?: ReactNode
}) {
  return (
    <div className="page-title">
      <div>
        <h1>{title}</h1>
        {description && <p>{description}</p>}
      </div>
      {actions && <div className="actions">{actions}</div>}
    </div>
  )
}

export function WorkspaceState({
  title,
  message,
  icon,
  action,
  error,
}: {
  title: string
  message: string
  icon?: ReactNode
  action?: ReactNode
  error?: boolean
}) {
  return (
    <div className="workspace-state">
      {icon && (
        <span className="feature-icon" aria-hidden="true">
          {icon}
        </span>
      )}
      <div role={error ? 'alert' : undefined}>
        <h2>{title}</h2>
        <p>{message}</p>
      </div>
      {action}
    </div>
  )
}

export function RetryButton({ retry }: { retry: () => void }) {
  return (
    <Button variant="outline" onClick={retry}>
      Try again
    </Button>
  )
}

export function WorkspaceSkeleton({ label, layout }: { label: string; layout: 'dashboard' | 'library' | 'project' }) {
  return (
    <div className="work-skeleton" data-layout={layout}>
      <output className="sr-only">{label}</output>
      <div className="skeleton-layout" aria-hidden="true">
        {layout === 'library' ? (
          <>
            <Skeleton className="skeleton-toolbar" />
            <div className="skeleton-list">{[0, 1, 2].map((i) => <Skeleton key={i} />)}</div>
          </>
        ) : (
          <>
            <div className="skeleton-brief"><Skeleton /><Skeleton /><Skeleton /></div>
            <div className="skeleton-meta"><Skeleton /><Skeleton /></div>
            {layout === 'dashboard' && <div className="skeleton-list"><Skeleton /><Skeleton /></div>}
          </>
        )}
      </div>
    </div>
  )
}
