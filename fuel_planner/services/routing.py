"""
Talks to OSRM (project-osrm.org's free public demo router -- no API key,
no request cap under normal use) to get the route geometry and true
driving distance for the whole trip in a SINGLE call. Everything else
(matching stations to the route) is done locally against data we already
have in the database.
"""
import numpy as np
import requests

from .geo import haversine_miles

OSRM_URL = "http://router.project-osrm.org/route/v1/driving/{lon1},{lat1};{lon2},{lat2}"
METERS_PER_MILE = 1609.344


class RoutingError(ValueError):
    pass


def get_route(start_lat, start_lon, finish_lat, finish_lon, session: requests.Session):
    """Single call to OSRM. Returns (route_coords [[lat,lon], ...], total_distance_miles)."""
    url = OSRM_URL.format(lon1=start_lon, lat1=start_lat, lon2=finish_lon, lat2=finish_lat)
    resp = session.get(url, params={"overview": "full", "geometries": "geojson"}, timeout=15)
    resp.raise_for_status()
    data = resp.json()

    if data.get("code") != "Ok" or not data.get("routes"):
        raise RoutingError("No drivable route found between the given start and finish.")

    route = data["routes"][0]
    # GeoJSON gives [lon, lat] pairs; flip to [lat, lon] for consistency with everything else here.
    coords = [[pt[1], pt[0]] for pt in route["geometry"]["coordinates"]]
    total_distance_miles = route["distance"] / METERS_PER_MILE
    return coords, total_distance_miles


def build_cumulative_distances(route_coords):
    """Cumulative miles traveled at each point of the polyline."""
    lats = np.array([p[0] for p in route_coords])
    lons = np.array([p[1] for p in route_coords])
    seg_lengths = haversine_miles(lats[:-1], lons[:-1], lats[1:], lons[1:])
    cumulative = np.concatenate([[0.0], np.cumsum(seg_lengths)])
    return cumulative
