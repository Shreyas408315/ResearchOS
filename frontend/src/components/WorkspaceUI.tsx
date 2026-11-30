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

export function WorkspaceSkeleton({ label }: { label: string }) {
  return (
    <div className="work-skeleton">
      <output className="sr-only">{label}</output>
      <Skeleton className="skeleton-heading" />
      <div className="panel skeleton-list" aria-hidden="true">
        {[0, 1, 2].map((i) => (
          <Skeleton key={i} />
        ))}
      </div>
    </div>
  )
}
