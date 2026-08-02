"""
Core fuel-purchase optimization.

Problem: travel `total_distance` miles along a route. Vehicle starts with a
full tank (TANK_RANGE_MILES of range), gets MILES_PER_GALLON. A set of fuel
stations sit at known distances along the route with known per-gallon
prices. Never let the tank run empty. Minimize total dollars spent.

At every station you pass, look ahead (within one tank of range) for the
nearest point that is EITHER the finish OR another station priced at or
below the current station's price. Call that point the "target".

  - If you already have enough fuel to reach the target, buy nothing --
    driving past a station without buying is correct when a cheaper (or
    equally cheap) option is already reachable.
  - If not, buy exactly enough to reach the target. Never buy more than
    needed when something as-cheap-or-cheaper is coming up.
  - If nothing cheaper is reachable within range (this station is the best
    price you can currently reach), fill the tank completely -- stock up
    on the best price available.

This naturally produces a sparse set of stops; most stations are passed
without a purchase.
"""

from dataclasses import dataclass, field
from typing import List, Optional

TANK_RANGE_MILES = 500.0
MILES_PER_GALLON = 10.0
_EPS = 1e-6


@dataclass
class Station:
    distance: float          # miles along the route from the start
    price: float             # $/gallon
    ref: object = None       # opaque payload (e.g. the FuelStation / dict), carried through untouched


@dataclass
class Purchase:
    station: Station
    gallons: float
    cost: float


@dataclass
class FuelPlan:
    total_distance: float
    total_gallons_consumed: float
    total_cost: float
    purchases: List[Purchase] = field(default_factory=list)


class InfeasibleRouteError(ValueError):
    """Raised when no sequence of stops can keep the tank from running dry."""
    pass


def _check_feasible(total_distance: float, stations: List[Station], tank_range: float) -> None:
    """Every gap between consecutive mandatory waypoints (start, each station,
    finish) must be coverable on one full tank, or there is no valid route."""
    points = [0.0] + [s.distance for s in stations] + [total_distance]
    for i in range(1, len(points)):
        gap = points[i] - points[i - 1]
        if gap > tank_range + _EPS:
            raise InfeasibleRouteError(
                f"No feasible fuel plan: a {gap:.1f} mi gap exists between mile "
                f"{points[i - 1]:.1f} and mile {points[i]:.1f}, which exceeds the "
                f"vehicle's {tank_range:.0f} mi range. No station sits inside that gap."
            )


def compute_fuel_plan(
    total_distance: float,
    stations: List[Station],
    tank_range: float = TANK_RANGE_MILES,
    mpg: float = MILES_PER_GALLON,
) -> FuelPlan:
    if total_distance < 0:
        raise ValueError("total_distance must be >= 0")

    stations = sorted(
        [s for s in stations if 0.0 <= s.distance <= total_distance + _EPS],
        key=lambda s: s.distance,
    )

    _check_feasible(total_distance, stations, tank_range)

    n = len(stations)
    pos = 0.0
    fuel = tank_range  # miles of range currently in the tank; starts full
    purchases: List[Purchase] = []

    for i, s in enumerate(stations):
        # Drive from wherever we are to this station.
        fuel -= (s.distance - pos)
        pos = s.distance
        if fuel < -_EPS:
            # Should be unreachable given _check_feasible + the buying rule below,
            # but guard against it explicitly rather than silently return a bad answer.
            raise InfeasibleRouteError(
                f"Ran out of fuel before reaching station at mile {s.distance:.1f}."
            )

        # Find the nearest acceptable target ahead: a station priced <= this
        # one, or the finish -- whichever comes first, within one tank range.
        target_distance: Optional[float] = None
        for j in range(i + 1, n):
            gap = stations[j].distance - pos
            if gap > tank_range + _EPS:
                break
            if stations[j].price <= s.price + _EPS:
                target_distance = stations[j].distance
                break
        if target_distance is None and (total_distance - pos) <= tank_range + _EPS:
            target_distance = total_distance

        if target_distance is not None:
            needed = target_distance - pos
            if fuel < needed - _EPS:
                gallons = (needed - fuel) / mpg
                purchases.append(Purchase(station=s, gallons=gallons, cost=gallons * s.price))
                fuel = needed
            # else: already have enough range to coast to the target, buy nothing
        else:
            # Best price currently reachable -- top off completely.
            if fuel < tank_range - _EPS:
                gallons = (tank_range - fuel) / mpg
                purchases.append(Purchase(station=s, gallons=gallons, cost=gallons * s.price))
                fuel = tank_range

    # Final check: can we coast from the last position to the finish?
    if fuel < (total_distance - pos) - _EPS:
        raise InfeasibleRouteError("Unable to reach the finish with the computed fuel plan.")

    total_cost = sum(p.cost for p in purchases)
    total_gallons_consumed = total_distance / mpg

    return FuelPlan(
        total_distance=total_distance,
        total_gallons_consumed=total_gallons_consumed,
        total_cost=total_cost,
        purchases=purchases,
    )
