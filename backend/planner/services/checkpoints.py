from bisect import bisect_left, bisect_right
from datetime import datetime, timedelta, timezone
from itertools import accumulate
from math import asin, cos, radians, sin, sqrt

from .tomtom import METERS_PER_MILE

EARTH_RADIUS_METERS = 6371008.8

SUPPORTED_INTERVALS = {10, 25, 50}


class CheckpointError(ValueError):
    """Route geometry cannot be sampled reliably."""


def haversine_meters(
    first: list[float],
    second: list[float],
) -> float:
    """Calculate geographic distance between two coordinates."""

    lat1, lon1 = map(radians, first)
    lat2, lon2 = map(radians, second)

    delta_lat = lat2 - lat1
    delta_lon = lon2 - lon1

    value = sin(delta_lat / 2) ** 2 + cos(lat1) * cos(lat2) * sin(delta_lon / 2) ** 2

    value = max(0.0, min(1.0, value))

    return 2 * EARTH_RADIUS_METERS * asin(sqrt(value))


def cumulative_geometry_distances(
    geometry: list[list[float]],
) -> list[float]:
    """Calculate cumulative geometric distance in O(n)."""

    segment_distances = (
        haversine_meters(first, second)
        for first, second in zip(
            geometry,
            geometry[1:],
        )
    )

    return list(
        accumulate(
            segment_distances,
            initial=0.0,
        )
    )


def interpolate_coordinate(
    first: list[float],
    second: list[float],
    fraction: float,
) -> list[float]:
    """Interpolate coordinates within a geometry segment."""

    fraction = max(0.0, min(1.0, fraction))

    latitude = first[0] + (second[0] - first[0]) * fraction

    # Handle longitude wrapping near the antimeridian.
    delta_lon = ((second[1] - first[1] + 180) % 360) - 180

    longitude = ((first[1] + delta_lon * fraction + 180) % 360) - 180

    return [latitude, longitude]


def format_utc(timestamp: datetime) -> str:
    """Return a normalized UTC timestamp."""

    return (
        timestamp.astimezone(timezone.utc)
        .isoformat(timespec="seconds")
        .replace("+00:00", "Z")
    )


def sample_route(
    route: dict,
    interval_miles: int = 25,
) -> list[dict]:
    """
    Sample a normalized TomTom route at fixed distances.

    Provider progress anchors determine distance and time.
    Geometry distances determine positions between anchors.
    """

    if interval_miles not in SUPPORTED_INTERVALS:
        raise CheckpointError("Sampling interval must be 10, 25 or 50 miles.")

    geometry = route["geometry"]
    progress = route["progress"]

    total_meters = route["distance_meters"]
    total_seconds = route["duration_seconds"]

    if (
        len(geometry) < 2
        or len(progress) < 2
        or total_meters <= 0
        or total_seconds <= 0
    ):
        raise CheckpointError("Route does not contain sufficient progress data.")

    departure = datetime.fromisoformat(route["departure_time"])

    if departure.tzinfo is None:
        raise CheckpointError("Route departure must include timezone information.")

    cumulative = cumulative_geometry_distances(geometry)

    anchor_distances = [anchor["distance_meters"] for anchor in progress]

    # Positive provider distance must have corresponding
    # spatial geometry between progress anchors.
    for first, second in zip(
        progress,
        progress[1:],
    ):
        first_index = first["point_index"]
        second_index = second["point_index"]

        if (
            second["distance_meters"] > first["distance_meters"]
            and cumulative[second_index] <= cumulative[first_index]
        ):
            raise CheckpointError("Route contains inconsistent distance geometry.")

    # Generate checkpoint target distances.
    targets = [0.0]

    mile = interval_miles

    while mile * METERS_PER_MILE < total_meters:
        targets.append(mile * METERS_PER_MILE)
        mile += interval_miles

    targets.append(float(total_meters))

    checkpoints = []

    for index, target in enumerate(targets):

        if index == 0:

            coordinate = geometry[0]
            elapsed_seconds = 0

            geometry_index = 0
            geometry_fraction = 0.0

        elif index == len(targets) - 1:

            coordinate = geometry[-1]
            elapsed_seconds = total_seconds

            geometry_index = len(geometry) - 2
            geometry_fraction = 1.0

        else:

            # Find the provider progress interval.
            right = bisect_right(
                anchor_distances,
                target,
            )

            first = progress[right - 1]
            second = progress[right]

            route_span = second["distance_meters"] - first["distance_meters"]

            fraction = (target - first["distance_meters"]) / route_span

            # Interpolate cumulative travel time.
            elapsed_seconds = round(
                first["elapsed_seconds"]
                + fraction * (second["elapsed_seconds"] - first["elapsed_seconds"])
            )

            start_index = first["point_index"]
            end_index = second["point_index"]

            geometric_start = cumulative[start_index]
            geometric_end = cumulative[end_index]

            geometric_target = geometric_start + fraction * (
                geometric_end - geometric_start
            )

            # Locate the exact geometry segment.
            next_index = bisect_left(
                cumulative,
                geometric_target,
                lo=start_index + 1,
                hi=end_index + 1,
            )

            next_index = min(
                end_index,
                max(start_index + 1, next_index),
            )

            geometry_index = next_index - 1

            segment_length = cumulative[next_index] - cumulative[geometry_index]

            if segment_length > 0:

                geometry_fraction = (
                    geometric_target - cumulative[geometry_index]
                ) / segment_length

            else:

                geometry_fraction = 0.0

            geometry_fraction = max(
                0.0,
                min(1.0, geometry_fraction),
            )

            coordinate = interpolate_coordinate(
                geometry[geometry_index],
                geometry[next_index],
                geometry_fraction,
            )

        previous_distance = targets[index - 1] if index > 0 else 0.0

        eta = departure + timedelta(seconds=elapsed_seconds)

        checkpoints.append(
            {
                "id": (f"{route['id']}-cp-{index + 1}"),
                "index": index,
                "latitude": coordinate[0],
                "longitude": coordinate[1],
                "distance_meters": target,
                "distance_miles": round(
                    target / METERS_PER_MILE,
                    2,
                ),
                "distance_from_previous_meters": (target - previous_distance),
                "elapsed_seconds": elapsed_seconds,
                "eta": format_utc(eta),
                "geometry_index": geometry_index,
                "geometry_fraction": geometry_fraction,
                "is_origin": index == 0,
                "is_destination": (index == len(targets) - 1),
            }
        )

    return checkpoints
