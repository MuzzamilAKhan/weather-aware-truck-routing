from copy import deepcopy
from datetime import datetime, timezone

import httpx
import pytest

from django.core.cache import cache

from planner.services.weather import (
    EXPECTED_UNITS,
    OpenMeteoClient,
    WeatherError,
    coordinate_key,
    rain_inches,
    snow_inches,
    weather_at_eta,
)


@pytest.fixture(autouse=True)
def weather_settings(settings):
    """Use an isolated cache for deterministic tests."""

    settings.OPEN_METEO_BASE_URL = (
        "https://api.open-meteo.com/v1"
    )

    settings.CACHE_TIMEOUT_SECONDS = 900

    settings.CACHES = {
        "default": {
            "BACKEND": (
                "django.core.cache.backends.locmem."
                "LocMemCache"
            ),
            "LOCATION": "weather-service-tests",
            "OPTIONS": {
                "MAX_ENTRIES": 2000,
            },
        }
    }

    cache.clear()

    yield

    cache.clear()


def make_provider_forecast(
    latitude=41.88,
    longitude=-87.63,
):
    """Create a deterministic Open-Meteo response."""

    return {
        "latitude": latitude,
        "longitude": longitude,
        "utc_offset_seconds": 0,
        "timezone": "GMT",
        "hourly_units": {
            "time": "iso8601",
            **EXPECTED_UNITS,
        },
        "hourly": {
            "time": [
                "2026-12-13T16:00",
                "2026-12-13T17:00",
                "2026-12-13T18:00",
            ],
            "wind_speed_10m": [
                20.0, 40.0, 50.0,
            ],
            "wind_gusts_10m": [
                30.0, 45.0, 60.0,
            ],
            "rain": [
                0.0, 5.08, 12.7,
            ],
            "showers": [
                0.0, 1.27, 12.7,
            ],
            "snowfall": [
                0.0, 1.27, 2.54,
            ],
            "temperature_2m": [
                40.0, 50.0, 55.0,
            ],
            "weather_code": [
                0, 61, 71,
            ],
            "precipitation_probability": [
                0, 40, 80,
            ],
        },
    }


def make_normalized_forecast():
    """Create forecast data for ETA matching tests."""

    return {
        "hourly": {
            "2026-12-13T16:00:00Z": {
                "wind_speed_mph": 20.0,
                "wind_gust_mph": 30.0,
                "rain_in_per_hour": 0.0,
                "snow_in_per_hour": 0.0,
                "temperature_f": 40.0,
                "weather_code": 0,
                "precipitation_probability": 0,
            },
            "2026-12-13T17:00:00Z": {
                "wind_speed_mph": 40.0,
                "wind_gust_mph": 45.0,
                "rain_in_per_hour": 0.25,
                "snow_in_per_hour": 0.5,
                "temperature_f": 50.0,
                "weather_code": 61,
                "precipitation_probability": 40,
            },
        },
    }


def provider_handler(request):
    """Simulate single and multi-location responses."""

    params = request.url.params

    assert params["timezone"] == "GMT"
    assert params["wind_speed_unit"] == "mph"
    assert params["temperature_unit"] == "fahrenheit"
    assert params["precipitation_unit"] == "mm"

    assert set(
        params["hourly"].split(",")
    ) == set(EXPECTED_UNITS)

    latitudes = [
        float(value)
        for value in params["latitude"].split(",")
    ]

    longitudes = [
        float(value)
        for value in params["longitude"].split(",")
    ]

    assert len(latitudes) == len(longitudes)

    forecasts = [
        make_provider_forecast(lat, lon)
        for lat, lon in zip(
            latitudes,
            longitudes,
        )
    ]

    payload = (
        forecasts[0]
        if len(forecasts) == 1
        else forecasts
    )

    return httpx.Response(
        200,
        json=payload,
    )


@pytest.mark.parametrize(
    ("function", "arguments", "expected"),
    [
        (
            rain_inches,
            (12.7, 12.7),
            1.0,
        ),
        (
            snow_inches,
            (2.54,),
            1.0,
        ),
        (
            rain_inches,
            (None, 0),
            None,
        ),
        (
            snow_inches,
            (-1,),
            None,
        ),
        (
            snow_inches,
            (float("nan"),),
            None,
        ),
    ],
)
def test_weather_unit_conversions(
    function,
    arguments,
    expected,
):

    result = function(*arguments)

    if expected is None:
        assert result is None
    else:
        assert result == pytest.approx(expected)


