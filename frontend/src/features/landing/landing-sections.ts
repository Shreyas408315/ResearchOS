export const publicSections = [
  { id: 'instrument', text: 'Constellation', description: 'From question to saved project' },
  { id: 'features', text: 'Research map', description: 'See what stays with an investigation' },
  { id: 'examples', text: 'Featured projects', description: 'Explore three sample investigations' },
  { id: 'product', text: 'Product overview', description: 'Try the library and dashboard' },
] as const

export const landingSections = ['top', ...publicSections.map(({ id }) => id), 'start'] as const
export type LandingSection = (typeof landingSections)[number]
