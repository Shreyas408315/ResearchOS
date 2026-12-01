export type OnboardingStep = 'welcome' | 'concept' | 'project' | 'complete'

const key = (owner: string) => 'researchos.onboarding.v1.' + owner

export function readOnboarding(owner: string): OnboardingStep {
  try {
    const value = localStorage.getItem(key(owner))
    if (value === 'concept' || value === 'project' || value === 'complete') return value
  } catch {
    // The current visit can continue without storage.
  }
  return 'welcome'
}

export function saveOnboarding(owner: string, step: OnboardingStep) {
  try {
    localStorage.setItem(key(owner), step)
  } catch {
    // The current visit can continue without storage.
  }
}
