import { useRef } from 'react'
import { useMutation } from '@tanstack/react-query'
import { ApiError } from './api'
import { api } from './session'

export type AITask = 'general' | 'summarize' | 'analyze'
export type AIModelTier = 'fast' | 'reasoning'

export interface GenerateAIRequest {
  task: AITask
  input: string
  project_id?: string | null
  include_project_context?: boolean
}

export interface GenerateAIResponse {
  request_id: string
  output: string
  model: AIModelTier
  model_metadata: {
    provider: 'gemini'
    fallback_used: boolean
  }
  latency_ms: number
  usage: {
    input_tokens: number | null
    output_tokens: number | null
    total_tokens: number | null
    cached_input_tokens: number | null
    reasoning_tokens: number | null
  }
  estimated_cost: {
    amount: string | null
    currency: 'USD'
    pricing_revision: string | null
  }
}

export function generateAI(input: GenerateAIRequest): Promise<GenerateAIResponse> {
  return api('/ai/generate', 'POST', input)
}

export function useAIGeneration() {
  const busy = useRef(false)
  const { mutateAsync, isPending, error } = useMutation<GenerateAIResponse, ApiError, GenerateAIRequest>({
    mutationFn: generateAI,
    retry: false,
    gcTime: 0,
  })
  async function generate(input: GenerateAIRequest) {
    if (busy.current) throw new ApiError(0, 'A generation is already in progress.')
    busy.current = true
    try {
      return await mutateAsync(input)
    } finally {
      busy.current = false
    }
  }
  return { generate, isPending, error }
}