def test_eta_weather_interpolation():

    forecast = make_normalized_forecast()

    result = weather_at_eta(
        forecast,
        "2026-12-13T16:30:00Z",
    )

    assert result["status"] == "available"

    assert result["wind_speed_mph"] == (
        pytest.approx(30.0)
    )

    assert result["temperature_f"] == (
        pytest.approx(45.0)
    )

    assert result["rain_in_per_hour"] == (
        pytest.approx(0.25)
    )

    assert result["snow_in_per_hour"] == (
        pytest.approx(0.5)
    )

    assert result["wind_gust_mph"] == 45.0

    assert result["forecast_hour"] == (
        "2026-12-13T17:00:00Z"
    )

    assert result["missing_fields"] == []


def test_exact_hour_and_timezone_conversion():

    forecast = make_normalized_forecast()

    result = weather_at_eta(
        forecast,
        "2026-12-13T12:00:00-05:00",
    )

    assert result["status"] == "available"

    assert result["eta"] == (
        "2026-12-13T17:00:00Z"
    )

    assert result["forecast_hour"] == (
        "2026-12-13T17:00:00Z"
    )

    assert result["wind_speed_mph"] == 40.0

    assert result["rain_in_per_hour"] == 0.25

    # Exact-hour matching must not require
    # the following forecast hour.


@pytest.mark.parametrize(
    ("hour", "field"),
    [
        (
            "2026-12-13T16:00:00Z",
            "wind_speed_mph",
        ),
        (
            "2026-12-13T17:00:00Z",
            "rain_in_per_hour",
        ),
        (
            "2026-12-13T17:00:00Z",
            "snow_in_per_hour",
        ),
    ],
)
def test_missing_required_weather(
    hour,
    field,
):

    forecast = make_normalized_forecast()

    forecast["hourly"][hour][field] = None

    result = weather_at_eta(
        forecast,
        "2026-12-13T16:30:00Z",
    )

    assert result["status"] == "unknown"

    assert result[field] is None

    assert field in result["missing_fields"]


def test_eta_outside_forecast_range():

    forecast = make_normalized_forecast()

    result = weather_at_eta(
        forecast,
        "2026-12-20T16:00:00Z",
    )

    assert result["status"] == "unknown"

    assert set(result["missing_fields"]) == {
        "wind_speed_mph",
        "rain_in_per_hour",
        "snow_in_per_hour",
    }


def test_batch_deduplication_and_cache():

    coordinates = [
        coordinate_key(
            40.0 + index * 0.01,
            -100.0,
        )
        for index in range(51)
    ]

    coordinates.extend(coordinates[:2])

    request_sizes = []

    def handler(request):

        count = len(
            request.url.params[
                "latitude"
            ].split(",")
        )

        request_sizes.append(count)

        return provider_handler(request)

    transport = httpx.MockTransport(handler)

    with httpx.Client(
        transport=transport,
    ) as client:

        provider = OpenMeteoClient(client)

        forecasts = provider.fetch_forecasts(
            coordinates
        )

        assert len(forecasts) == 51

        assert request_sizes == [50, 1]

        assert provider.stats == {
            "requested_locations": 53,
            "unique_locations": 51,
            "cache_hits": 0,
            "cache_misses": 51,
            "provider_requests": 2,
        }

        first = forecasts[coordinates[0]]

        assert first["latitude"] == (
            coordinates[0][0]
        )

        assert first["longitude"] == (
            coordinates[0][1]
        )

        hourly = first["hourly"][
            "2026-12-13T17:00:00Z"
        ]

        assert hourly["wind_speed_mph"] == 40

        assert hourly["rain_in_per_hour"] == (
            pytest.approx(0.25)
        )

        assert hourly["snow_in_per_hour"] == (
            pytest.approx(0.5)
        )

        # A second adapter instance should also
        # reuse the same Django process cache.

        second_provider = OpenMeteoClient(client)

        cached = second_provider.fetch_forecasts(
            coordinates
        )

        assert cached == forecasts

        assert (
            second_provider.stats["cache_hits"]
            == 51
        )

        assert (
            second_provider.stats["cache_misses"]
            == 0
        )

        assert (
            second_provider.stats["provider_requests"]
            == 0
        )

        assert request_sizes == [50, 1]


