export type ProjectDate = { created_at: string; updated_at: string }
export type ProjectDay = { day: Date; count: number }

export function projectOverview<T extends ProjectDate>(projects: readonly T[], now = new Date()) {
  const days: ProjectDay[] = Array.from({ length: 7 }, (_, i) => ({
    day: new Date(now.getFullYear(), now.getMonth(), now.getDate() - 6 + i, 12),
    count: 0,
  }))
  const buckets = new Map(days.map((bucket) => [bucket.day.toDateString(), bucket]))
  for (const project of projects) {
    const bucket = buckets.get(new Date(project.created_at).toDateString())
    if (bucket) bucket.count += 1
  }
  const recent = [...projects]
    .sort((a, b) => Date.parse(b.updated_at) - Date.parse(a.updated_at))
    .slice(0, 5)
  return { total: projects.length, days, recent }
}
