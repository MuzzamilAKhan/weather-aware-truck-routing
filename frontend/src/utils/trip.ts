import type { Coordinate, RiskLevel, Route, TimelinePoint } from '../types/trip'

export const RISK_LEVELS: RiskLevel[] = ['low', 'moderate', 'high', 'severe', 'no_travel', 'unknown']
export const RISK_COLORS: Record<RiskLevel, string> = { low: '#16a34a', moderate: '#dca500', high: '#f97316', severe: '#dc2626', no_travel: '#7c3aed', unknown: '#64748b' }
export const RISK_LABELS: Record<RiskLevel, string> = { low: 'Low', moderate: 'Moderate', high: 'High', severe: 'Severe', no_travel: 'No Travel', unknown: 'Unknown' }
export const ROUTE_COLORS = ['#2563eb', '#0f766e', '#9333ea']
export type HeatMetric = 'risk' | 'wind' | 'rain' | 'snow'
export const METRIC_LABELS: Record<HeatMetric, string> = { risk: 'Combined risk', wind: 'Wind speed', rain: 'Rainfall', snow: 'Snowfall' }
export function metricRisk(point: TimelinePoint, hour: number, metric: HeatMetric): RiskLevel {
  if (metric === 'risk') return point.risk_levels[hour] ?? 'unknown'
  const value = (metric === 'wind' ? point.wind_speed_mph : metric === 'rain' ? point.rain_in_per_hour : point.snow_in_per_hour)[hour]
  if (value == null || !Number.isFinite(value) || value < 0) return 'unknown'
  if (metric === 'wind') return value >= 55 ? 'no_travel' : value >= 45 ? 'severe' : value >= 35 ? 'high' : value >= 25 ? 'moderate' : 'low'
  if (metric === 'rain') return value > 1 ? 'no_travel' : value >= .5 ? 'severe' : value >= .25 ? 'high' : value >= .1 ? 'moderate' : 'low'
  return value > 3 ? 'no_travel' : value >= 2 ? 'severe' : value >= 1 ? 'high' : value >= .5 ? 'moderate' : 'low'
}
export function duration(seconds: number): string {
  const minutes = Math.round(seconds / 60)
  return `${Math.floor(minutes / 60)}h ${minutes % 60}m`
}
export function number(value: number | null | undefined, digits = 1): string {
  return value == null ? 'Unavailable' : value.toLocaleString('en-US', { maximumFractionDigits: digits })
}
export function localDateInput(date: Date): string {
  const pad = (value: number) => String(value).padStart(2, '0')
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}T${pad(date.getHours())}:${pad(date.getMinutes())}`
}
export function utcDate(value: string): string {
  return new Date(value).toISOString().replace('T', ' ').slice(0, 16) + ' UTC'
}
export function routeLabel(id: string): string { return id.replace(/^route-/, 'Route ') }

// Preserve the exact provider geometry between successive checkpoint positions.
// Merge adjacent equal-risk segments to reduce the number of Leaflet layers.
export function routeSegments(route: Route): { level: RiskLevel; positions: Coordinate[] }[] {
  const segments: { level: RiskLevel; positions: Coordinate[] }[] = []
  for (let index = 1; index < route.checkpoints.length; index++) {
    const a = route.checkpoints[index - 1], b = route.checkpoints[index]
    const level = b.segment_risk?.level ?? 'unknown'
    const positions: Coordinate[] = [[a.latitude, a.longitude], ...route.geometry.slice(a.geometry_index + 1, b.geometry_index + 1), [b.latitude, b.longitude]]
    const previous = segments[segments.length - 1]
    if (previous?.level === level) previous.positions.push(...positions.slice(1))
    else segments.push({ level, positions })
  }
  return segments
}
