import type { ProjectDay } from '../lib/projectOverview'

export default function ProjectChart({ days }: { days: ProjectDay[] }) {
  const total = days.reduce((sum, item) => sum + item.count, 0)
  const max = Math.max(1, ...days.map((item) => item.count))
  return (
    <figure className="creation-chart">
      <figcaption>
        <strong>Projects created</strong>
        <span>Last 7 days</span>
      </figcaption>
      {total > 0 ? <div
        className="plot"
        role="img"
        aria-label={days
          .map((d) => d.day.toLocaleDateString() + ', ' + d.count + ' projects')
          .join('. ')}
      >
        {days.map(({ day, count }, index) => (
          <div className="plot-col" key={day.toDateString()} data-today={index === days.length - 1 || undefined}>
            <div
              className="plot-track"
              title={day.toLocaleDateString() + ' · ' + count + ' projects'}
            >
              <div className="plot-bar" style={{ height: (count / max) * 100 + '%' }}>
                {count > 0 && <span className="plot-value">{count}</span>}
              </div>
            </div>
            <span>{day.toLocaleDateString(undefined, { weekday: 'short' })}</span>
          </div>
        ))}
      </div> : null}
      <p className={total === 0 ? 'chart-quiet' : undefined}>
        {total === 0 ? 'No projects were created in the last 7 days.'
          : `${total} ${total === 1 ? 'project' : 'projects'} created in the last 7 days`}
      </p>
    </figure>
  )
}