def test_partial_cache_hit():

    transport = httpx.MockTransport(
        provider_handler
    )

    first = (41.0, -87.0)
    second = (42.0, -88.0)

    with httpx.Client(
        transport=transport,
    ) as client:

        provider = OpenMeteoClient(client)

        provider.fetch_forecasts([first])

        result = provider.fetch_forecasts(
            [first, second]
        )

        assert len(result) == 2

        assert provider.stats["cache_hits"] == 1

        assert provider.stats["cache_misses"] == 1

        assert (
            provider.stats["provider_requests"]
            == 1
        )


def test_empty_coordinate_request():

    def handler(request):
        pytest.fail(
            "Empty request must not call provider"
        )

    transport = httpx.MockTransport(handler)

    with httpx.Client(
        transport=transport,
    ) as client:

        provider = OpenMeteoClient(client)

        assert provider.fetch_forecasts([]) == {}

        assert (
            provider.stats["provider_requests"]
            == 0
        )


@pytest.mark.parametrize(
    ("failure", "expected_code"),
    [
        (
            "invalid_unit",
            "invalid_forecast_data",
        ),
        (
            "invalid_array_length",
            "invalid_forecast_data",
        ),
        (
            "invalid_timezone",
            "invalid_forecast_data",
        ),
        (
            "location_count_mismatch",
            "invalid_weather_response",
        ),
    ],
)
def test_invalid_provider_response(
    failure,
    expected_code,
):

    payload = deepcopy(
        make_provider_forecast()
    )

    if failure == "invalid_unit":

        payload["hourly_units"][
            "wind_speed_10m"
        ] = "km/h"

    elif failure == "invalid_array_length":

        payload["hourly"]["rain"] = [0]

    elif failure == "invalid_timezone":

        payload["utc_offset_seconds"] = 3600

    elif failure == "location_count_mismatch":

        payload = []

    transport = httpx.MockTransport(
        lambda request: httpx.Response(
            200,
            json=payload,
        )
    )

    with httpx.Client(
        transport=transport,
    ) as client:

        provider = OpenMeteoClient(client)

        with pytest.raises(WeatherError) as error:

            provider.fetch_forecasts(
                [(41.88, -87.63)]
            )

    assert error.value.code == expected_code

    assert error.value.status_code == 502


@pytest.mark.parametrize(
    ("http_status", "expected_code", "app_status"),
    [
        (
            400,
            "weather_provider_error",
            502,
        ),
        (
            429,
            "weather_provider_rate_limited",
            503,
        ),
        (
            500,
            "weather_provider_error",
            502,
        ),
    ],
)
def test_weather_provider_http_errors(
    http_status,
    expected_code,
    app_status,
):

    transport = httpx.MockTransport(
        lambda request: httpx.Response(
            http_status,
            text="Provider internal error details",
        )
    )

    with httpx.Client(
        transport=transport,
    ) as client:

        provider = OpenMeteoClient(client)

        with pytest.raises(WeatherError) as error:

            provider.fetch_forecasts(
                [(41.88, -87.63)]
            )

    assert error.value.code == expected_code

    assert error.value.status_code == app_status

    assert "internal error details" not in str(
        error.value
    )


@pytest.mark.parametrize(
    ("exception_type", "expected_code", "app_status"),
    [
        (
            httpx.ReadTimeout,
            "weather_provider_timeout",
            504,
        ),
        (
            httpx.ConnectError,
            "weather_provider_unavailable",
            503,
        ),
    ],
)
def test_weather_network_errors(
    exception_type,
    expected_code,
    app_status,
):

    def handler(request):

        raise exception_type(
            "Simulated network failure",
            request=request,
        )

    transport = httpx.MockTransport(handler)

    with httpx.Client(
        transport=transport,
    ) as client:

        provider = OpenMeteoClient(client)

        with pytest.raises(WeatherError) as error:

            provider.fetch_forecasts(
                [(41.88, -87.63)]
            )

    assert error.value.code == expected_code

    assert error.value.status_code == app_status