from datetime import datetime, timedelta, timezone
from unittest.mock import patch

import httpx
import pytest

from django.core.cache import cache
from django.test import override_settings
from django.urls import reverse

from rest_framework.test import APIClient

from planner.services.tomtom import (
    RoutingError,
    TomTomClient,
)


pytestmark = pytest.mark.usefixtures("settings")


def sample_route():
    return {
        "summary": {
            "lengthInMeters": 160934,
            "travelTimeInSeconds": 7200,
            "departureTime": "2026-12-12T08:00:00-06:00",
            "arrivalTime": "2026-12-12T10:00:00-06:00",
        },
        "legs": [
            {
                "points": [
                    {
                        "latitude": 41.0,
                        "longitude": -87.0,
                    },
                    {
                        "latitude": 40.5,
                        "longitude": -88.0,
                    },
                    {
                        "latitude": 40.0,
                        "longitude": -89.0,
                    },
                ]
            }
        ],
        "progress": [
            {
                "pointIndex": 0,
                "distanceInMeters": 0,
                "travelTimeInSeconds": 0,
            },
            {
                "pointIndex": 2,
                "distanceInMeters": 160934,
                "travelTimeInSeconds": 7200,
            },
        ],
    }


@pytest.fixture
def configured_provider(settings):
    settings.TOMTOM_API_KEY = "test-key"
    settings.TOMTOM_BASE_URL = "https://api.tomtom.com"


@pytest.fixture
def departure():
    return datetime.now(timezone.utc) + timedelta(hours=1)


@pytest.fixture
def locations():
    return (
        {
            "latitude": 41.0,
            "longitude": -87.0,
        },
        {
            "latitude": 40.0,
            "longitude": -89.0,
        },
    )


def test_geocoding(configured_provider):

    def handler(request):
        assert request.url.params["key"] == "test-key"

        return httpx.Response(
            200,
            json={
                "results": [
                    {
                        "position": {
                            "lat": 41.88,
                            "lon": -87.63,
                        },
                        "address": {
                            "freeformAddress": "Chicago, IL",
                        },
                    }
                ]
            },
        )

    with httpx.Client(
        transport=httpx.MockTransport(handler)
    ) as client:

        result = TomTomClient(client).geocode("Chicago")

    assert result["address"] == "Chicago, IL"
    assert result["latitude"] == 41.88
    assert result["longitude"] == -87.63


def test_geocoding_not_found(configured_provider):

    transport = httpx.MockTransport(
        lambda request: httpx.Response(
            200,
            json={"results": []},
        )
    )

    with httpx.Client(transport=transport) as client:
        with pytest.raises(RoutingError) as error:
            TomTomClient(client).geocode("Unknown location")

    assert error.value.code == "location_not_found"
    assert error.value.status_code == 422


def test_truck_routing(
    configured_provider,
    departure,
    locations,
):
    def handler(request):

        params = request.url.params

        assert params["travelMode"] == "truck"
        assert params["vehicleCommercial"] == "true"
        assert params["maxAlternatives"] == "2"

        assert set(
            params.get_list("extendedRouteRepresentation")
        ) == {"distance", "travelTime"}

        return httpx.Response(
            200,
            json={"routes": [sample_route()]},
        )

    with httpx.Client(
        transport=httpx.MockTransport(handler)
    ) as client:

        routes = TomTomClient(client).calculate_routes(
            *locations,
            departure,
        )

    assert len(routes) == 1

    route = routes[0]

    assert route["distance_miles"] == 100.0
    assert route["duration_seconds"] == 7200
    assert route["departure_time"] == "2026-12-12T14:00:00Z"
    assert route["arrival_time"] == "2026-12-12T16:00:00Z"
    assert len(route["geometry"]) == 3
    assert route["progress"][-1]["point_index"] == 2


def test_duplicate_routes_removed(
    configured_provider,
    departure,
    locations,
):
    transport = httpx.MockTransport(
        lambda request: httpx.Response(
            200,
            json={
                "routes": [
                    sample_route(),
                    sample_route(),
                ]
            },
        )
    )

    with httpx.Client(transport=transport) as client:

        routes = TomTomClient(client).calculate_routes(
            *locations,
            departure,
        )

    assert len(routes) == 1


