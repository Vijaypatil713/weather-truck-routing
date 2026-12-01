# Weather-Aware Truck Routing System

A full-stack web app (React + Django REST) that helps truck drivers choose the route with the **lowest assessed weather risk** between two places. It compares up to three real route alternatives, samples weather checkpoints along each one, looks up the forecast for the hour the truck is expected to arrive at each checkpoint, adjusts the risk for the weight of the load, and recommends a route using a fixed, explainable priority order.

> Status: built and tested locally as described under [Testing](#testing). It has **not** been deployed by the author of this repository; follow [Deployment](#deployment) to host it.

## Main features
- Trip planner with searchable origin/destination (Nominatim), date, time, load weight (lb) and checkpoint interval (10 / 25 / 50 miles), validated in the browser **and** on the server.
- Up to three alternative truck routes from OpenRouteService. If fewer come back, the app says so and never duplicates a route.
- **Time-aware weather:** checkpoint ETA = departure + share of the trip duration; the Open-Meteo forecast for the nearest hour to that ETA is used. Current weather is never substituted; missing data is shown as *unavailable*.
- Exact wind / rain / snow thresholds plus load-specific rules, in small reusable, unit-tested functions.
- Distance-weighted route risk (no double counting) and a deterministic recommendation engine with No Travel exclusion and an "all routes unsafe" warning.
- Dashboard: route cards, interactive Leaflet map (route lines, risk-coloured checkpoints, popups), sortable/filterable checkpoint table, Recharts analytics, and a weather heatmap with layer selector and a 0-48 hour forecast slider.
- SQLite persistence of analysed trips, API timeouts, response caching, batching, rate-limit handling, retry button, responsive layout.

## Technology stack
| Layer | Tools |
|---|---|
| Frontend | React 18, Vite, JavaScript, HTML5, CSS3, React Router, Axios, Leaflet + React-Leaflet, Recharts, Lucide icons |
| Backend | Python 3.10+, Django 5, Django REST Framework, django-cors-headers, Requests, SQLite, WhiteNoise, Gunicorn |
| External APIs | OpenRouteService (routes), Open-Meteo (forecast), Nominatim (geocoding), OpenStreetMap tiles |
| Hosting | Vercel (frontend), Render (backend), GitHub |

## Architecture
```mermaid
flowchart LR
  U[Browser: React + Leaflet] -->|axios /api| D[Django REST API]
  D --> V[views.py - validation + JSON]
  V --> S[services.py - orchestration]
  S --> R[routing_service.py] -->|HTTPS| ORS[(OpenRouteService)]
  S --> W[weather_service.py] -->|HTTPS| OM[(Open-Meteo)]
  V --> G[routing_service.geocode] -->|HTTPS| N[(Nominatim)]
  S --> RC[risk_calculator.py]
  S --> RE[recommendation.py]
  V --> P[persistence.py] --> DB[(SQLite)]
  U -->|tiles| OSM[(OpenStreetMap)]
```
Request flow for `POST /api/trips/analyze/`: validate -> resolve origin time zone -> get routes -> build checkpoints and ETAs -> one batched forecast download -> classify every checkpoint -> summarise each route -> recommend -> save -> respond.

## Folder structure
```
weather-truck-routing/
├── README.md  render.yaml  .gitignore
├── docs/            API.md, LOOM_SCRIPT.md
├── backend/
│   ├── manage.py  requirements.txt  .env.example  build.sh
│   ├── config/      settings.py, urls.py, wsgi.py
│   └── routing/
│       ├── models.py  serializers.py  views.py  urls.py  persistence.py  admin.py
│       ├── services.py          geometry, checkpoints, ETA, orchestration
│       ├── routing_service.py   OpenRouteService + Nominatim
│       ├── weather_service.py   Open-Meteo, caching, forecast matching
│       ├── risk_calculator.py   thresholds, load rules, route risk
│       ├── recommendation.py    ranking + explanation
│       ├── errors.py            ServiceError
│       ├── tests.py             57 logic tests (APIs mocked)
│       └── test_api.py          8 API tests (APIs mocked)
└── frontend/
    ├── package.json  vite.config.js  vercel.json  .env.example  index.html
    └── src/
        ├── components/  Header, TripForm, LocationInput, RouteCard, RouteMap, CheckpointTable,
        │                WeatherHeatmap, WeatherCharts, RiskLegend, RecommendationBanner,
        │                LoadingSpinner, ErrorMessage
        ├── pages/       Dashboard.jsx, About.jsx
        ├── services/    api.js       hooks/  useDebounce, useHealth       utils/  risk.js, format.js
        └── App.jsx  main.jsx  index.css
```

## API integrations
- **OpenRouteService Directions** (`driving-hgv` truck profile by default, `/geojson` endpoint, `alternative_routes.target_count = 3`). Needs a free API key. ORS limits alternatives for long trips; when it refuses, the backend retries for a single route and tells the user why.
- **Open-Meteo Forecast** (no key): hourly `wind_speed_10m`, `rain`, `showers`, `snowfall`, requested in mph / inches / UTC, many locations per request.
- **Nominatim** place search with an identifying User-Agent (set `NOMINATIM_USER_AGENT`). Respect its usage policy; results are cached.
- **OpenStreetMap** raster tiles for the maps.

Endpoints are listed in [docs/API.md](docs/API.md).

## Weather risk rules
| Level | Wind (mph) | Rain (in/h) | Snow (in/h) |
|---|---|---|---|
| Low (1) | < 25 | < 0.10 | < 0.5 |
| Moderate (2) | 25 - 34 | 0.10 - 0.25 | 0.5 - 1.0 |
| High (3) | 35 - 44 | > 0.25 - 0.50 | > 1.0 - 2.0 |
| Severe (4) | 45 - 54 | > 0.50 - 1.00 | > 2.0 - 3.0 |
| No Travel (5) | >= 55 | > 1.00 | > 3.0 |

Boundaries never overlap: rain 0.25 = Moderate, rain 1.00 = Severe, snow 1.0 = Moderate, wind 45 = Severe. A checkpoint takes the **highest** of the three. If any of the three values is missing the checkpoint is **Unknown**, never Low.

## Load rules
| Condition | Result |
|---|---|
| Wind >= 55 mph | No Travel, any load |
| Wind 45 - 54 mph and load > 30,000 lb | No Travel |
| Wind 35 - 44 mph and load > 40,000 lb | Severe |

The final level is the higher of the weather level and the load-rule level (`risk_calculator.apply_load_rules`).

## Route risk and recommendation
Each checkpoint owns the road halfway to its neighbours (first starts at 0, last ends at the destination), so segments add up to the route length with no overlap. Risk miles per level are summed from those segments. The average score is distance-weighted (Low=1 ... No Travel=5) over segments **with** a forecast; unknown miles and their percentage are reported separately.

Ranking (`recommendation.py`, deterministic):
0. Routes with any No Travel segment are excluded first (and routes with no forecast at all cannot be recommended).
1. Fewest Severe miles
2. Fewest High-risk miles
3. Lowest average risk score
4. Shortest duration (final tie-break: original route order)

If every route contains No Travel segments the app shows a "No safe route available" warning and recommends nothing. Wording is always "lowest assessed weather risk", never "safe".

### Weather assumptions (also returned by the API)
- ETA assumes constant average speed along each route.
- Open-Meteo hourly `rain`, `showers` and `snowfall` are totals over the preceding hour, so they are used directly as inches/hour. No daily total is divided to fake a rate.
- Rain intensity = `rain` + `showers`. `precipitation` is not used because it also contains snow water.
- Times are matched in UTC to the nearest forecast hour; the user's departure time is interpreted in the origin's time zone.

## Installation
Requirements: **Python 3.10+**, **Node.js 18+** (LTS recommended), Git. Commands below are for Windows PowerShell in VS Code (the integrated terminal).

### 1. Get API keys / environment
Create a free key at https://openrouteservice.org/dev/#/signup. Open-Meteo needs no key.

```powershell
cd backend
copy .env.example .env
```
Edit `backend/.env`: set `ORS_API_KEY`, a random `DJANGO_SECRET_KEY`, and your email in `NOMINATIM_USER_AGENT`. `.env` is git-ignored; never commit it.

### 2. Run the backend
```powershell
cd backend
python -m venv venv
venv\Scripts\Activate.ps1          # if blocked: Set-ExecutionPolicy -Scope Process Bypass
pip install -r requirements.txt
python manage.py migrate
python manage.py runserver
```
Check http://127.0.0.1:8000/api/health/ . On macOS/Linux activate with `source venv/bin/activate`.

### 3. Run the frontend (second terminal)
```powershell
cd frontend
copy .env.example .env             # leave VITE_API_BASE_URL empty for local development
npm install
npm run dev
```
Open http://localhost:5173 . In development Vite proxies `/api` to Django, so no CORS configuration is needed.

## Testing
```powershell
cd backend
python manage.py test        # run after creating backend/.env (see Installation step 1)
```
Covers: all wind/rain/snow boundaries, load rules, checkpoint distances, ETA, nearest-hour forecast matching, missing data, route mileage, ranking priorities, No Travel exclusion, all-unsafe scenario, routing/weather service error handling, and an end-to-end analysis proving each checkpoint uses the weather at its own arrival time. External APIs are mocked; no API keys or internet are required.

**What was actually run while building this project:** the 57 logic tests in `routing/tests.py` were executed (and mutation-checked by deliberately breaking rules) in an environment without Django installed, with only the Django `settings`/`cache` imports stubbed. The 8 API tests in `routing/test_api.py` need real Django and **were not run there**, and the Django server and `npm run build` were not run in that environment either. The frontend components were bundled with esbuild and server-rendered against real analysis output with Leaflet/Recharts stubbed, which checks syntax, imports and data handling but not the real maps or charts. Please run the commands above on your machine and report anything that fails.

## Deployment
### Push to GitHub
```powershell
cd weather-truck-routing
git init
git add .
git status                          # confirm .env is NOT listed
git commit -m "Weather-aware truck routing system"
git branch -M main
```
Create an empty repository on https://github.com/new (no README), then:
```powershell
git remote add origin https://github.com/<your-user>/<your-repo>.git
git push -u origin main
```

### Backend on Render
1. Render dashboard -> **New + -> Web Service** -> connect the GitHub repo.
2. Root Directory `backend`, Runtime Python 3, Build Command `bash build.sh`, Start Command `gunicorn config.wsgi:application --workers 1 --threads 4 --timeout 120`. (Or use `render.yaml` as a Blueprint.)
3. Environment variables: `PYTHON_VERSION=3.12.3`, `DJANGO_DEBUG=False`, `DJANGO_SECRET_KEY=<long random>`, `DJANGO_ALLOWED_HOSTS=<your-service>.onrender.com`, `ORS_API_KEY=<key>`, `NOMINATIM_USER_AGENT=<app + email>`, and (after step below) `CORS_ALLOWED_ORIGINS=https://<your-app>.vercel.app` (no trailing slash).
4. Deploy and open `https://<your-service>.onrender.com/api/health/`.
Notes: the free tier sleeps when idle (first request is slow) and its disk is ephemeral, so saved trip history resets on redeploy.

### Frontend on Vercel
1. Vercel -> **Add New -> Project** -> import the repo, set Root Directory `frontend` (Framework: Vite; build `npm run build`, output `dist`).
2. Environment variable: `VITE_API_BASE_URL=https://<your-service>.onrender.com/api`.
3. Deploy. `vercel.json` rewrites all paths to `index.html` so `/about` works on refresh.

### Connect and verify
- Put the Vercel URL into Render's `CORS_ALLOWED_ORIGINS` and redeploy the backend.
- Open the Vercel site: the header status should read "API & weather online". Generate a trip and confirm routes, checkpoints, map and heatmap appear. If the browser console shows a CORS error, the origin in `CORS_ALLOWED_ORIGINS` does not match exactly.

## Screenshots
Add your own after running the app, e.g. `docs/screenshots/dashboard.png`, `routes.png`, `heatmap.png`, and link them here.

## Known limitations
- ETAs use constant average speed per route; traffic, rest breaks and speed changes are not modelled.
- OpenRouteService often returns fewer than three alternatives and only supports them on shorter trips; long trips usually yield one route. The app reports this honestly.
- Open-Meteo forecasts reach about 16 days; later times are shown as unavailable. Weather is gridded (kilometre scale), so local effects such as mountain passes can be missed.
- Weather only: closures, ice/road surface, visibility, traffic and road works are not assessed.
- A route is limited to 150 checkpoints (choose a larger interval for very long trips); very long geometries are thinned to about 4,000 points for the browser.
- Free-tier API quotas apply (ORS daily limits, Nominatim 1 request/second policy); the backend throttles and caches to stay inside them.
- The heatmap is a corridor overlay along the route, not a full-area weather map.
- Trip history is saved but there is no user interface to browse it yet (`GET /api/trips/` exists).
