"""
Geocodes the user-supplied start/finish strings for a single request.

This is the ONLY place we call an external geocoder at request time, and
only for the two endpoints the user typed in -- never for the ~8000 station
rows (those are pre-geocoded at import time, see import_fuel_data.py).
Accepts "lat,lon" directly to skip the network call entirely when possible.
"""
import re
import requests

NOMINATIM_URL = "https://nominatim.openstreetmap.org/search"
USER_AGENT = "fuel-route-planner-assessment/1.0 (contact: ashutoshkumariiitb@gmail.com)"

_COORD_RE = re.compile(r"^\s*(-?\d+(?:\.\d+)?)\s*,\s*(-?\d+(?:\.\d+)?)\s*$")


class GeocodeError(ValueError):
    pass


def geocode(location: str, session: requests.Session) -> tuple[float, float]:
    match = _COORD_RE.match(location)
    if match:
        return float(match.group(1)), float(match.group(2))

    resp = session.get(
        NOMINATIM_URL,
        params={"q": location, "format": "json", "limit": 1, "countrycodes": "us"},
        headers={"User-Agent": USER_AGENT},
        timeout=10,
    )
    resp.raise_for_status()
    data = resp.json()
    if not data:
        raise GeocodeError(f"Could not find a US location matching '{location}'.")
    return float(data[0]["lat"]), float(data[0]["lon"])
