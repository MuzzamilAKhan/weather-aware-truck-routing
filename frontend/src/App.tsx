import { useEffect, useMemo, useState } from 'react'
import type { FormEvent } from 'react'
import { useMutation } from '@tanstack/react-query'
import LocalShippingOutlinedIcon from '@mui/icons-material/LocalShippingOutlined'
import RouteMap from './components/RouteMap'
import { planTrip, tripError } from './api/routes'
import type { Interval, Route, TripRequest, TripResult } from './types/trip'
import { duration, localDateInput, METRIC_LABELS, metricRisk, number, RISK_COLORS, RISK_LABELS, RISK_LEVELS, ROUTE_COLORS, routeLabel, utcDate } from './utils/trip'
import type { HeatMetric } from './utils/trip'

const INTERVALS: Interval[] = [10, 25, 50]
const DEFAULT_DEPARTURE = () => localDateInput(new Date(Date.now() + 3600_000))

function RouteCard({ route, selected, onSelect, color }: { route: Route; selected: boolean; onSelect: () => void; color: string }) {
  const risk = route.risk_summary
  return <button type="button" className={`route-card ${selected ? 'selected' : ''}`} onClick={onSelect} aria-pressed={selected}>
    <div className="route-card-title"><strong><i className="dot" style={{ background: color }} />{routeLabel(route.id)}</strong>{route.is_recommended ? <span className="tag recommended">Recommended</span> : route.rank ? <span className="tag">Rank #{route.rank}</span> : <span className="tag blocked">Excluded</span>}</div>
    <div className="route-metrics"><div><small>Distance</small><b>{number(route.distance_miles)} mi</b></div><div><small>Travel time</small><b>{duration(route.duration_seconds)}</b></div><div><small>Avg. risk</small><b>{risk.average_risk == null ? '—' : `${number(risk.average_risk, 2)}/5`}</b></div></div>
    <div className="risk-bar" role="img" aria-label={RISK_LEVELS.map(level => `${RISK_LABELS[level]} ${number(risk.miles_by_risk[level], 2)} miles`).join(', ')}>{RISK_LEVELS.map(level => <span key={level} style={{ width: `${route.distance_miles > 0 ? risk.miles_by_risk[level] / route.distance_miles * 100 : 0}%`, background: RISK_COLORS[level] }} />)}</div>
    <div className="risk-caption"><span>Max: <b style={{ color: RISK_COLORS[risk.max_risk] }}>{RISK_LABELS[risk.max_risk]}</b></span><span>{route.checkpoint_count} checkpoints</span></div>
    <div className="risk-caption"><span>Severe: {number(risk.miles_by_risk.severe)} mi</span><span>High: {number(risk.miles_by_risk.high)} mi</span></div>
    <div className="risk-caption"><span>Arrival</span><b>{utcDate(route.arrival_time)}</b></div>
    <div className="risk-caption"><span>Weather coverage</span><b>{number(route.weather_summary.coverage_percent, 2)}%</b></div>
    {risk.exclusion_reason && <small className="error-text">{risk.exclusion_reason.replaceAll('_', ' ')}</small>}
  </button>
}

function Recommendation({ result }: { result: TripResult }) {
  const rec = result.recommendation
  return <section className={`panel recommendation ${rec.status === 'recommended' ? '' : 'no-route'}`} aria-live="polite">
    <div className="eyebrow">WEATHER-BASED RECOMMENDATION</div>
    <h2>{rec.recommended_route_id ? `${routeLabel(rec.recommended_route_id)} is recommended` : 'No eligible route'}</h2>
    <p>{rec.reason}</p>
    <small>Ranking priority: Severe miles → High miles → Average risk → Travel time.</small>
    {rec.excluded_routes.length > 0 && <p className="error-text">Excluded: {rec.excluded_routes.map(r => `${routeLabel(r.route_id)} (${r.reason.replaceAll('_', ' ')})`).join(', ')}</p>}
  </section>
}

function CheckpointTable({ route }: { route: Route }) {
  return <details className="panel checkpoint-details"><summary>{routeLabel(route.id)} checkpoint details · {route.checkpoint_count} points</summary><div className="table-scroll"><table><thead><tr><th>Distance</th><th>ETA (UTC)</th><th>Wind / gust mph</th><th>Rain in/hr</th><th>Snow in/hr</th><th>Risk</th></tr></thead><tbody>{route.checkpoints.map(cp => <tr key={cp.id}><td>{number(cp.distance_miles)} mi</td><td>{utcDate(cp.eta)}</td><td>{number(cp.weather.wind_speed_mph)} / {number(cp.weather.wind_gust_mph)}</td><td>{number(cp.weather.rain_in_per_hour, 3)}</td><td>{number(cp.weather.snow_in_per_hour, 3)}</td><td><i className="dot" style={{ background: RISK_COLORS[cp.risk.level] }} />{RISK_LABELS[cp.risk.level]}</td></tr>)}</tbody></table></div></details>
}

export default function App() {
  const [origin, setOrigin] = useState('Chicago, Illinois, USA')
  const [destination, setDestination] = useState('Denver, Colorado, USA')
  const [departure, setDeparture] = useState(DEFAULT_DEPARTURE)
  const [load, setLoad] = useState('35000')
  const [interval, setInterval] = useState<Interval>(25)
  const [validation, setValidation] = useState('')
  const [selected, setSelected] = useState<string | null>(null)
  const [submitted, setSubmitted] = useState<TripRequest | null>(null)
  const [hour, setHour] = useState(0)
  const [playing, setPlaying] = useState(false)
  const [heatVisible, setHeatVisible] = useState(true)
  const [metric, setMetric] = useState<HeatMetric>('risk')
  const mutation = useMutation({ mutationFn: planTrip, retry: false, onSuccess: result => {
    setSelected(result.recommendation.recommended_route_id ?? result.routes[0]?.id ?? null)
    setHour(0)
  } })
  const result = mutation.data ?? null
  const timeline = result?.weather_timeline
  const lastHour = Math.max(0, (timeline?.frame_count ?? 1) - 1)
  const selectedRoute = result?.routes.find(route => route.id === selected)
  const ordered = useMemo(() => result ? [...result.routes].sort((a, b) => (a.rank ?? Infinity) - (b.rank ?? Infinity)) : [], [result])
  const frameCounts = useMemo(() => {
    const counts = Object.fromEntries(RISK_LEVELS.map(level => [level, 0])) as Record<(typeof RISK_LEVELS)[number], number>
    timeline?.points.forEach(point => { counts[metricRisk(point, hour, metric)]++ })
    return counts
  }, [timeline, hour, metric])

  useEffect(() => {
    if (!playing || !timeline) return
    const timer = window.setInterval(() => setHour(previous => previous >= lastHour ? 0 : previous + 1), 700)
    return () => window.clearInterval(timer)
  }, [playing, timeline, lastHour])

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (mutation.isPending) return
    const start = origin.trim(), end = destination.trim(), weight = Number(load), when = new Date(departure)
    if (start.length < 2 || end.length < 2 || start.toLowerCase() === end.toLowerCase()) return setValidation('Enter two different locations (at least two characters each).')
    if (!Number.isFinite(when.getTime()) || when.getTime() <= Date.now()) return setValidation('Choose a future departure date and time.')
    if (!load.trim() || !Number.isSafeInteger(weight) || weight < 0) return setValidation('Enter a non-negative whole-number load weight in pounds.')
    const request: TripRequest = { origin: start, destination: end, departure_time: when.toISOString(), load_weight_lbs: weight, sampling_interval_miles: interval, include_weather: true }
    setValidation(''); setPlaying(false); setHour(0); setSelected(null); setSubmitted(request)
    mutation.mutate(request)
  }

  return <div className="app-frame">
    <header className="topbar"><div className="brand"><div className="brand-icon"><LocalShippingOutlinedIcon /></div><div><h1>WeatherRoute AI</h1><span>Weather-aware truck routing</span></div></div><div className="header-meta"><span className="live-dot" /> Trip planning workspace <span className="version">v1.0</span></div></header>
    <main className="workspace">
      <div className="page-heading"><div><div className="eyebrow">TRIP INTELLIGENCE</div><h2>Plan a weather-aware journey</h2><p>Compare truck routes using forecast conditions, departure time and load weight.</p></div><div className="provider-label">TomTom routing · Open-Meteo weather</div></div>
      <div className="dashboard">
        <aside className="sidebar">
          <section className="panel trip-panel"><div className="section-heading"><h2>Trip planner</h2><span className="tag">US example</span></div><form onSubmit={submit} noValidate>
            <label htmlFor="origin">Origin</label><input id="origin" value={origin} onChange={e => setOrigin(e.target.value)} placeholder="City, state or address" maxLength={200} required />
            <label htmlFor="destination">Destination</label><input id="destination" value={destination} onChange={e => setDestination(e.target.value)} placeholder="City, state or address" maxLength={200} required />
            <label htmlFor="departure">Departure date &amp; time</label><input id="departure" type="datetime-local" value={departure} onChange={e => setDeparture(e.target.value)} required /><small className="hint">Browser time zone: {Intl.DateTimeFormat().resolvedOptions().timeZone}. Converted to UTC for the API.</small>
            <label htmlFor="load">Load weight (lbs)</label><input id="load" type="number" min="0" step="1" value={load} onChange={e => setLoad(e.target.value)} required />
            <fieldset><legend>Weather sampling interval</legend><div className="intervals">{INTERVALS.map(value => <button key={value} type="button" aria-pressed={interval === value} className={interval === value ? 'active' : ''} onClick={() => setInterval(value)}>{value} mi</button>)}</div></fieldset>
            {validation && <div role="alert" className="alert error">{validation}</div>}
            <button type="submit" className="primary" disabled={mutation.isPending}>{mutation.isPending ? 'Analyzing routes…' : 'Analyze routes'}{mutation.isPending && <span className="spinner" />}</button>
          </form></section>
          <section className="panel route-list"><div className="section-heading"><h2>Route comparison</h2>{result && <span className="tag">{result.route_count} routes</span>}</div>
            {!result && <p className="empty-copy">{mutation.isPending ? 'Retrieving truck routes and matching weather to checkpoint ETAs.' : 'Analyze a trip to compare routes by weather exposure and duration.'}</p>}
            {ordered.map(route => <RouteCard key={route.id} route={route} selected={selected === route.id} onSelect={() => setSelected(route.id)} color={ROUTE_COLORS[(result?.routes.indexOf(route) ?? 0) % ROUTE_COLORS.length]} />)}
          </section>
        </aside>
        <section className="main-column">
          {mutation.isError && <div className="alert error" role="alert"><strong>Trip analysis failed.</strong> {tripError(mutation.error)}</div>}
          {mutation.isPending && <div className="alert loading" role="status"><span className="spinner" /> Retrieving routes, checkpoint forecasts and risk analysis…</div>}
          {result?.warnings.map((warning, index) => <div className="alert warning" role="status" key={index}>{warning}</div>)}
          {result && submitted && <div className="trip-stats panel"><div><small>Analyzed trip</small><b>{submitted.origin} → {submitted.destination}</b><small>{utcDate(submitted.departure_time)}</small></div><div><small>Load</small><b>{number(result.load_weight_lbs, 0)} lbs</b></div><div><small>Checkpoints</small><b>{result.total_checkpoints}</b></div><div><small>Weather available</small><b>{result.weather_metadata.available_checkpoints}/{result.total_checkpoints}</b></div></div>}
          <section className="panel map-panel"><div className="map-heading"><div><h2>Route &amp; weather map</h2><p>Click a route or checkpoint for ETA-based details.</p></div>{selectedRoute && <span className="tag">Selected: {routeLabel(selectedRoute.id)}</span>}</div>
            <RouteMap result={result} selected={selected} onSelect={setSelected} hour={hour} visible={heatVisible} metric={metric} />
            <div className="map-note">Route outlines identify alternatives; inner colors show segment risk at trip ETA. Heat colors show the selected forecast hour, not trip ETA.</div>
          </section>
          <section className="panel timeline-panel"><div className="section-heading"><div><h2>48-hour corridor forecast</h2><p className="subtle">Explore hourly conditions without recalculating routes.</p></div><label className="switch-label"><input type="checkbox" checked={heatVisible} onChange={e => setHeatVisible(e.target.checked)} /> Heatmap</label></div>
            <div className="timeline-controls"><label htmlFor="metric">Weather layer</label><select id="metric" value={metric} onChange={e => setMetric(e.target.value as HeatMetric)}>{Object.entries(METRIC_LABELS).map(([value, label]) => <option key={value} value={value}>{label}</option>)}</select><span className="forecast-time">{timeline ? utcDate(timeline.timestamps[hour]) : 'Analyze a trip to load forecasts'}</span></div>
            <div className="play-row"><button type="button" className="secondary" disabled={!timeline} onClick={() => setPlaying(value => !value)}>{playing ? 'Pause' : 'Play'}</button><label htmlFor="forecast-hour" className="sr-only">Forecast hour</label><input id="forecast-hour" type="range" min="0" max="48" step="1" value={hour} disabled={!timeline} onChange={e => { setPlaying(false); setHour(Math.min(Number(e.target.value), lastHour)) }} /><strong>+{hour}h</strong></div>
            <div className="ticks"><span>0h</span><span>12h</span><span>24h</span><span>36h</span><span>48h</span></div>
            {timeline && <div className="frame-counts">{RISK_LEVELS.map(level => <span key={level}><i className="dot" style={{ background: RISK_COLORS[level] }} />{RISK_LABELS[level]} {frameCounts[level]}</span>)}</div>}
            <small className="hint">Sampled corridor heatmap, not a continuous weather radar. Combined risk includes load rules; individual weather layers show base thresholds. Unknown data is gray.</small>
          </section>
          {result && <Recommendation result={result} />}
          {selectedRoute && <CheckpointTable route={selectedRoute} />}
        </section>
      </div>
      <footer><span>Weather forecasts: <a href="https://open-meteo.com/" target="_blank" rel="noreferrer">Open-Meteo</a> · Routing: <a href="https://www.tomtom.com/" target="_blank" rel="noreferrer">TomTom</a></span><span>Planning prototype — not a driving safety guarantee. Check road closures, official advisories and mandatory rest stops.</span></footer>
    </main>
  </div>
}
