from datetime import datetime, timedelta, timezone
from unittest.mock import patch

import pytest

from django.core.cache import cache
from django.test import override_settings
from django.urls import reverse

from rest_framework.test import APIClient

from planner.services.checkpoints import sample_route
from planner.services.tomtom import METERS_PER_MILE

from planner.services.weather import (
    WeatherError,
    format_utc,
)

from planner.services.trip_weather import (
    enrich_routes_with_weather,
    TIMELINE_FIELDS,
)

REFERENCE_TIME = datetime(
    2026,
    12,
    13,
    8,
    0,
    tzinfo=timezone.utc,
)


def make_route(route_id="route-1"):

    meters = 112 * METERS_PER_MILE

    route = {
        "id": route_id,
        "distance_meters": meters,
        "distance_miles": 112,
        "duration_seconds": 7200,
        "departure_time": format_utc(REFERENCE_TIME),
        "arrival_time": format_utc(REFERENCE_TIME + timedelta(hours=2)),
        "geometry": [
            [0.0, 0.0],
            [0.0, 1.0],
            [0.0, 3.0],
        ],
        "progress": [
            {
                "point_index": 0,
                "distance_meters": 0,
                "elapsed_seconds": 0,
            },
            {
                "point_index": 2,
                "distance_meters": meters,
                "elapsed_seconds": 7200,
            },
        ],
    }

    return route


def make_result(route_count=1):

    routes = []

    for index in range(route_count):

        route = make_route(f"route-{index + 1}")

        route["checkpoints"] = sample_route(
            route,
            25,
        )

        route["checkpoint_count"] = len(route["checkpoints"])

        routes.append(route)

    return {
        "route_count": route_count,
        "routes": routes,
        "warnings": [],
    }


class FakeWeatherProvider:

    def __init__(self, missing=False):

        self.missing = missing
        self.calls = 0
        self.stats = {}

    def fetch_forecasts(self, coordinates):

        self.calls += 1

        unique = list(dict.fromkeys(coordinates))

        self.stats = {
            "requested_locations": len(coordinates),
            "unique_locations": len(unique),
            "cache_hits": 0,
            "cache_misses": len(unique),
            "provider_requests": 1,
        }

        hourly = {}

        for offset in range(49):

            timestamp = format_utc(REFERENCE_TIME + timedelta(hours=offset))

            hourly[timestamp] = {
                "wind_speed_mph": (None if self.missing else 20.0 + offset),
                "wind_gust_mph": 30.0,
                "rain_in_per_hour": 0.1,
                "snow_in_per_hour": 0.0,
                "temperature_f": 45.0,
                "weather_code": 61,
                "precipitation_probability": 20,
            }

        return {
            coordinate: {
                "hourly": hourly,
            }
            for coordinate in unique
        }


def test_trip_weather_enrichment():

    provider = FakeWeatherProvider()

    result = enrich_routes_with_weather(
        make_result(),
        provider,
        now=REFERENCE_TIME,
    )

    route = result["routes"][0]

    assert provider.calls == 1

    assert len(route["checkpoints"]) == 6

    assert route["weather_summary"] == {
        "total_checkpoints": 6,
        "available_checkpoints": 6,
        "unknown_checkpoints": 0,
        "coverage_percent": 100.0,
        "complete": True,
    }

    assert result["weather_metadata"]["complete"] is True

    for checkpoint in route["checkpoints"]:

        assert checkpoint["weather"]["status"] == "available"

        assert checkpoint["weather"]["eta"] == checkpoint["eta"]

    assert route["checkpoints"][0]["weather"]["wind_speed_mph"] == 20.0

    assert route["checkpoints"][-1]["weather"]["wind_speed_mph"] == 22.0


def test_timeline_has_49_frames():

    result = enrich_routes_with_weather(
        make_result(),
        FakeWeatherProvider(),
        now=REFERENCE_TIME,
    )

    timeline = result["weather_timeline"]

    assert timeline["duration_hours"] == 48

    assert timeline["frame_count"] == 49

    assert len(timeline["timestamps"]) == 49

    assert timeline["start_time"] == ("2026-12-13T08:00:00Z")

    assert timeline["end_time"] == ("2026-12-15T08:00:00Z")

    assert timeline["point_count"] == 6

    for point in timeline["points"]:

        for field in TIMELINE_FIELDS:

            assert len(point[field]) == 49

        assert point["wind_speed_mph"][0] == 20

        assert point["wind_speed_mph"][48] == 68


