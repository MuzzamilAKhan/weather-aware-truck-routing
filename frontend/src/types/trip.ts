export type RiskLevel = 'low' | 'moderate' | 'high' | 'severe' | 'no_travel' | 'unknown'
export type Coordinate = [number, number]
export type Interval = 10 | 25 | 50
export interface TripRequest {
  origin: string
  destination: string
  departure_time: string
  load_weight_lbs: number
  sampling_interval_miles: Interval
  include_weather: true
}
export interface Weather {
  status: 'available' | 'unknown'
  eta: string
  forecast_hour: string
  wind_speed_mph: number | null
  wind_gust_mph: number | null
  rain_in_per_hour: number | null
  snow_in_per_hour: number | null
  temperature_f: number | null
  missing_fields: string[]
}
export interface Risk {
  level: RiskLevel
  score: number | null
  component_risks: Record<string, RiskLevel>
  dominant_factors: string[]
  load_override: string | null
  missing_fields: string[]
  complete: boolean
}
export interface Checkpoint {
  id: string
  latitude: number
  longitude: number
  distance_miles: number
  geometry_index: number
  geometry_fraction: number
  eta: string
  is_origin: boolean
  is_destination: boolean
  weather: Weather
  risk: Risk
  segment_risk: { level: RiskLevel; distance_miles: number } | null
}
export interface Route {
  id: string
  distance_miles: number
  duration_seconds: number
  departure_time: string
  arrival_time: string
  geometry: Coordinate[]
  checkpoints: Checkpoint[]
  checkpoint_count: number
  rank: number | null
  is_recommended: boolean
  weather_summary: { coverage_percent: number; complete: boolean }
  risk_summary: {
    miles_by_risk: Record<RiskLevel, number>
    average_risk: number | null
    max_risk: RiskLevel
    eligible_for_recommendation: boolean
    exclusion_reason: string | null
  }
}
export interface TimelinePoint {
  id: string
  latitude: number
  longitude: number
  route_ids: string[]
  risk_levels: RiskLevel[]
  wind_speed_mph: (number | null)[]
  rain_in_per_hour: (number | null)[]
  snow_in_per_hour: (number | null)[]
}
export interface WeatherTimeline {
  timestamps: string[]
  frame_count: number
  point_count: number
  points: TimelinePoint[]
}
export interface TripResult {
  routes: Route[]
  route_count: number
  total_checkpoints: number
  sampling_interval_miles: Interval
  load_weight_lbs: number
  weather_included: boolean
  risk_included: boolean
  warnings: string[]
  weather_metadata: { available_checkpoints: number; unknown_checkpoints: number; provider_requests: number; cache_hits: number; unique_locations: number; generated_at: string }
  weather_timeline: WeatherTimeline
  recommendation: {
    status: 'recommended' | 'no_eligible_route'
    recommended_route_id: string | null
    ranked_route_ids: string[]
    excluded_routes: { route_id: string; reason: string }[]
    reason: string
    deciding_criterion: string | null
  }
}
