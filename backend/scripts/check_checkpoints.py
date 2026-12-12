from datetime import datetime, timedelta, timezone
from math import ceil, isclose
from time import perf_counter

import httpx


METERS_PER_MILE = 1609.344

API_URL = "http://127.0.0.1:8000/api/v1/routes/"

SAMPLING_INTERVALS = (10, 25, 50)


def verify_route(route: dict, interval: int) -> None:
    """Validate checkpoint accuracy and route consistency."""

    checkpoints = route["checkpoints"]
    geometry = route["geometry"]

    expected_count = ceil(
        route["distance_meters"]
        / (interval * METERS_PER_MILE)
    ) + 1

    assert len(checkpoints) == expected_count, (
        "Unexpected checkpoint count"
    )

    assert route["checkpoint_count"] == expected_count

    first = checkpoints[0]
    last = checkpoints[-1]

    # Validate endpoint flags.

    assert first["is_origin"] is True
    assert first["is_destination"] is False

    assert last["is_origin"] is False
    assert last["is_destination"] is True

    # Validate endpoint distances.

    assert first["distance_meters"] == 0

    assert last["distance_meters"] == (
        route["distance_meters"]
    )

    # Validate endpoint coordinates.

    assert [
        first["latitude"],
        first["longitude"],
    ] == geometry[0]

    assert [
        last["latitude"],
        last["longitude"],
    ] == geometry[-1]

    # Validate cumulative travel times.

    assert first["elapsed_seconds"] == 0

    assert last["elapsed_seconds"] == (
        route["duration_seconds"]
    )

    departure = datetime.fromisoformat(
        route["departure_time"]
    )

    arrival = datetime.fromisoformat(
        route["arrival_time"]
    )

    assert datetime.fromisoformat(
        first["eta"]
    ) == departure

    assert datetime.fromisoformat(
        last["eta"]
    ) == arrival

    # Validate complete route distance accounting.

    segment_total = sum(
        cp["distance_from_previous_meters"]
        for cp in checkpoints
    )

    assert isclose(
        segment_total,
        route["distance_meters"],
        rel_tol=0,
        abs_tol=0.001,
    )

    # Validate every checkpoint.

    for index, cp in enumerate(checkpoints):

        assert cp["index"] == index

        assert -90 <= cp["latitude"] <= 90
        assert -180 <= cp["longitude"] <= 180

        assert (
            0 <= cp["geometry_index"]
            < len(geometry) - 1
        )

        assert (
            0 <= cp["geometry_fraction"] <= 1
        )

        expected_eta = departure + timedelta(
            seconds=cp["elapsed_seconds"]
        )

        assert datetime.fromisoformat(
            cp["eta"]
        ) == expected_eta

        if index == 0:
            continue

        previous = checkpoints[index - 1]

        assert (
            cp["distance_meters"]
            > previous["distance_meters"]
        )

        assert (
            cp["elapsed_seconds"]
            >= previous["elapsed_seconds"]
        )

        actual_segment = (
            cp["distance_meters"]
            - previous["distance_meters"]
        )

        assert isclose(
            cp["distance_from_previous_meters"],
            actual_segment,
            rel_tol=0,
            abs_tol=0.001,
        )

        assert (
            0 < actual_segment
            <= interval * METERS_PER_MILE + 0.001
        )

        if index < len(checkpoints) - 1:

            assert isclose(
                actual_segment,
                interval * METERS_PER_MILE,
                rel_tol=0,
                abs_tol=0.001,
            )

    # Print route verification summary.

    print("\n" + "-" * 65)

    print("Route ID:", route["id"])

    print(
        "Distance miles:",
        route["distance_miles"],
    )

    print(
        "Duration hours:",
        round(route["duration_seconds"] / 3600, 2),
    )

    print("Geometry points:", len(geometry))

    print(
        "Progress anchors:",
        len(route["progress"]),
    )

    print("Expected checkpoints:", expected_count)

    print("Actual checkpoints:", len(checkpoints))

    print("Origin ETA:", first["eta"])

    print("Destination ETA:", last["eta"])

    print(
        "Final segment miles:",
        round(
            last["distance_from_previous_meters"]
            / METERS_PER_MILE,
            2,
        ),
    )

    print("\nSample checkpoints:")

    selected_indexes = sorted(
        {
            0,
            1,
            len(checkpoints) // 2,
            len(checkpoints) - 1,
        }
    )

    for index in selected_indexes:

        cp = checkpoints[index]

        print(
            f"  {cp['distance_miles']:>8.2f} mi"
            f" | {cp['latitude']:.5f},"
            f" {cp['longitude']:.5f}"
            f" | {cp['eta']}"
        )

    print("\nValidation: PASSED")


def main() -> int:

    departure = (
        datetime.now(timezone.utc)
        + timedelta(hours=1)
    ).replace(microsecond=0).isoformat()

    results = []

    print("=" * 65)
    print("WeatherRoute AI - Live Checkpoint Verification")
    print("=" * 65)

    print("Origin: Chicago, Illinois, USA")
    print("Destination: Denver, Colorado, USA")
    print("Requested departure:", departure)

    with httpx.Client(timeout=60) as client:

        for interval in SAMPLING_INTERVALS:

            print("\n" + "=" * 65)

            print(
                f"Sampling interval: {interval} miles"
            )

            print("=" * 65)

            started = perf_counter()

            response = client.post(
                API_URL,
                json={
                    "origin": "Chicago, Illinois, USA",
                    "destination": "Denver, Colorado, USA",
                    "departure_time": departure,
                    "sampling_interval_miles": interval,
                },
            )

            response_seconds = (
                perf_counter() - started
            )

            print("HTTP status:", response.status_code)

            if response.status_code != 200:

                print("ERROR: Routing API request failed.")
                print(response.text[:1000])

                return 1

            result = response.json()

            routes = result["routes"]

            assert 1 <= len(routes) <= 3

            assert result["route_count"] == len(routes)

            assert (
                result["sampling_interval_miles"]
                == interval
            )

            print("Routes returned:", len(routes))

            print(
                "Total checkpoints:",
                result["total_checkpoints"],
            )

            for route in routes:

                verify_route(
                    route,
                    interval,
                )

            total_checkpoints = sum(
                route["checkpoint_count"]
                for route in routes
            )

            assert (
                result["total_checkpoints"]
                == total_checkpoints
            )

            response_size = round(
                len(response.content) / 1024,
                2,
            )

            print("\nWarnings:", result["warnings"])

            print(
                "Response size:",
                response_size,
                "KiB",
            )

            print(
                "API response time:",
                round(response_seconds, 2),
                "seconds",
            )

            results.append(
                {
                    "interval": interval,
                    "routes": len(routes),
                    "checkpoints": total_checkpoints,
                    "size": response_size,
                    "seconds": response_seconds,
                }
            )

    print("\n" + "=" * 65)
    print("FINAL VERIFICATION SUMMARY")
    print("=" * 65)

    for result in results:

        print(
            f"{result['interval']:>2} miles"
            f" | Routes: {result['routes']}"
            f" | Checkpoints: {result['checkpoints']}"
            f" | Size: {result['size']} KiB"
            f" | Time: {result['seconds']:.2f}s"
            f" | PASSED"
        )

    print("\nRESULT: All checkpoint intervals PASSED")
    print("=" * 65)

    return 0


if __name__ == "__main__":

    try:
        raise SystemExit(main())

    except AssertionError as exc:
        print("\nERROR: Checkpoint validation failed.")
        print(str(exc))
        raise

    except httpx.RequestError as exc:
        print("\nERROR: API connection failed.")
        print(type(exc).__name__)
        raise SystemExit(1)