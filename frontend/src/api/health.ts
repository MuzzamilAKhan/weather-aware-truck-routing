import { apiClient } from './client'
import type { HealthResponse } from '../types/api'

export async function getHealth(
  signal?: AbortSignal,
): Promise<HealthResponse> {
  const response = await apiClient.get<HealthResponse>(
    'health/',
    {
      signal,
      timeout: 5000,
    },
  )

  return response.data
}