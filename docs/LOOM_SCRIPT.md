# Loom walkthrough script (5-10 minutes)

Tip: have the backend and frontend running, an ORS key configured, and a trip ready (e.g. Denver, CO -> Salt Lake City, UT, ~35,000 lb, departing tomorrow). Pick a trip under ~100 km as well if you want to show three alternatives.

**1. Introduction (0:00 - 0:45)**
"This is Weather-Aware Truck Routing, a React + Django app that compares up to three truck routes and recommends the one with the lowest assessed weather risk, using forecasts at the time the truck will actually arrive at each point and the weight of the load."

**2. Architecture & stack (0:45 - 1:45)**
Show the README diagram. React/Vite frontend (Leaflet, Recharts, Axios), Django REST backend, SQLite. External services: OpenRouteService (routes), Open-Meteo (forecasts), Nominatim (place search), OpenStreetMap tiles. API keys live only on the server. Point out the backend modules: `routing_service`, `weather_service`, `risk_calculator`, `recommendation`, `services` (orchestration), thin `views`.

**3. Entering the trip (1:45 - 2:45)**
Type an origin and destination and pick suggestions (debounced search). Show validation: try a negative load, a past date, no destination selected.

**4. Departure and load (2:45 - 3:15)**
Date/time (origin local time), load weight in lb, checkpoint interval 10/25/50 miles. Click **Generate Safe Routes**.

**5. Alternatives (3:15 - 4:00)**
Route cards: distance, duration, ETA, severe/high miles, average risk. Explain honesty rule: if OpenRouteService returns fewer than three routes the app says so and never duplicates one.

**6-7. Checkpoints & risk (4:00 - 5:30)**
Click a checkpoint on the map: ETA, wind/rain/snow, final risk and explanation. Open the table: sort by risk, filter to Severe. Explain: ETA = departure + share of trip time; forecast taken for the nearest hour to that ETA. Show a checkpoint raised by the load rule (weight icon). Change the load and re-run to show the classification change.

**8-9. Comparison & recommendation (5:30 - 6:30)**
Recommendation banner and "How routes are ranked": No Travel exclusion first, then severe miles, high miles, average score, time. Show a route's disadvantages. Mention the all-routes-unsafe warning and that wording is "lowest assessed weather risk", never "safe".

**10. Map, analytics, heatmap (6:30 - 8:00)**
Charts (risk miles, distribution, comparison, conditions along route). Heatmap: switch layer (combined/wind/rain/snow), drag the 0-48 h slider; explain no extra API calls (data arrives once, cached on the server for 30 min). Show an unavailable-forecast hour if you can.

**11. Backend (8:00 - 9:00)**
Open `risk_calculator.py` (boundaries: 0.25 is Moderate, 1.00 is Severe...), `recommendation.py` (tuple sort key), `weather_service.py` (batching, caching, units, UTC matching).

**12. Tests & close (9:00 - 10:00)**
Run `python manage.py test`. Mention what is covered: thresholds, load rules, checkpoints, ETA, forecast matching, missing data, ranking, No Travel exclusion, all-unsafe scenario, with all external APIs mocked. Close with limitations (constant-speed ETA, alternatives limit, forecast range) and next steps.
