from datetime import timedelta

from .weather import (
    OpenMeteoClient,
    coordinate_key,
    format_utc,
    parse_utc,
    utc_now,
    weather_at_eta,
)


TIMELINE_HOURS = 48

TIMELINE_FIELDS = (
    "wind_speed_mph",
    "wind_gust_mph",
    "rain_in_per_hour",
    "snow_in_per_hour",
    "temperature_f",
    "weather_code",
    "precipitation_probability",
)


def enrich_routes_with_weather(
    result: dict,
    provider: OpenMeteoClient,
    *,
    now=None,
) -> dict:
    """
    Enrich route checkpoints with ETA-specific weather
    and prepare a shared 48-hour corridor timeline.
    """

    reference_time = (
        parse_utc(now)
        if now is not None
        else utc_now()
    )

    timeline_start = reference_time.replace(
        minute=0,
        second=0,
        microsecond=0,
    )

    timeline_hours = [
        format_utc(
            timeline_start + timedelta(hours=offset)
        )
        for offset in range(TIMELINE_HOURS + 1)
    ]

    coordinates = []
    coordinate_routes = {}

    # Collect checkpoint locations across all routes.

    for route in result["routes"]:

        for checkpoint in route["checkpoints"]:

            coordinate = coordinate_key(
                checkpoint["latitude"],
                checkpoint["longitude"],
            )

            coordinates.append(coordinate)

            coordinate_routes.setdefault(
                coordinate,
                set(),
            ).add(route["id"])

    # Fetch forecasts once for all routes.
    # The provider handles batching and deduplication.

    forecasts = provider.fetch_forecasts(
        coordinates
    )

    total_available = 0
    total_unknown = 0

    # Attach ETA-specific weather to each checkpoint.

    for route in result["routes"]:

        available = 0
        unknown = 0

        for checkpoint in route["checkpoints"]:

            coordinate = coordinate_key(
                checkpoint["latitude"],
                checkpoint["longitude"],
            )

            forecast = forecasts.get(
                coordinate,
                {"hourly": {}},
            )

            weather = weather_at_eta(
                forecast,
                checkpoint["eta"],
            )

            checkpoint["weather"] = weather

            if weather["status"] == "available":
                available += 1
            else:
                unknown += 1

        checkpoint_count = len(
            route["checkpoints"]
        )

        route["weather_summary"] = {
            "total_checkpoints": checkpoint_count,
            "available_checkpoints": available,
            "unknown_checkpoints": unknown,
            "coverage_percent": (
                round(
                    available / checkpoint_count * 100,
                    2,
                )
                if checkpoint_count
                else 0
            ),
            "complete": (
                checkpoint_count > 0
                and unknown == 0
            ),
        }

        total_available += available
        total_unknown += unknown

    # Prepare compact hourly series for the heatmap.
    # No additional external weather calls are required.

    timeline_points = []

    for index, coordinate in enumerate(
        coordinate_routes,
        start=1,
    ):

        forecast = forecasts.get(
            coordinate,
            {"hourly": {}},
        )

        hourly = forecast["hourly"]

        series = {
            field: [
                hourly.get(hour, {}).get(field)
                for hour in timeline_hours
            ]
            for field in TIMELINE_FIELDS
        }

        timeline_points.append(
            {
                "id": f"weather-point-{index}",
                "latitude": coordinate[0],
                "longitude": coordinate[1],
                "route_ids": sorted(
                    coordinate_routes[coordinate]
                ),
                **series,
            }
        )

    result["weather_metadata"] = {
        "source": "Open-Meteo",
        "generated_at": format_utc(reference_time),
        "available_checkpoints": total_available,
        "unknown_checkpoints": total_unknown,
        "complete": (
            total_available > 0
            and total_unknown == 0
        ),
        **provider.stats,
    }

    result["weather_timeline"] = {
        "start_time": timeline_hours[0],
        "end_time": timeline_hours[-1],
        "timezone": "UTC",
        "step_hours": 1,
        "duration_hours": TIMELINE_HOURS,
        "frame_count": len(timeline_hours),
        "timestamps": timeline_hours,
        "point_count": len(timeline_points),
        "points": timeline_points,
    }

    if total_unknown:

        result.setdefault("warnings", []).append(
            f"Weather forecasts are incomplete for "
            f"{total_unknown} checkpoints. "
            "Affected routes require caution."
        )

    return result