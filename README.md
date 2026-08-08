# Fuel Route Planner

<div>
    <a href="https://www.loom.com/share/3055dd31969f4f60aa61219d657701f5">
      <p>Fuel Optimization Routing With Limited API Calls - Watch Video</p>
    </a>
    <a href="https://www.loom.com/share/3055dd31969f4f60aa61219d657701f5">
      <img style="max-width:300px;" src="https://cdn.loom.com/sessions/thumbnails/3055dd31969f4f60aa61219d657701f5-31a5dbe055548fc6-full-play.gif#t=0.1">
    </a>
  </div>


Given a US start and finish location, returns the driving route, the
cost-optimal set of fuel stops along it (vehicle range: 500 mi, 10 mpg),
and the total projected fuel cost.

## Setup

```bash
python -m venv venv && source venv/bin/activate
pip install -r requirements.txt

python manage.py migrate
python manage.py import_fuel_data   # one-time: geocodes + seeds ~7.5k stations, takes ~10-20s
python manage.py runserver
```

## API

`POST /api/route/`

```json
{ "start": "Chicago, IL", "finish": "Dallas, TX" }
```

`start`/`finish` also accept `"lat,lon"` directly (e.g. `"41.8781,-87.6298"`), which
skips the geocoding call entirely.

Response:

```json
{
  "start": {"query": "Chicago, IL", "latitude": 41.88, "longitude": -87.63},
  "finish": {"query": "Dallas, TX", "latitude": 32.78, "longitude": -96.80},
  "total_distance_miles": 805.5,
  "total_gallons_consumed": 80.55,
  "total_fuel_cost_usd": 88.76,
  "fuel_stops": [
    {
      "name": "QUIKTRIP #608", "city": "Saint Peters", "state": "MO",
      "latitude": 38.79, "longitude": -90.63,
      "price_per_gallon": 2.904, "distance_along_route_miles": 265.6,
      "gallons_purchased": 26.56, "cost": 77.12
    }
  ],
  "route_geometry": [[41.88, -87.63], ...]
}
```

Errors return `400` (bad geocode/routing input), `422` (no feasible fuel plan --
e.g. a >500mi gap with no station in between), or `502` (upstream OSRM/Nominatim
failure), each with an `{"error": "..."}` body.

## Architecture / design decisions

**External API budget: 1-3 calls per request.**
1 call to OSRM for the route geometry + true driving distance. 0-2 calls to
Nominatim to geocode `start`/`finish` (0 if you pass `"lat,lon"` directly).
Matching stations to the route and running the optimizer are both pure local
computation -- no external calls.

**The CSV has no lat/lon, only city/state/address text.** Geocoding all ~7.5k rows
live, per request, would be slow and abuse a free API. Instead,
`import_fuel_data` geocodes **once, at seed time**, using a free offline
US-cities coordinate table (city+state -> lat/lon), falling back to a single
live Nominatim call only for the handful of cities missing from that table
(6 cities in this dataset). This means station coordinates are at
**city-level granularity**, not exact street address -- multiple stations in
the same city share the same point. That's a deliberate tradeoff to keep
import fast and avoid rate-limiting a free geocoder; the alternative
(precise per-station geocoding) would need a paid geocoding API to do
~7,500 lookups without getting throttled.

**Matching stations to the route** (`services/matching.py`): the route
polyline is downsampled to ~3-mile spacing, then every station within a
configurable corridor (default 8 miles) of the nearest sampled point is
kept, tagged with its distance-along-route. This is vectorized with numpy
(bounding-box prefilter + batched haversine), not a Python loop over 7,500
rows, which is what keeps a request fast even against the full dataset.

**The optimizer** (`services/optimizer.py`, the core logic): a provably-optimal
greedy for "minimize fuel cost with a capacitated tank" -- at every station,
look ahead within one tank of range for the nearest point (another station
or the finish) priced at-or-below the current price. If found, buy just
enough to reach it (or nothing, if already able to coast there). If not
found (this station is the best price currently reachable), fill the tank
completely. See the module docstring and `fuel_planner/tests.py` for the
worked example this was validated against.

**Feasibility:** if any gap between consecutive waypoints (start, a station,
the finish) exceeds the 500mi range, the route is infeasible and the API
returns a `422` explaining exactly where the gap is -- rather than silently
returning a wrong/incomplete answer.

**Caching:** identical `(start, finish)` requests are cached (in-process,
15 min TTL) so repeat calls -- e.g. reloading a map view -- don't re-hit
OSRM/Nominatim or redo the matching/optimization work.

## Tests

```bash
python manage.py test fuel_planner
```

Covers the optimizer's core correctness (worked numeric example, infeasible
routes, "never overbuy when something cheaper is ahead", "top off fully when
this is the best price reachable") without needing network access, plus a
DB-backed test that the route-corridor matching excludes out-of-corridor
stations.

## Known simplifications (worth being upfront about)

- Station coordinates are city-level (see above), not exact street address.
- The optimizer assumes you can buy fuel in any fractional amount and fill
  to any level (not just "full tank or nothing") -- this is what makes it
  cost-optimal rather than just feasible.
- OSRM's free public demo server is used for routing; it's rate-limited for
  heavy use but fine for an assessment/demo. A production deployment would
  point `OSRM_URL` at a self-hosted OSRM instance or a paid routing API.
