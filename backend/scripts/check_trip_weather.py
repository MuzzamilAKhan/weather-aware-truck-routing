from datetime import datetime, timedelta, timezone
from time import perf_counter

import httpx

API_URL = "http://127.0.0.1:8000/api/v1/routes/"

FIELDS = (
    "wind_speed_mph",
    "wind_gust_mph",
    "rain_in_per_hour",
    "snow_in_per_hour",
    "temperature_f",
    "weather_code",
    "precipitation_probability",
)


def main():

    departure = (
        (datetime.now(timezone.utc) + timedelta(hours=1))
        .replace(microsecond=0)
        .isoformat()
    )

    payload = {
        "origin": "Chicago, Illinois, USA",
        "destination": "Denver, Colorado, USA",
        "departure_time": departure,
        "sampling_interval_miles": 25,
        "include_weather": True,
    }

    print("=" * 65)
    print("WeatherRoute AI - Integrated Trip Weather Verification")
    print("=" * 65)

    started = perf_counter()

    response = httpx.post(
        API_URL,
        json=payload,
        timeout=120,
    )

    elapsed = perf_counter() - started

    print("HTTP status:", response.status_code)

    if response.status_code != 200:

        print(response.text[:1000])

        return 1

    result = response.json()

    assert result["weather_included"] is True

    routes = result["routes"]

    assert 1 <= len(routes) <= 3

    assert result["route_count"] == len(routes)

    print("Routes:", len(routes))

    print(
        "Total checkpoints:",
        result["total_checkpoints"],
    )

    total_available = 0
    total_unknown = 0

    for route in routes:

        summary = route["weather_summary"]

        checkpoints = route["checkpoints"]

        print("\n" + "-" * 65)

        print("Route:", route["id"])

        print(
            "Distance miles:",
            route["distance_miles"],
        )

        print(
            "Checkpoints:",
            route["checkpoint_count"],
        )

        print("Weather summary:", summary)

        available = 0
        unknown = 0

        for checkpoint in checkpoints:

            weather = checkpoint["weather"]

            assert weather["eta"] == checkpoint["eta"]

            if weather["status"] == "available":

                available += 1

                for field in (
                    "wind_speed_mph",
                    "rain_in_per_hour",
                    "snow_in_per_hour",
                ):

                    assert weather[field] is not None

                    assert weather[field] >= 0

            else:

                assert weather["status"] == "unknown"

                assert weather["missing_fields"]

                unknown += 1

        assert available == summary["available_checkpoints"]

        assert unknown == summary["unknown_checkpoints"]

        assert available + unknown == len(checkpoints)

        total_available += available

        total_unknown += unknown

        print("\nSample checkpoint weather:")

        for index in sorted(
            {
                0,
                len(checkpoints) // 2,
                len(checkpoints) - 1,
            }
        ):

            checkpoint = checkpoints[index]
            weather = checkpoint["weather"]

            print(
                f"  {checkpoint['distance_miles']} miles"
                f" | ETA: {checkpoint['eta']}"
                f" | Wind: {weather['wind_speed_mph']}"
                f" | Rain: {weather['rain_in_per_hour']}"
                f" | Snow: {weather['snow_in_per_hour']}"
                f" | Status: {weather['status']}"
            )

        print("Route weather validation: PASSED")

    metadata = result["weather_metadata"]

    timeline = result["weather_timeline"]

    assert total_available == metadata["available_checkpoints"]

    assert total_unknown == metadata["unknown_checkpoints"]

    assert total_available + total_unknown == result["total_checkpoints"]

    assert timeline["frame_count"] == 49

    assert len(timeline["timestamps"]) == 49

    assert timeline["point_count"] == len(timeline["points"])

    assert timeline["point_count"] == metadata["unique_locations"]

    timestamps = [datetime.fromisoformat(value) for value in timeline["timestamps"]]

    assert timestamps[-1] - timestamps[0] == (timedelta(hours=48))

    for first, second in zip(
        timestamps,
        timestamps[1:],
    ):

        assert second - first == timedelta(hours=1)

    missing_timeline_values = 0

    for point in timeline["points"]:

        assert point["route_ids"]

        for field in FIELDS:

            assert len(point[field]) == 49

            if field in (
                "wind_speed_mph",
                "rain_in_per_hour",
                "snow_in_per_hour",
            ):

                missing_timeline_values += sum(value is None for value in point[field])

    print("\n" + "=" * 65)

    print("WEATHER PROVIDER STATISTICS")

    print("=" * 65)

    for key, value in metadata.items():

        print(f"{key}: {value}")

    print("\n48-HOUR TIMELINE")

    print("Start:", timeline["start_time"])

    print("End:", timeline["end_time"])

    print("Frames:", timeline["frame_count"])

    print("Corridor points:", timeline["point_count"])

    print(
        "Location-hour combinations:",
        timeline["point_count"] * timeline["frame_count"],
    )

    print(
        "Missing required timeline values:",
        missing_timeline_values,
    )

    print("Timeline validation: PASSED")

    print("\nWarnings:", result["warnings"])

    print(
        "Response size:",
        round(len(response.content) / 1024, 2),
        "KiB",
    )

    print(
        "Total API response time:",
        round(elapsed, 2),
        "seconds",
    )

    if total_available == 0:

        print("ERROR: No usable checkpoint weather.")

        return 1

    if total_unknown or missing_timeline_values:

        print("WARNING: Some weather data is unavailable.")

    print("\nRESULT: Integrated trip weather " "verification PASSED")

    return 0


if __name__ == "__main__":

    try:

        raise SystemExit(main())

    except httpx.RequestError as exc:

        print("API request failed:", type(exc).__name__)

        raise SystemExit(1)
