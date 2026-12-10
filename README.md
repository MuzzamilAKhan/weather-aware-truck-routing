\# WeatherRoute AI



Weather-aware truck route planning and risk assessment built with React, TypeScript, Material UI, and Django REST Framework.



\## Overview



WeatherRoute AI is designed to help truck drivers compare alternative routes using forecast weather conditions, estimated arrival times, vehicle load, and travel duration.



\## Technology Stack



\- \*\*Frontend:\*\* React, TypeScript, Vite, Material UI

\- \*\*Backend:\*\* Python, Django, Django REST Framework

\- \*\*Mapping:\*\* Leaflet, React Leaflet, Leaflet.heat

\- \*\*API communication:\*\* Axios, TanStack Query, HTTPX

\- \*\*Testing:\*\* pytest, Vitest, React Testing Library

\- \*\*Development database:\*\* SQLite



\## Implementation Status



| Module | Status |

|---|---|

| Backend foundation | Implemented |

| Environment configuration | Implemented |

| Health API | Implemented |

| Frontend foundation | Implemented |

| Routing and geocoding | Pending |

| Checkpoint and ETA engine | Pending |

| Weather forecast integration | Pending |

| Risk calculation and recommendation | Pending |

| Interactive route map | Pending |

| Forecast heatmap and timeline | Pending |

| Hosted deployment | Pending |



\## Architecture



The React frontend communicates with Django through a versioned REST API. Routing, checkpoint generation, weather retrieval, risk assessment, and recommendation logic will be organized into independent backend services.



\## API



`GET /api/v1/health/`



Returns application liveness information.



\## Security



Provider credentials and application secrets are managed through environment variables. Local environment files, databases, dependency directories, and generated build artifacts are excluded from version control.



\## Development Status



This project is currently under active development. Routing and weather-risk functionality must be implemented and verified before the application is considered complete.