def test_shared_corridor_coordinates():

    provider = FakeWeatherProvider()

    result = enrich_routes_with_weather(
        make_result(route_count=2),
        provider,
        now=REFERENCE_TIME,
    )

    metadata = result["weather_metadata"]
    timeline = result["weather_timeline"]

    assert provider.calls == 1

    assert metadata["requested_locations"] == 12

    assert metadata["unique_locations"] == 6

    assert timeline["point_count"] == 6

    for point in timeline["points"]:

        assert point["route_ids"] == [
            "route-1",
            "route-2",
        ]


def test_missing_weather_is_not_zero():

    result = enrich_routes_with_weather(
        make_result(),
        FakeWeatherProvider(missing=True),
        now=REFERENCE_TIME,
    )

    route = result["routes"][0]

    assert route["weather_summary"]["complete"] is False

    assert route["weather_summary"]["unknown_checkpoints"] == 6

    assert route["weather_summary"]["coverage_percent"] == 0

    assert result["warnings"]

    for checkpoint in route["checkpoints"]:

        assert checkpoint["weather"]["status"] == "unknown"

        assert checkpoint["weather"]["wind_speed_mph"] is None


@pytest.fixture
def api_client():

    cache.clear()

    return APIClient()


def valid_request(include_weather=False):

    return {
        "origin": "Chicago",
        "destination": "Denver",
        "departure_time": (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat(),
        "sampling_interval_miles": 25,
        "include_weather": include_weather,
    }


@override_settings(ALLOWED_HOSTS=["testserver"])
def test_routes_without_weather(api_client):

    with (
        patch(
            "planner.views.plan_routes",
            return_value={
                "route_count": 1,
                "routes": [make_route()],
                "warnings": [],
            },
        ),
        patch("planner.views.OpenMeteoClient") as weather_provider,
    ):

        response = api_client.post(
            reverse("planner:routes"),
            valid_request(False),
            format="json",
        )

    assert response.status_code == 200

    result = response.json()

    assert result["weather_included"] is False

    assert "weather_timeline" not in result

    weather_provider.assert_not_called()


@override_settings(ALLOWED_HOSTS=["testserver"])
def test_routes_with_weather(api_client):

    with (
        patch(
            "planner.views.plan_routes",
            return_value={
                "route_count": 1,
                "routes": [make_route()],
                "warnings": [],
            },
        ),
        patch(
            "planner.views.OpenMeteoClient",
            return_value=FakeWeatherProvider(),
        ),
        patch(
            "planner.services.trip_weather.utc_now",
            return_value=REFERENCE_TIME,
        ),
    ):

        response = api_client.post(
            reverse("planner:routes"),
            valid_request(True),
            format="json",
        )

    assert response.status_code == 200

    result = response.json()

    assert result["weather_included"] is True

    assert result["weather_metadata"]["available_checkpoints"] == 6

    assert result["weather_timeline"]["frame_count"] == 49

    assert result["routes"][0]["checkpoints"][0]["weather"]["status"] == "available"


@override_settings(ALLOWED_HOSTS=["testserver"])
def test_weather_provider_failure(api_client):

    provider = FakeWeatherProvider()

    with (
        patch(
            "planner.views.plan_routes",
            return_value={
                "route_count": 1,
                "routes": [make_route()],
                "warnings": [],
            },
        ),
        patch(
            "planner.views.OpenMeteoClient",
            return_value=provider,
        ),
        patch.object(
            provider,
            "fetch_forecasts",
            side_effect=WeatherError(
                "Weather provider timed out.",
                "weather_provider_timeout",
                504,
            ),
        ),
    ):

        response = api_client.post(
            reverse("planner:routes"),
            valid_request(True),
            format="json",
        )

    assert response.status_code == 504

    assert response.json()["error"]["code"] == ("weather_provider_timeout")


@override_settings(ALLOWED_HOSTS=["testserver"])
def test_invalid_weather_flag(api_client):

    payload = valid_request()

    payload["include_weather"] = "invalid"

    with patch("planner.views.plan_routes") as planner:

        response = api_client.post(
            reverse("planner:routes"),
            payload,
            format="json",
        )

    assert response.status_code == 400

    assert "include_weather" in response.json()

    planner.assert_not_called()