def test_invalid_route_progress(
    configured_provider,
    departure,
    locations,
):
    route = sample_route()

    route["progress"][-1]["pointIndex"] = 99

    transport = httpx.MockTransport(
        lambda request: httpx.Response(
            200,
            json={"routes": [route]},
        )
    )

    with httpx.Client(transport=transport) as client:

        with pytest.raises(RoutingError) as error:

            TomTomClient(client).calculate_routes(
                *locations,
                departure,
            )

    assert error.value.code == "invalid_route_response"


@pytest.mark.parametrize(
    ("http_status", "error_code"),
    [
        (401, "provider_error"),
        (403, "provider_error"),
        (429, "provider_rate_limited"),
        (500, "provider_error"),
    ],
)
def test_provider_http_errors(
    configured_provider,
    http_status,
    error_code,
):
    transport = httpx.MockTransport(
        lambda request: httpx.Response(
            http_status,
            text="Sensitive provider error details",
        )
    )

    with httpx.Client(transport=transport) as client:

        with pytest.raises(RoutingError) as error:
            TomTomClient(client).geocode("Chicago")

    assert error.value.code == error_code
    assert "test-key" not in str(error.value)
    assert "Sensitive" not in str(error.value)


def test_provider_timeout(configured_provider):

    def handler(request):
        raise httpx.ReadTimeout(
            "Timed out",
            request=request,
        )

    with httpx.Client(
        transport=httpx.MockTransport(handler)
    ) as client:

        with pytest.raises(RoutingError) as error:
            TomTomClient(client).geocode("Chicago")

    assert error.value.status_code == 504


@pytest.fixture
def api_client():
    cache.clear()
    return APIClient()


def valid_request():
    return {
        "origin": "Chicago, Illinois, USA",
        "destination": "Denver, Colorado, USA",
        "departure_time": (
            datetime.now(timezone.utc)
            + timedelta(hours=1)
        ).isoformat(),
    }


@override_settings(ALLOWED_HOSTS=["testserver"])
def test_routing_api_success(api_client):

    with patch("planner.views.plan_routes") as planner:

        planner.return_value = {
            "route_count": 3,
            "routes": [],
            "warnings": [],
        }

        response = api_client.post(
            reverse("planner:routes"),
            valid_request(),
            format="json",
        )

    assert response.status_code == 200
    assert response.json()["route_count"] == 3
    planner.assert_called_once()


@override_settings(ALLOWED_HOSTS=["testserver"])
def test_routing_api_requires_origin(api_client):

    payload = valid_request()
    payload.pop("origin")

    response = api_client.post(
        reverse("planner:routes"),
        payload,
        format="json",
    )

    assert response.status_code == 400
    assert "origin" in response.json()


@override_settings(ALLOWED_HOSTS=["testserver"])
def test_routing_api_rejects_identical_locations(api_client):

    payload = valid_request()
    payload["destination"] = payload["origin"]

    response = api_client.post(
        reverse("planner:routes"),
        payload,
        format="json",
    )

    assert response.status_code == 400


@override_settings(ALLOWED_HOSTS=["testserver"])
def test_routing_api_requires_timezone(api_client):

    payload = valid_request()

    payload["departure_time"] = (
        datetime.now(timezone.utc)
        + timedelta(hours=1)
    ).replace(tzinfo=None).isoformat()

    response = api_client.post(
        reverse("planner:routes"),
        payload,
        format="json",
    )

    assert response.status_code == 400
    assert "departure_time" in response.json()


@override_settings(ALLOWED_HOSTS=["testserver"])
def test_routing_api_rejects_past_departure(api_client):

    payload = valid_request()

    payload["departure_time"] = (
        datetime.now(timezone.utc)
        - timedelta(hours=1)
    ).isoformat()

    response = api_client.post(
        reverse("planner:routes"),
        payload,
        format="json",
    )

    assert response.status_code == 400


@override_settings(ALLOWED_HOSTS=["testserver"])
def test_routing_api_provider_error(api_client):

    with patch("planner.views.plan_routes") as planner:

        planner.side_effect = RoutingError(
            "Routing provider timed out.",
            "provider_timeout",
            504,
        )

        response = api_client.post(
            reverse("planner:routes"),
            valid_request(),
            format="json",
        )

    assert response.status_code == 504

    assert (
        response.json()["error"]["code"]
        == "provider_timeout"
    )