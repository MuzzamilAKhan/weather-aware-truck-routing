from datetime import datetime, timedelta, timezone
from time import perf_counter

import httpx

from django.conf import settings
from django.core.cache import cache

from planner.services.weather import (
    OpenMeteoClient,
    WeatherError,
    coordinate_key,
    weather_at_eta,
)


def main() -> int:

    departure = (
        datetime.now(timezone.utc)
        + timedelta(hours=1)
    ).replace(microsecond=0).isoformat()

    print("=" * 65)
    print("WeatherRoute AI - Weather Service Verification")
    print("=" * 65)

    response = httpx.post(
        "http://127.0.0.1:8000/api/v1/routes/",
        json={
            "origin": "Chicago, Illinois, USA",
            "destination": "Denver, Colorado, USA",
            "departure_time": departure,
            "sampling_interval_miles": 25,
        },
        timeout=60,
    )

    print(
        "Routing API status:",
        response.status_code,
    )

    if response.status_code != 200:

        print(response.text[:1000])

        return 1

    routes = response.json()["routes"]

    checkpoints = [
        checkpoint
        for route in routes
        for checkpoint in route["checkpoints"]
    ]

    unique = {}

    for checkpoint in checkpoints:

        coordinate = coordinate_key(
            checkpoint["latitude"],
            checkpoint["longitude"],
        )

        unique.setdefault(
            coordinate,
            checkpoint,
        )

    # 51 unique coordinates require two HTTP batches:
    # one batch of 50 and one batch of 1.

    selected = list(unique.items())[:51]

    assert len(selected) == 51, (
        "Insufficient checkpoints for batch verification"
    )

    coordinates = [
        coordinate
        for coordinate, _ in selected
    ]

    # Add two intentional duplicate coordinates.

    coordinates.extend(
        coordinates[:2]
    )

    print(
        "Requested weather locations:",
        len(coordinates),
    )

    # Local verification only: clear existing
    # development cache before measuring cold requests.

    cache.clear()

    with httpx.Client(
        timeout=settings.EXTERNAL_API_TIMEOUT,
    ) as client:

        provider = OpenMeteoClient(client)

        print("\n[1] Cold-cache weather request")

        start = perf_counter()

        forecasts = provider.fetch_forecasts(
            coordinates
        )

        cold_seconds = perf_counter() - start

        print("Stats:", provider.stats)
        print("Forecasts:", len(forecasts))
        print("Elapsed:", round(cold_seconds, 3))

        assert len(forecasts) == 51

        assert (
            provider.stats["requested_locations"]
            == 53
        )

        assert (
            provider.stats["unique_locations"]
            == 51
        )

        assert (
            provider.stats["provider_requests"]
            == 2
        )

        assert provider.stats["cache_hits"] == 0

        assert provider.stats["cache_misses"] == 51

        print("Batching: PASSED")
        print("Deduplication: PASSED")

        print("\n[2] ETA-based weather matching")

        available = 0
        unknown = 0

        for index, (
            coordinate,
            checkpoint,
        ) in enumerate(selected):

            forecast = forecasts[coordinate]

            weather = weather_at_eta(
                forecast,
                checkpoint["eta"],
            )

            if weather["status"] == "available":

                available += 1

            else:

                unknown += 1

            if index < 5:

                print(
                    "\nCheckpoint:",
                    checkpoint["id"],
                )

                print("ETA:", checkpoint["eta"])

                print(
                    "Forecast hour:",
                    weather["forecast_hour"],
                )

                print(
                    "Wind mph:",
                    weather["wind_speed_mph"],
                )

                print(
                    "Gust mph:",
                    weather["wind_gust_mph"],
                )

                print(
                    "Rain in/hr:",
                    weather["rain_in_per_hour"],
                )

                print(
                    "Snow in/hr:",
                    weather["snow_in_per_hour"],
                )

                print(
                    "Weather status:",
                    weather["status"],
                )

        print("\nAvailable forecasts:", available)
        print("Unknown forecasts:", unknown)

        assert available + unknown == 51

        print("\n[3] Warm-cache weather request")

        start = perf_counter()

        cached_forecasts = (
            provider.fetch_forecasts(coordinates)
        )

        warm_seconds = perf_counter() - start

        print("Stats:", provider.stats)

        print(
            "Elapsed:",
            round(warm_seconds, 3),
        )

        assert provider.stats["cache_hits"] == 51

        assert provider.stats["cache_misses"] == 0

        assert provider.stats["provider_requests"] == 0

        assert cached_forecasts == forecasts

        print("Weather cache: PASSED")

        print("\n" + "=" * 65)

        print("FINAL WEATHER VERIFICATION")

        print("=" * 65)

        print("Requested locations: 53")
        print("Unique locations: 51")
        print("Cold-cache HTTP requests: 2")
        print("Warm-cache HTTP requests: 0")
        print("Available ETA forecasts:", available)
        print("Unknown ETA forecasts:", unknown)

        print(
            "Cold-cache time:",
            round(cold_seconds, 3),
            "seconds",
        )

        print(
            "Warm-cache time:",
            round(warm_seconds, 3),
            "seconds",
        )

        if unknown:
            print(
                "WARNING: Some checkpoint weather "
                "forecasts are incomplete."
            )

        if available == 0:
            print("ERROR: No usable ETA forecasts.")
            return 1

        print(
            "RESULT: Weather service verification PASSED"
        )

    return 0


if __name__ == "__main__":

    try:

        raise SystemExit(main())

    except (WeatherError, httpx.RequestError) as exc:

        print("Weather verification failed:", str(exc))

        raise SystemExit(1)