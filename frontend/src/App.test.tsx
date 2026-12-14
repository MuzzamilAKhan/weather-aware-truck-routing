import '@testing-library/jest-dom/vitest'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import App from './App'
import { planTrip } from './api/routes'
import type { TripResult } from './types/trip'

vi.mock('./components/RouteMap', () => ({ default: ({ hour }: { hour: number }) => <div data-testid="map-frame">{hour}</div> }))
vi.mock('./api/routes', async importOriginal => ({ ...await importOriginal<typeof import('./api/routes')>(), planTrip: vi.fn() }))

function fixture(): TripResult {
  const timestamps = Array.from({ length: 49 }, (_, index) => new Date(Date.UTC(2026, 11, 13, index)).toISOString())
  return {
    routes: [{ id: 'route-1', distance_miles: 100, duration_seconds: 7200, departure_time: timestamps[0], arrival_time: timestamps[2], geometry: [[40, -90], [41, -91]], checkpoints: [], checkpoint_count: 0, rank: 1, is_recommended: true, weather_summary: { coverage_percent: 100, complete: true }, risk_summary: { miles_by_risk: { low: 100, moderate: 0, high: 0, severe: 0, no_travel: 0, unknown: 0 }, average_risk: 1, max_risk: 'low', eligible_for_recommendation: true, exclusion_reason: null } }],
    route_count: 1, total_checkpoints: 0, sampling_interval_miles: 25, load_weight_lbs: 35000, weather_included: true, risk_included: true, warnings: [],
    weather_metadata: { available_checkpoints: 0, unknown_checkpoints: 0, provider_requests: 1, cache_hits: 0, unique_locations: 1, generated_at: timestamps[0] },
    weather_timeline: { timestamps, frame_count: 49, point_count: 1, points: [{ id: 'p1', latitude: 40, longitude: -90, route_ids: ['route-1'], risk_levels: Array(49).fill('low'), wind_speed_mph: Array(49).fill(10), rain_in_per_hour: Array(49).fill(0), snow_in_per_hour: Array(49).fill(0) }] },
    recommendation: { status: 'recommended', recommended_route_id: 'route-1', ranked_route_ids: ['route-1'], excluded_routes: [], reason: 'Lowest weather risk.', deciding_criterion: null },
  }
}
function showApp() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } })
  return render(<QueryClientProvider client={client}><App /></QueryClientProvider>)
}
beforeEach(() => vi.resetAllMocks())
afterEach(cleanup)

describe('trip planning dashboard', () => {
  it('renders the trip inputs and default sampling', () => {
    showApp()
    expect(screen.getByRole('heading', { name: 'WeatherRoute AI' })).toBeInTheDocument()
    expect(screen.getByLabelText('Origin')).toHaveValue('Chicago, Illinois, USA')
    expect(screen.getByRole('button', { name: '25 mi' })).toHaveAttribute('aria-pressed', 'true')
    expect(screen.getByLabelText('Forecast hour')).toBeDisabled()
  })
  it('rejects identical locations without a network request', () => {
    showApp()
    fireEvent.change(screen.getByLabelText('Destination'), { target: { value: 'Chicago, Illinois, USA' } })
    fireEvent.click(screen.getByRole('button', { name: 'Analyze routes' }))
    expect(screen.getByRole('alert')).toHaveTextContent('two different locations')
    expect(planTrip).not.toHaveBeenCalled()
  })
  it('submits load and interval, displays recommendation, and changes frames locally', async () => {
    vi.mocked(planTrip).mockResolvedValue(fixture())
    showApp()
    fireEvent.click(screen.getByRole('button', { name: '10 mi' }))
    fireEvent.click(screen.getByRole('button', { name: 'Analyze routes' }))
    expect(await screen.findByRole('heading', { name: 'Route 1 is recommended' })).toBeInTheDocument()
    expect(vi.mocked(planTrip).mock.calls[0][0]).toEqual(expect.objectContaining({ sampling_interval_miles: 10, load_weight_lbs: 35000, include_weather: true, departure_time: expect.stringMatching(/Z$/) }))
    fireEvent.change(screen.getByLabelText('Forecast hour'), { target: { value: '48' } })
    expect(screen.getByTestId('map-frame')).toHaveTextContent('48')
    expect(planTrip).toHaveBeenCalledTimes(1)
  })
  it('displays provider failures and permits a retry', async () => {
    vi.mocked(planTrip).mockRejectedValue(new Error('Weather provider unavailable.'))
    showApp()
    fireEvent.click(screen.getByRole('button', { name: 'Analyze routes' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('Weather provider unavailable.')
    await waitFor(() => expect(screen.getByRole('button', { name: 'Analyze routes' })).toBeEnabled())
  })
  it('does not recommend a route when all alternatives are excluded', async () => {
    const result = fixture()
    result.routes[0].rank = null
    result.routes[0].is_recommended = false
    result.routes[0].risk_summary.eligible_for_recommendation = false
    result.routes[0].risk_summary.exclusion_reason = 'incomplete_weather'
    result.recommendation = { status: 'no_eligible_route', recommended_route_id: null, ranked_route_ids: [], excluded_routes: [{ route_id: 'route-1', reason: 'incomplete_weather' }], reason: 'No route qualifies.', deciding_criterion: null }
    vi.mocked(planTrip).mockResolvedValue(result)
    showApp()
    fireEvent.click(screen.getByRole('button', { name: 'Analyze routes' }))
    expect(await screen.findByRole('heading', { name: 'No eligible route' })).toBeInTheDocument()
    expect(screen.getByText('Excluded', { exact: true })).toBeInTheDocument()
  })
})
