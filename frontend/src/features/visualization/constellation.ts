import { sampleInvestigation, type FeaturedSampleId } from '../workspace-preview/samples'

export const stages = [
  {
    name: 'Question',
    title: 'A question takes shape.',
    description: sampleInvestigation.question,
    evidence: 'Sample research question',
  },
  {
    name: 'Project',
    title: 'Give the investigation a name.',
    description: 'A project makes the question easy to find again. This one is the Coastal sediment atlas.',
    evidence: 'Project name',
  },
  {
    name: 'Context',
    title: 'Keep the purpose with the project.',
    description: 'The name identifies the investigation. The description holds the question, what you know, and what you want to do next.',
    evidence: 'Name and description',
  },
  {
    name: 'Library',
    title: 'Find the right work among your projects.',
    description: 'The library puts the coastal atlas alongside other investigations. Search by what you remember or narrow by when it was updated.',
    evidence: 'Project library',
  },
  {
    name: 'Return',
    title: 'Pick up where you left off.',
    description: 'The dashboard gives you a way back to the last project you opened, with its name and description ready to read.',
  },
] as const

export const lastStage = stages.length - 1

export type ScenePose = 'opening' | 'story' | 'map' | 'menu' | FeaturedSampleId

export type SceneColors = {
  plate: string
  surface: string
  trace: string
  light: string
  guide: string
}
