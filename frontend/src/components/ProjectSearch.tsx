import { Search } from 'lucide-react'

export function ProjectSearch({
  value,
  onChange,
}: {
  value: string
  onChange: (value: string) => void
}) {
  return (
    <label className="search">
      <Search size={17} aria-hidden="true" />
      <input
        type="search"
        aria-label="Search projects"
        placeholder="Search projects"
        value={value}
        onChange={(event) => onChange(event.target.value)}
      />
    </label>
  )
}
