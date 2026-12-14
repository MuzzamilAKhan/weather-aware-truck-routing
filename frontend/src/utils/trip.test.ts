import { describe, expect, it } from 'vitest'
import { duration, localDateInput, metricRisk, routeSegments } from './trip'
import type { Checkpoint, Route, TimelinePoint } from '../types/trip'

const point: TimelinePoint = { id: 'p', latitude: 0, longitude: 0, route_ids: [], risk_levels: ['no_travel', 'unknown'], wind_speed_mph: [45, null], rain_in_per_hour: [.25, null], snow_in_per_hour: [3, null] }
describe('trip presentation helpers', () => {
  it('keeps backend combined risk and uses base thresholds for individual layers', () => {
    expect(metricRisk(point, 0, 'risk')).toBe('no_travel')
    expect(metricRisk(point, 0, 'wind')).toBe('severe')
    expect(metricRisk(point, 0, 'rain')).toBe('high')
    expect(metricRisk(point, 0, 'snow')).toBe('severe')
  })
  it('does not display missing weather as low risk', () => {
    expect(metricRisk(point, 1, 'wind')).toBe('unknown')
    expect(metricRisk(point, 1, 'rain')).toBe('unknown')
    expect(metricRisk(point, 1, 'snow')).toBe('unknown')
  })
  it('keeps local date input in browser local time', () => {
    expect(localDateInput(new Date(2026, 11, 13, 8, 5))).toBe('2026-12-13T08:05')
    expect(duration(3600 + 90)).toBe('1h 2m')
  })
  it('preserves geometry and merges adjacent equal-risk segments', () => {
    const checkpoints = [
      { latitude: 0, longitude: 0, geometry_index: 0, segment_risk: null },
      { latitude: 0, longitude: 1.5, geometry_index: 1, segment_risk: { level: 'low' } },
      { latitude: 0, longitude: 2.5, geometry_index: 2, segment_risk: { level: 'low' } },
      { latitude: 0, longitude: 3, geometry_index: 2, segment_risk: { level: 'severe' } },
    ] as Checkpoint[]
    const route = { geometry: [[0, 0], [0, 1], [0, 2], [0, 3]], checkpoints } as Route
    expect(routeSegments(route)).toEqual([
      { level: 'low', positions: [[0, 0], [0, 1], [0, 1.5], [0, 2], [0, 2.5]] },
      { level: 'severe', positions: [[0, 2.5], [0, 3]] },
    ])
  })
})
