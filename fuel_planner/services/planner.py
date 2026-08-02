"""
Orchestrates a single route-planning request:
  1. geocode start + finish            (1-2 calls, skipped if coords given directly)
  2. get route geometry from OSRM      (1 call)
  3. match DB stations to the route    (0 calls -- local numpy computation)
  4. run the fuel-purchase optimizer   (0 calls -- pure computation)

Total external calls per request: 1 (best case, coords given) to 3 (worst case).
"""
import requests

from fuel_planner.models import FuelStation

from .geocode import geocode
from .matching import match_stations_to_route
from .optimizer import compute_fuel_plan, InfeasibleRouteError
from .routing import build_cumulative_distances, get_route, RoutingError


def plan_route(start: str, finish: str) -> dict:
    session = requests.Session()

    start_lat, start_lon = geocode(start, session)
    finish_lat, finish_lon = geocode(finish, session)

    route_coords, total_distance = get_route(start_lat, start_lon, finish_lat, finish_lon, session)
    cumulative = build_cumulative_distances(route_coords)

    candidate_stations = match_stations_to_route(route_coords, cumulative, FuelStation.objects.all())

    plan = compute_fuel_plan(total_distance, candidate_stations)

    stops = [
        {
            "name": p.station.ref.name,
            "address": p.station.ref.address,
            "city": p.station.ref.city,
            "state": p.station.ref.state,
            "latitude": p.station.ref.latitude,
            "longitude": p.station.ref.longitude,
            "price_per_gallon": round(p.station.ref.retail_price, 3),
            "distance_along_route_miles": round(p.station.distance, 1),
            "gallons_purchased": round(p.gallons, 2),
            "cost": round(p.cost, 2),
        }
        for p in plan.purchases
    ]

    return {
        "start": {"query": start, "latitude": start_lat, "longitude": start_lon},
        "finish": {"query": finish, "latitude": finish_lat, "longitude": finish_lon},
        "total_distance_miles": round(total_distance, 1),
        "total_gallons_consumed": round(plan.total_gallons_consumed, 2),
        "total_fuel_cost_usd": round(plan.total_cost, 2),
        "fuel_stops": stops,
        "route_geometry": route_coords,
    }
