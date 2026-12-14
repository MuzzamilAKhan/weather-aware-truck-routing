# WeatherRoute AI

**Weather-aware truck route planning and risk visualization**

A full-stack route planning application built for the Spotter AI Full Stack Developer technical assessment. It compares real truck route alternatives using forecast weather, estimated arrival times, truck load weight, and travel duration.

[Live application](https://weather-aware-truck-routing-production-d1962fee.up.railway.app/) · [API health](https://weather-aware-truck-routing-production-d1962fee.up.railway.app/api/v1/health/) · [Source code](https://github.com/MuzzamilAKhan/weather-aware-truck-routing)

> Assessment prototype, not a navigation or driving safety guarantee. Always consult official weather advisories, road closures, vehicle restrictions and mandatory rest requirements.

## Features

- Truck-specific geocoding and up to three distinct route alternatives using TomTom.
- Distance-based checkpoints at 10, 25 or 50 miles, including the origin and destination.
- ETA interpolation using routing-provider distance and travel-time progression.
- Open-Meteo forecasts matched to each checkpoint's ETA.
- Load-aware wind, rain and snow risk classification, including No Travel and Unknown states.
- Distance-weighted risk summaries and deterministic route recommendations.
- Interactive Leaflet map with risk-colored route segments, checkpoint popups and ranked route cards.
- 49 hourly forecast frames (0–48 hours), with combined risk, wind, rainfall and snowfall layers and playback.
- Batched weather retrieval, coordinate deduplication and server-side caching.
- Same-origin HTTPS deployment on Railway, with API credentials kept server-side.

## Technology stack

| Layer | Technologies |
| --- | --- |
| Frontend | React, TypeScript, Vite, Material UI |
| Mapping | Leaflet, React Leaflet, OpenStreetMap, Canvas |
| Backend | Python 3.13, Django, Django REST Framework, HTTPX |
| Providers | TomTom Search and Routing, Open-Meteo Forecast |
| Cache / database | Django LocMemCache, SQLite |
| Testing | pytest, pytest-django, pytest-cov, Vitest, Testing Library, ESLint |
| Deployment | Docker, Gunicorn, WhiteNoise, Railway |

## Architecture

```mermaid
flowchart TD
    U[React trip planner] --> A[POST /api/v1/routes/]
    A --> T[TomTom geocoding and truck routing]
    T --> C[Checkpoint sampling and ETA interpolation]
    C --> W[Trip weather orchestration]
    W --> M[Open-Meteo adapter]
    M <--> K[Bounded process-local cache]
    M --> F[Open-Meteo Forecast API]
    W --> R[Load-aware risk classification]
    R --> Q[Lexicographic route ranking]
    Q --> J[Routes, weather, risks and hourly timeline]
    J --> U
    U --> L[Leaflet routes and Canvas heatmap]
```

The frontend calls a single same-origin trip endpoint. The backend requests genuine truck routes, computes checkpoint locations and ETAs, retrieves shared forecasts, classifies weather risk, and returns route summaries and a preloaded forecast timeline. The slider updates local visualization state without recalculating routes or requesting new weather forecasts.

## Risk model

The following continuous ranges implement the assessment rules. Overlapping precipitation boundaries are assigned to the higher risk category.

| Level | Sustained wind (mph) | Rain (in/hr) | Snow (in/hr) | Score |
| --- | --- | --- | --- | ---: |
| Low | <25 | <0.10 | <0.5 | 1 |
| Moderate | 25 to <35 | 0.10 to <0.25 | 0.5 to <1 | 2 |
| High | 35 to <45 | 0.25 to <0.50 | 1 to <2 | 3 |
| Severe | 45 to <55 | 0.50 to 1.00 | 2 to 3 | 4 |
| No Travel | ≥55 | >1.00 | >3 | 5 |
| Unknown | Missing required data | Missing required data | Missing required data | — |

Load overrides:

- Wind ≥55 mph: No Travel for any load.
- Wind 45 to <55 mph with load strictly above 30,000 lbs: No Travel.
- Wind 35 to <45 mph with load strictly above 40,000 lbs: Severe.

The checkpoint risk is the highest component risk after load overrides. Missing required weather produces Unknown unless an available component already establishes No Travel. Each segment uses the more conservative endpoint classification. Wind gusts are displayed separately; sustained wind drives the specified risk rules.

Average risk is distance-weighted:

`average_risk = sum(segment_distance * segment_risk_score) / total_distance`

Routes containing No Travel checkpoints or incomplete required weather are excluded from recommendation. Eligible routes are sorted lexicographically by:

1. Fewest Severe-risk miles.
2. Fewest High-risk miles.
3. Lowest distance-weighted average risk.
4. Shortest estimated travel duration.

An exact tie retains provider order. If no route is eligible, the API returns no recommendation rather than presenting an unsafe or unassessed route as safe.

## Local development

Prerequisites: Python 3.13, Node.js 24, npm, Git and a valid TomTom API key. No Docker installation is necessary for local development.

```cmd
git clone https://github.com/MuzzamilAKhan/weather-aware-truck-routing.git
cd weather-aware-truck-routing
python -m venv .venv
.venv\Scripts\activate.bat
cd backend
python -m pip install -r requirements.txt
copy .env.example .env
```

Edit `backend/.env`, generate a Django secret with `python -c "import secrets; print(secrets.token_urlsafe(64))"`, and configure your TomTom key. Do not commit the actual `.env` file.

Example local configuration (replace placeholders):

```dotenv
DJANGO_SECRET_KEY=REPLACE_WITH_GENERATED_SECRET
DJANGO_DEBUG=True
DJANGO_ALLOWED_HOSTS=localhost,127.0.0.1
CORS_ALLOWED_ORIGINS=http://localhost:5173,http://127.0.0.1:5173
CSRF_TRUSTED_ORIGINS=http://localhost:5173,http://127.0.0.1:5173
DJANGO_TRUST_PROXY=False
TOMTOM_API_KEY=REPLACE_WITH_TOMTOM_KEY
TOMTOM_BASE_URL=https://api.tomtom.com
OPEN_METEO_BASE_URL=https://api.open-meteo.com/v1
EXTERNAL_API_TIMEOUT=15
CACHE_TIMEOUT_SECONDS=900
```

Start the backend (from `backend/` with the virtual environment active):

```cmd
python manage.py migrate
python manage.py check
python manage.py runserver 127.0.0.1:8000
```

In a second terminal, from the repository root:

```cmd
cd frontend
npm ci
npm run dev
```

Open http://127.0.0.1:5173/. Vite proxies `/api` to the Django development server. On Linux/macOS, activate the virtual environment with `source .venv/bin/activate` and use `cp` rather than `copy`.

## API

| Method | Endpoint | Purpose |
| --- | --- | --- |
| GET | `/api/v1/health/` | Lightweight application liveness |
| POST | `/api/v1/routes/` | Truck routes, checkpoints, optional weather and load-aware recommendation |

Example request (replace departure with a future timezone-aware ISO 8601 timestamp):

```json
{
  "origin": "Chicago, Illinois, USA",
  "destination": "Denver, Colorado, USA",
  "departure_time": "2026-12-15T08:00:00-06:00",
  "sampling_interval_miles": 25,
  "include_weather": true,
  "load_weight_lbs": 35000
}
```

`sampling_interval_miles` accepts 10, 25 or 50 (default 25). The departure must be in the future. Set `include_weather` to `true` and supply a nonnegative integer `load_weight_lbs` for complete risk analysis. Routing-only requests remain supported.

Key response fields:

| Field | Description |
| --- | --- |
| `routes` | Route geometry, duration, distance and checkpoints |
| `routes[].checkpoints[].weather` | ETA-matched weather data |
| `routes[].checkpoints[].risk` | Load-aware risk and contributing factors |
| `routes[].risk_summary` | Risk mileage, average score and eligibility |
| `recommendation` | Ranked and excluded routes, deciding criterion and explanation |
| `weather_metadata` | Forecast availability and cache/batch statistics |
| `weather_timeline` | Hourly timestamps and per-location weather and risk arrays |
| `warnings` | Provider and data-completeness warnings |

Provider failures return controlled API errors. Missing forecast values are preserved as null rather than assumed to be zero.

## Repository structure

```text
backend/
  config/                    Django settings and production configuration
  planner/
    services/
      tomtom.py              Geocoding and truck routing
      checkpoints.py         Distance sampling and ETA interpolation
      weather.py             Forecast adapter, normalization and cache
      trip_weather.py        Checkpoint enrichment and hourly timeline
      risk.py                Weather and load classification
      recommendation.py      Route ranking and timeline risk
    serializers.py           Request validation
    views.py                 REST API orchestration
    test_*.py                Automated backend tests
  scripts/                   Live smoke and production verification scripts
  requirements.txt
  requirements-production.txt
frontend/
  src/
    api/                     HTTP client and API functions
    components/RouteMap.tsx   Interactive map and corridor heatmap
    types/                   TypeScript API contracts
    utils/                   Risk, formatting and geometry utilities
    App.tsx                  Trip planner dashboard
Dockerfile                   Multi-stage production build
.dockerignore
```

## Testing and verification

From `backend/`, with the virtual environment active:

```cmd
python manage.py check
python -m pytest -q
python -m pytest --cov=planner.services --cov-report=term-missing
```

From `frontend/`:

```cmd
npm run test
npm run build
npm run lint
```

Recorded local verification before the final production map-policy fix: **114 backend tests and 9 frontend tests passed (123 total)**, 93% backend service coverage, successful TypeScript/Vite production build and ESLint. The final hosted map-policy correction was subsequently verified in the browser and via HTTP headers.

With the backend running locally, `python scripts/check_risk.py` from `backend/` runs a live integrated route/weather/risk smoke test. Unlike unit tests, live smoke tests consume provider quota.

## Performance and engineering decisions

- Weather coordinates are deduplicated across routes and fetched in batches of 50.
- Forecasts are cached for 900 seconds by default. This reduces repeated external HTTP calls, but does not imply equivalent reductions in provider billing units.
- In one recorded local benchmark, 144 checkpoints reduced to 140 unique weather locations and three HTTP batches. The complete API response took 8.04 seconds; results vary with network and provider conditions.
- The complete 49-frame timeline is preloaded. Slider movement requires no new routing or weather requests.
- Leaflet Canvas route rendering, merged same-risk segments, memoized route layers and a reusable heatmap canvas reduce redraw overhead.
- UTC is used in the API. The frontend converts browser-local departure input into a timezone-aware timestamp. Wind and temperature are interpolated, while hourly precipitation uses the forecast hour corresponding to the accumulation interval.
- The timeline begins at the current UTC hour, independently of the trip's ETA-based analysis.

## Deployment

The included multi-stage Dockerfile builds the React frontend and runs Django using Gunicorn and WhiteNoise. Frontend assets and API endpoints share one HTTPS origin.

On Railway, connect the repository's `main` branch, use its root Dockerfile, generate a public domain targeting port `10000`, and configure `/api/v1/health/` as the health check. Leave the custom start command empty to use the Dockerfile's startup configuration.

Set production environment variables in the hosting dashboard (not in Git):

```dotenv
DJANGO_SECRET_KEY=REPLACE_WITH_NEW_PRODUCTION_SECRET
DJANGO_DEBUG=False
DJANGO_TRUST_PROXY=True
DJANGO_ALLOWED_HOSTS=YOUR_PUBLIC_HOSTNAME,healthcheck.railway.app
CSRF_TRUSTED_ORIGINS=https://YOUR_PUBLIC_HOSTNAME
TOMTOM_API_KEY=REPLACE_WITH_TOMTOM_KEY
TOMTOM_BASE_URL=https://api.tomtom.com
OPEN_METEO_BASE_URL=https://api.open-meteo.com/v1
EXTERNAL_API_TIMEOUT=15
CACHE_TIMEOUT_SECONDS=900
PORT=10000
```

Use the trusted-proxy setting only behind an appropriately configured HTTPS proxy. The production referrer policy is `strict-origin-when-cross-origin`, supporting legitimate OpenStreetMap tile requests without sending full cross-origin URL paths.

Hosted verification on December 14, 2026: homepage and health endpoint returned HTTP 200; a Chicago-to-Denver trip displayed three real routes, 143/143 available checkpoint forecasts, a working basemap, risk overlays and a route recommendation.

## Limitations and future work

- This is a planning prototype, not a certified safety system. It does not model crosswind direction, ice, road closures, vehicle-specific handling or mandatory driver rest stops.
- Forecasts and route availability depend on third-party data. A provider may return fewer than three distinct routes. ETAs beyond the available forecast horizon cannot be reliably assessed.
- The heatmap visualizes sampled route-corridor forecasts, not a continuous meteorological grid or radar.
- LocMemCache and API throttling are process-local. Distributed caching, stronger resource limits and production observability would be appropriate at larger scale.
- SQLite storage on the trial hosting service is ephemeral; the trip workflow does not require durable user records.
- Trial hosting has limited credits and availability. External provider quotas, licensing and attribution requirements apply; commercial usage requires appropriate provider terms.
- The production frontend build has a nonblocking bundle-size advisory. Further code splitting and larger-scale performance measurement are possible improvements.

## Data providers

[TomTom Developer](https://developer.tomtom.com/) · [Open-Meteo](https://open-meteo.com/) · [OpenStreetMap contributors](https://www.openstreetmap.org/copyright) · [Leaflet](https://leafletjs.com/)

## Author

**Muzzamil Ahmed Khan** — [GitHub](https://github.com/MuzzamilAKhan) · [Portfolio](https://muzzamilakhan.github.io/)
