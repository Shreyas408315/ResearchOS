import type { Project } from '../lib/api'

export default function ProjectChart({ projects }: { projects: Project[] }) {
  const today = new Date()
  const counts = new Map<string, number>()
  for (const project of projects) {
    const day = new Date(project.created_at).toDateString()
    counts.set(day, (counts.get(day) ?? 0) + 1)
  }
  const days = Array.from({ length: 7 }, (_, i) => {
    const day = new Date(today)
    day.setDate(today.getDate() - 6 + i)
    return { day, count: counts.get(day.toDateString()) || 0 }
  })
  const total = days.reduce((sum, item) => sum + item.count, 0)
  const max = Math.max(1, ...days.map((item) => item.count))
  return (
    <figure className="creation-chart">
      <figcaption>
        <strong>Projects created</strong>
        <span>Last 7 days</span>
      </figcaption>
      <div
        className="plot"
        role="img"
        aria-label={days
          .map((d) => d.day.toLocaleDateString() + ', ' + d.count + ' projects')
          .join('. ')}
      >
        {days.map(({ day, count }) => (
          <div className="plot-col" key={day.toDateString()}>
            <div className="plot-value">{count || ' '}</div>
            <div
              className="plot-track"
              title={day.toLocaleDateString() + ' · ' + count + ' projects'}
            >
              <span style={{ height: (count / max) * 100 + '%' }} />
            </div>
            <span>{day.toLocaleDateString(undefined, { weekday: 'short' })}</span>
          </div>
        ))}
      </div>
      <p>
        {total} {total === 1 ? 'project' : 'projects'} created in the last 7 days
      </p>
    </figure>
  )
}
