"""
Seeds the FuelStation table from the OPIS price CSV.

Key design decision: we geocode ONCE here, at import time, not per-request.
The CSV only gives city/state (no lat/lon), so we resolve coordinates via a
free, offline city->coordinate lookup table (MIT-licensed US cities dataset).
Any city not found there falls back to a live Nominatim lookup -- but that
only fires for a small number of edge-case city names, not all ~8000 rows,
which is what keeps this whole pipeline within a reasonable API budget.

Run with: python manage.py import_fuel_data
"""
import csv
import os
import time
from typing import Dict, Tuple

import requests
from django.conf import settings
from django.core.management.base import BaseCommand

from fuel_planner.models import FuelStation

US_CITIES_CSV_URL = "https://raw.githubusercontent.com/kelvins/US-Cities-Database/main/csv/us_cities.csv"
CITIES_CACHE_PATH = os.path.join(settings.BASE_DIR, "us_cities_reference.csv")
NOMINATIM_URL = "https://nominatim.openstreetmap.org/search"
USER_AGENT = "fuel-route-planner-assessment/1.0 (contact: ashutoshkumariiitb@gmail.com)"


class Command(BaseCommand):
    help = "Import and geocode fuel station data from the OPIS CSV into the database."

    def add_arguments(self, parser):
        parser.add_argument(
            "--csv",
            default=os.path.join(settings.BASE_DIR, "fuel-prices-for-be-assessment.csv"),
            help="Path to the OPIS fuel price CSV.",
        )

    def handle(self, *args, **options):
        csv_path = options["csv"]
        if not os.path.exists(csv_path):
            self.stderr.write(self.style.ERROR(f"CSV not found at {csv_path}"))
            return

        city_coords = self._load_city_coordinates()
        us_states = {state for (state, _city) in city_coords.keys()}

        with open(csv_path, newline="", encoding="utf-8") as f:
            reader = csv.DictReader(f)
            rows = list(reader)

        self.stdout.write(f"Read {len(rows)} rows from CSV.")
        FuelStation.objects.all().delete()

        stations = []
        skipped_non_us = 0
        skipped_bad_row = 0
        geocoded_live = 0
        nominatim_cache: Dict[Tuple[str, str], Tuple[float, float]] = {}

        for row in rows:
            try:
                opis_id = int(row["OPIS Truckstop ID"])
                name = row["Truckstop Name"].strip()
                address = row["Address"].strip()
                city = row["City"].strip()
                state = row["State"].strip().upper()
                rack_id = int(row["Rack ID"])
                price = float(row["Retail Price"])
            except (KeyError, ValueError):
                skipped_bad_row += 1
                continue

            # The sheet includes Canadian provinces (AB, BC, ON, ...); the
            # assignment scope is USA only.
            if state not in us_states:
                skipped_non_us += 1
                continue

            key = (state, city.lower())
            coords = city_coords.get(key)

            if coords is None:
                coords = nominatim_cache.get(key)
            if coords is None and key not in nominatim_cache:
                coords = self._geocode_live(city, state)
                nominatim_cache[key] = coords  # cache even a None to avoid re-hitting a dead lookup
                if coords is not None:
                    geocoded_live += 1

            if coords is None:
                skipped_bad_row += 1
                continue

            lat, lon = coords
            stations.append(
                FuelStation(
                    opis_id=opis_id, name=name, address=address, city=city, state=state,
                    rack_id=rack_id, retail_price=price, latitude=lat, longitude=lon,
                )
            )

        FuelStation.objects.bulk_create(stations, batch_size=1000)

        self.stdout.write(self.style.SUCCESS(
            f"Imported {len(stations)} stations.\n"
            f"Skipped (non-US province): {skipped_non_us}\n"
            f"Skipped (malformed row / no coords found): {skipped_bad_row}\n"
            f"Resolved via live Nominatim fallback: {geocoded_live}"
        ))

    def _load_city_coordinates(self) -> Dict[Tuple[str, str], Tuple[float, float]]:
        if not os.path.exists(CITIES_CACHE_PATH):
            self.stdout.write("Downloading offline US city coordinate reference...")
            resp = requests.get(US_CITIES_CSV_URL, timeout=30)
            resp.raise_for_status()
            with open(CITIES_CACHE_PATH, "wb") as f:
                f.write(resp.content)

        mapping: Dict[Tuple[str, str], Tuple[float, float]] = {}
        with open(CITIES_CACHE_PATH, newline="", encoding="utf-8") as f:
            for row in csv.DictReader(f):
                key = (row["STATE_CODE"].strip().upper(), row["CITY"].strip().lower())
                mapping[key] = (float(row["LATITUDE"]), float(row["LONGITUDE"]))
        return mapping

    def _geocode_live(self, city: str, state: str):
        """Only called for the handful of cities missing from the offline
        dataset. Respects Nominatim's 1 req/sec usage policy."""
        try:
            time.sleep(1.0)
            resp = requests.get(
                NOMINATIM_URL,
                params={"q": f"{city}, {state}, USA", "format": "json", "limit": 1},
                headers={"User-Agent": USER_AGENT},
                timeout=10,
            )
            resp.raise_for_status()
            data = resp.json()
            if data:
                return float(data[0]["lat"]), float(data[0]["lon"])
        except requests.RequestException as e:
            self.stderr.write(self.style.WARNING(f"Nominatim lookup failed for {city}, {state}: {e}"))
        return None
