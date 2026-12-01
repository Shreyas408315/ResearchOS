export const featuredSamples = [
  {
    id: 'coasts',
    name: 'Coastal sediment atlas',
    category: 'Coastal geomorphology',
    created: 5,
    updated: 0,
    question: 'How does grain size vary along a coastline after seasonal storms?',
    description:
      'Catalog sediment samples from three transects. Compare grain size and deposition patterns against local tide records.',
  },
  {
    id: 'canopy',
    name: 'Canopy temperature study',
    category: 'Field ecology',
    created: 3,
    updated: 1,
    question: 'How much cooler are shaded plots in the late afternoon?',
    description:
      'Compare readings across shaded and exposed plots. Record sensor placement and revisit the results after peak afternoon heating.',
  },
  {
    id: 'citations',
    name: 'Citation networks',
    category: 'Literature review',
    created: 1,
    updated: 1,
    question: 'Which papers connect reading lists across disciplines?',
    description:
      'Review the references in a reading list. Record the papers that appear across disciplines and identify connections to follow up.',
  },
] as const

export type FeaturedSampleId = (typeof featuredSamples)[number]['id']

export const sampleInvestigation = featuredSamples[0]

export const sampleContent = [
  ...featuredSamples,
  {
    id: 'imaging',
    name: 'Microscopy methods',
    created: 14,
    updated: 12,
    description:
      'Summarize the sample preparation and settings used in published fluorescence imaging workflows.',
  },
] as const
