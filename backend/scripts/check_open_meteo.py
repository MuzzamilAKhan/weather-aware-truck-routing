from datetime import datetime, timedelta, timezone
from math import isfinite
from time import perf_counter

import httpx

from django.conf import settings


HOURLY_VARIABLES = (
    "wind_speed_10m",
    "wind_gusts_10m",
    "rain",
    "showers",
    "snowfall",
    "temperature_2m",
    "weather_code",
    "precipitation_probability",
)


EXPECTED_UNITS = {
    "wind_speed_10m": "mp/h",
    "wind_gusts_10m": "mp/h",
    "rain": "mm",
    "showers": "mm",
    "snowfall": "cm",
    "temperature_2m": "°F",
    "weather_code": "wmo code",
    "precipitation_probability": "%",
}


# Real checkpoint coordinates from previous
# Chicago-to-Denver live route verification.

LOCATIONS = [
    {
        "name": "Chicago - Origin",
        "latitude": 41.88323,
        "longitude": -87.63240,
    },
    {
        "name": "Route 1 - Intermediate checkpoint",
        "latitude": 40.81904,
        "longitude": -96.79924,
    },
    {
        "name": "Denver - Destination",
        "latitude": 39.73845,
        "longitude": -104.98486,
    },
]


def parse_utc(value: str) -> datetime:
    timestamp = datetime.fromisoformat(value)

    if timestamp.tzinfo is None:
        timestamp = timestamp.replace(
            tzinfo=timezone.utc,
        )

    return timestamp.astimezone(timezone.utc)


def valid_number(value) -> bool:
    return (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and isfinite(value)
    )


def make_params(locations: list[dict]) -> dict:

    return {
        "latitude": ",".join(
            str(location["latitude"])
            for location in locations
        ),
        "longitude": ",".join(
            str(location["longitude"])
            for location in locations
        ),
        "hourly": ",".join(HOURLY_VARIABLES),
        "timezone": "GMT",
        "forecast_days": 4,
        "wind_speed_unit": "mph",
        "temperature_unit": "fahrenheit",
        "precipitation_unit": "mm",
    }


def validate_forecast(
    location: dict,
    payload: dict,
    start_hour: datetime,
) -> None:

    assert payload["utc_offset_seconds"] == 0, (
        "Unexpected forecast timezone"
    )

    hourly = payload["hourly"]
    units = payload["hourly_units"]

    timestamps = [
        parse_utc(value)
        for value in hourly["time"]
    ]

    count = len(timestamps)

    assert count > 0, "Empty hourly forecast"

    assert len(set(timestamps)) == count, (
        "Duplicate forecast timestamps"
    )

    for previous, current in zip(
        timestamps,
        timestamps[1:],
    ):
        assert current - previous == timedelta(
            hours=1,
        ), "Non-contiguous forecast timestamps"

    print("\n" + "-" * 65)

    print("Location:", location["name"])

    print(
        "Requested coordinates:",
        location["latitude"],
        location["longitude"],
    )

    print(
        "Weather grid coordinates:",
        payload["latitude"],
        payload["longitude"],
    )

    print(
        "Elevation:",
        payload.get("elevation"),
        "meters",
    )

    print("Timezone:", payload["timezone"])

    print("Hourly records:", count)

    print("Forecast starts:", timestamps[0])

    print("Forecast ends:", timestamps[-1])

    print("\nWeather variable validation:")

    for variable in HOURLY_VARIABLES:

        assert variable in hourly, (
            f"Missing variable: {variable}"
        )

        values = hourly[variable]

        assert len(values) == count, (
            f"Invalid array length: {variable}"
        )

        actual_unit = units.get(variable)
        expected_unit = EXPECTED_UNITS[variable]

        assert actual_unit == expected_unit, (
            f"Unexpected unit for {variable}: "
            f"{actual_unit!r}; "
            f"expected {expected_unit!r}"
        )

        missing = sum(
            not valid_number(value)
            for value in values
        )

        print(
            f"  {variable:<28}"
            f" Unit: {actual_unit:<10}"
            f" Records: {len(values):>3}"
            f" Missing: {missing}"
        )

    # Verify a continuous 49-frame timeline
    # from hour 0 through hour 48.

    required_hours = [
        start_hour + timedelta(hours=offset)
        for offset in range(49)
    ]

    timestamp_set = set(timestamps)

    assert all(
        value in timestamp_set
        for value in required_hours
    ), "Incomplete 48-hour forecast timeline"

    # Also require the next hour for interpolation.

    assert (
        start_hour + timedelta(hours=49)
        in timestamp_set
    ), "Missing interpolation boundary hour"

    print("\n48-hour timeline: PASSED")

    index = timestamps.index(start_hour)

    wind = hourly["wind_speed_10m"][index]
    gusts = hourly["wind_gusts_10m"][index]
    rain = hourly["rain"][index]
    showers = hourly["showers"][index]
    snowfall = hourly["snowfall"][index]

    print("\nSample hourly forecast:")

    print(
        "  Timestamp UTC:",
        timestamps[index].isoformat(),
    )

    print("  Wind speed (mph):", wind)

    print("  Wind gusts (mph):", gusts)

    print(
        "  Temperature (F):",
        hourly["temperature_2m"][index],
    )

    print(
        "  Weather code:",
        hourly["weather_code"][index],
    )

    if valid_number(rain) and valid_number(showers):

        rain_inches = (rain + showers) / 25.4

        print(
            "  Rain + showers (in/hr):",
            round(rain_inches, 4),
        )

    else:
        print("  Rain + showers: UNKNOWN")

    if valid_number(snowfall):

        snow_inches = snowfall / 2.54

        print(
            "  Snowfall (in/hr):",
            round(snow_inches, 4),
        )

    else:
        print("  Snowfall: UNKNOWN")

    print(
        "  Precipitation probability (%):",
        hourly["precipitation_probability"][index],
    )

    print("\nForecast structure validation: PASSED")


