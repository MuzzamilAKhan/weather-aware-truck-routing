import axios from 'axios'
import type { TripRequest, TripResult } from '../types/trip'

export async function planTrip(payload: TripRequest): Promise<TripResult> {
  const { data } = await axios.post<TripResult>('/api/v1/routes/', payload, { timeout: 120_000 })
  if (!data.risk_included || !data.weather_included || !Array.isArray(data.routes) || !data.weather_timeline || !data.recommendation) {
    throw new Error('The server did not return a complete trip analysis.')
  }
  return data
}

export function tripError(error: unknown): string {
  if (axios.isAxiosError(error)) {
    const body = error.response?.data
    if (typeof body?.error?.message === 'string') return body.error.message
    if (error.response?.status === 429) return 'Too many requests. Try again in a minute.'
    if (body && typeof body === 'object') {
      const details = Object.entries(body).filter(([, value]) => Array.isArray(value)).map(([key, value]) => `${key.replaceAll('_', ' ')}: ${(value as unknown[]).join(', ')}`)
      if (details.length) return details.join('; ')
      if (typeof body.detail === 'string') return body.detail
    }
    if (error.code === 'ECONNABORTED') return 'The analysis timed out. Please try again.'
    return 'Could not reach the trip planning service. Check your connection and retry.'
  }
  return error instanceof Error ? error.message : 'Trip analysis failed.'
}
