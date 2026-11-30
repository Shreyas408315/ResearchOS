import { Search } from 'lucide-react'

export function ProjectSearch({
  value,
  onChange,
  initialFocus = false,
}: {
  value: string
  onChange: (value: string) => void
  initialFocus?: boolean
}) {
  return (
    <label className="search">
      <Search size={17} aria-hidden="true" />
      <input
        data-initial-focus={initialFocus || undefined}
        type="search"
        aria-label="Search projects"
        placeholder="Search projects"
        value={value}
        onChange={(event) => onChange(event.target.value)}
      />
    </label>
  )
}
