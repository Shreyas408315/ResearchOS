export const questionLimit = 360

export function readQuestion(value: unknown): string {
  return typeof value === 'string' ? value.trim().slice(0, questionLimit) : ''
}
