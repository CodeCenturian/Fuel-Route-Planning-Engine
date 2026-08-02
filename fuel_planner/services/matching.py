"""
Matches fuel stations (already geocoded, sitting in the DB) to a route
polyline entirely in-process -- no external calls here at all. Vectorized
with numpy so it stays fast even against ~8000 stations.
"""
from typing import List

import numpy as np

from .geo import haversine_miles
from .optimizer import Station

CORRIDOR_WIDTH_MILES = 8.0
ROUTE_SAMPLE_SPACING_MILES = 3.0


def _downsample_route(route_coords, cumulative, spacing_miles):
    """Pick route points roughly `spacing_miles` apart so the corridor
    search below doesn't do a full pass over every raw polyline vertex."""
    if not route_coords:
        return [], np.array([])
    indices = [0]
    next_target = spacing_miles
    for i, d in enumerate(cumulative):
        if d >= next_target:
            indices.append(i)
            next_target += spacing_miles
    if indices[-1] != len(route_coords) - 1:
        indices.append(len(route_coords) - 1)
    sampled_coords = [route_coords[i] for i in indices]
    sampled_cum = cumulative[indices]
    return sampled_coords, sampled_cum


def match_stations_to_route(route_coords, cumulative_distances, stations_qs, corridor_miles=CORRIDOR_WIDTH_MILES) -> List[Station]:
    """
    For every FuelStation, find its closest point on the (downsampled) route
    and how far along the route that point is. Stations further than
    `corridor_miles` from the route are dropped.
    """
    sample_coords, sample_cum = _downsample_route(route_coords, cumulative_distances, ROUTE_SAMPLE_SPACING_MILES)
    if not sample_coords:
        return []

    sample_lats = np.array([p[0] for p in sample_coords])
    sample_lons = np.array([p[1] for p in sample_coords])

    stations = list(stations_qs)
    if not stations:
        return []

    station_lats = np.array([s.latitude for s in stations])
    station_lons = np.array([s.longitude for s in stations])

    # Cheap pre-filter with a bounding box (in degrees) before the exact
    # haversine pass, so we're not doing full N x M haversine math on
    # stations that are obviously nowhere near the route.
    lat_pad = corridor_miles / 69.0  # ~69 miles per degree latitude
    lon_pad = corridor_miles / 50.0  # conservative (max ~69mi/deg at equator, less at higher lat)
    lat_min, lat_max = sample_lats.min() - lat_pad, sample_lats.max() + lat_pad
    lon_min, lon_max = sample_lons.min() - lon_pad, sample_lons.max() + lon_pad

    bbox_mask = (
        (station_lats >= lat_min) & (station_lats <= lat_max)
        & (station_lons >= lon_min) & (station_lons <= lon_max)
    )
    candidate_idx = np.nonzero(bbox_mask)[0]
    if candidate_idx.size == 0:
        return []

    cand_lats = station_lats[candidate_idx]
    cand_lons = station_lons[candidate_idx]

    # Distance from every candidate station to every sampled route point.
    # (candidates x samples) matrix -- fine at this scale (a few thousand x a few hundred).
    dist_matrix = haversine_miles(
        cand_lats[:, None], cand_lons[:, None],
        sample_lats[None, :], sample_lons[None, :],
    )
    nearest_sample_idx = np.argmin(dist_matrix, axis=1)
    nearest_dist = dist_matrix[np.arange(len(candidate_idx)), nearest_sample_idx]

    matched: List[Station] = []
    for i, station_i in enumerate(candidate_idx):
        if nearest_dist[i] <= corridor_miles:
            station = stations[station_i]
            distance_along_route = float(sample_cum[nearest_sample_idx[i]])
            matched.append(Station(distance=distance_along_route, price=station.retail_price, ref=station))

    return matched
