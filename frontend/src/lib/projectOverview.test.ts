import { describe, expect, it } from 'vitest'
import { projectOverview } from './projectOverview'

describe('project overview', () => {
  it('uses seven local calendar dates across month boundaries', () => {
    const today = new Date(2026, 10, 2, 8)
    const project = (name: string, day: Date, updated: Date) => ({
      name,
      created_at: day.toISOString(),
      updated_at: updated.toISOString(),
    })
    const input = [
      project('Previous month', new Date(2026, 9, 31, 23, 59), new Date(2026, 10, 2, 7)),
      project('Today', new Date(2026, 10, 2, 0, 1), new Date(2026, 10, 2, 6)),
      project('Old', new Date(2026, 9, 26, 23), new Date(2026, 9, 26, 23)),
    ]
    const summary = projectOverview(input, today)
    expect(summary.total).toBe(3)
    expect(summary.days.map(({ count }) => count)).toEqual([0, 0, 0, 0, 1, 0, 1])
    expect(summary.days[0].day.getDate()).toBe(27)
    expect(summary.recent.map(({ name }) => name)).toEqual(['Previous month', 'Today', 'Old'])
  })

  it('limits recent work to five and retains zero-filled buckets for an empty workspace', () => {
    expect(projectOverview([]).days.map((day) => day.count)).toEqual([0, 0, 0, 0, 0, 0, 0])
    const time = new Date().toISOString()
    expect(
      projectOverview(Array.from({ length: 8 }, () => ({ created_at: time, updated_at: time })))
        .recent,
    ).toHaveLength(5)
  })
})