def main() -> int:

    base_url = settings.OPEN_METEO_BASE_URL.rstrip("/")

    url = f"{base_url}/forecast"

    start_hour = datetime.now(
        timezone.utc,
    ).replace(
        minute=0,
        second=0,
        microsecond=0,
    )

    print("=" * 65)

    print("WeatherRoute AI - Open-Meteo Smoke Test")

    print("=" * 65)

    print("Endpoint:", url)

    print("Forecast timeline starts:", start_hour)

    with httpx.Client(
        timeout=settings.EXTERNAL_API_TIMEOUT,
    ) as client:

        test_cases = [
            (
                "Single-location forecast",
                LOCATIONS[:1],
            ),
            (
                "Multi-location batch forecast",
                LOCATIONS,
            ),
        ]

        for title, locations in test_cases:

            print("\n" + "=" * 65)

            print(title)

            print("=" * 65)

            started = perf_counter()

            response = client.get(
                url,
                params=make_params(locations),
            )

            elapsed = perf_counter() - started

            print(
                "HTTP status:",
                response.status_code,
            )

            if response.status_code != 200:

                print("ERROR: Weather API request failed.")

                print(response.text[:1000])

                return 1

            payload = response.json()

            if isinstance(payload, dict):

                forecasts = [payload]

                print("Response type: object")

            elif isinstance(payload, list):

                forecasts = payload

                print("Response type: list")

            else:

                raise AssertionError(
                    "Unexpected response structure"
                )

            assert len(forecasts) == len(locations), (
                "Forecast location count mismatch"
            )

            print(
                "Requested locations:",
                len(locations),
            )

            print(
                "Returned forecasts:",
                len(forecasts),
            )

            for location, forecast in zip(
                locations,
                forecasts,
            ):

                validate_forecast(
                    location,
                    forecast,
                    start_hour,
                )

            print(
                "\nResponse size:",
                round(
                    len(response.content) / 1024,
                    2,
                ),
                "KiB",
            )

            print(
                "Response time:",
                round(elapsed, 2),
                "seconds",
            )

    print("\n" + "=" * 65)

    print("RESULT: Open-Meteo smoke test PASSED")

    print("=" * 65)

    return 0


if __name__ == "__main__":

    try:

        raise SystemExit(main())

    except httpx.TimeoutException:

        print("ERROR: Weather provider timed out.")

        raise SystemExit(1)

    except httpx.RequestError:

        print("ERROR: Weather provider connection failed.")

        raise SystemExit(1)

    except (AssertionError, KeyError, ValueError) as exc:

        print("ERROR: Forecast validation failed.")

        print(str(exc))

        raise SystemExit(1)