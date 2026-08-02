"""
Unit tests. The optimizer tests need no network/DB and cover the actual
algorithm correctness -- these are the ones worth running live on the
Loom call. The routing/matching tests use Django's TestCase with a small
seeded DB and don't hit OSRM or Nominatim.
"""
from django.test import TestCase

from fuel_planner.models import FuelStation
from fuel_planner.services.optimizer import (
    Station, compute_fuel_plan, InfeasibleRouteError,
)
from fuel_planner.services.matching import match_stations_to_route
from fuel_planner.services.routing import build_cumulative_distances


class OptimizerTests(TestCase):
    def test_worked_example_from_design_doc(self):
        # 900mi route, 500mi range, stations at 150/300/480/650/800
        stations = [
            Station(150, 3.20, "A"),
            Station(300, 2.80, "B"),
            Station(480, 3.50, "C"),
            Station(650, 2.50, "D"),
            Station(800, 3.00, "E"),
        ]
        plan = compute_fuel_plan(900, stations)
        self.assertAlmostEqual(plan.total_cost, 104.50, places=2)
        self.assertEqual([p.station.ref for p in plan.purchases], ["B", "D"])

    def test_no_stop_needed_when_route_shorter_than_range(self):
        plan = compute_fuel_plan(300, [Station(100, 3.0, "x")])
        self.assertEqual(plan.total_cost, 0)
        self.assertEqual(len(plan.purchases), 0)

    def test_infeasible_gap_raises(self):
        with self.assertRaises(InfeasibleRouteError):
            compute_fuel_plan(1200, [Station(400, 3.0, "a"), Station(1000, 2.0, "b")])

    def test_no_stations_and_route_exceeds_range_raises(self):
        with self.assertRaises(InfeasibleRouteError):
            compute_fuel_plan(800, [])

    def test_never_buys_more_than_needed_when_cheaper_station_ahead(self):
        # An expensive station sits right near the start; a cheap one is well within
        # range. The optimizer should skip buying at the expensive one entirely.
        stations = [Station(10, 5.0, "expensive"), Station(400, 1.0, "cheap")]
        plan = compute_fuel_plan(600, stations)
        self.assertEqual(len(plan.purchases), 1)
        self.assertEqual(plan.purchases[0].station.ref, "cheap")

    def test_tops_off_fully_when_nothing_cheaper_is_reachable(self):
        # station1 (cheap) has nothing cheaper within range (station2 is pricier,
        # and the finish itself isn't reachable from station1) -> must fill to full.
        stations = [Station(50, 1.0, "cheap"), Station(540, 2.0, "pricier")]
        plan = compute_fuel_plan(600, stations)
        self.assertEqual(len(plan.purchases), 2)
        cheap_purchase = plan.purchases[0]
        self.assertEqual(cheap_purchase.station.ref, "cheap")
        # arrives at mile 50 with 450mi left in tank (500-50); tops off to full 500mi range -> buys 50mi worth = 5 gallons
        self.assertAlmostEqual(cheap_purchase.gallons, 5.0, places=2)


class MatchingTests(TestCase):
    def setUp(self):
        # Two stations near a straight route from (0,0) to (0,1) degrees (~69 miles east-west at equator is wrong,
        # but fine for a synthetic "is it within corridor" unit test using small offsets).
        FuelStation.objects.create(
            opis_id=1, name="Near Station", address="", city="Testville", state="TX",
            rack_id=1, retail_price=3.0, latitude=0.01, longitude=0.5,
        )
        FuelStation.objects.create(
            opis_id=2, name="Far Station", address="", city="Nowhere", state="TX",
            rack_id=1, retail_price=2.0, latitude=5.0, longitude=0.5,
        )

    def test_matches_only_stations_within_corridor(self):
        route_coords = [[0.0, lon] for lon in [i / 100 for i in range(101)]]  # (0,0) -> (0,1)
        cumulative = build_cumulative_distances(route_coords)
        matched = match_stations_to_route(route_coords, cumulative, FuelStation.objects.all(), corridor_miles=8.0)
        names = {m.ref.name for m in matched}
        self.assertIn("Near Station", names)
        self.assertNotIn("Far Station", names)
