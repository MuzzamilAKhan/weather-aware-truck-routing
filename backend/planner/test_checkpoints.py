from datetime import datetime, timedelta, timezone
from unittest.mock import patch

import pytest

from django.core.cache import cache
from django.test import override_settings
from django.urls import reverse

from rest_framework.test import APIClient

from planner.services.checkpoints import (
    CheckpointError,
    cumulative_geometry_distances,
    haversine_meters,
    interpolate_coordinate,
    sample_route,
)

from planner.services.tomtom import METERS_PER_MILE


def make_route(
    miles: float = 112,
    duration: int = 7200,
) -> dict:
    """Build a deterministic route fixture."""

    meters = miles * METERS_PER_MILE

    departure = datetime(
        2026, 12, 13, 8, 0,
        tzinfo=timezone.utc,
    )

    return {
        "id": "route-1",
        "distance_meters": meters,
        "distance_miles": miles,
        "duration_seconds": duration,
        "departure_time": departure.isoformat(),
        "arrival_time": (
            departure + timedelta(seconds=duration)
        ).isoformat(),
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
                "elapsed_seconds": duration,
            },
        ],
    }


def test_haversine_distance():

    distance = haversine_meters(
        [0.0, 0.0],
        [0.0, 1.0],
    )

    assert distance == pytest.approx(
        111195,
        rel=0.001,
    )


def test_cumulative_geometry_distances():

    distances = cumulative_geometry_distances(
        [
            [0.0, 0.0],
            [0.0, 1.0],
            [0.0, 3.0],
        ]
    )

    assert distances[0] == 0

    assert distances[2] == pytest.approx(
        distances[1] * 3
    )


@pytest.mark.parametrize(
    ("interval", "expected_distances"),
    [
        (
            10,
            [
                0, 10, 20, 30, 40, 50, 60,
                70, 80, 90, 100, 110, 112,
            ],
        ),
        (
            25,
            [0, 25, 50, 75, 100, 112],
        ),
        (
            50,
            [0, 50, 100, 112],
        ),
    ],
)
def test_checkpoint_sampling_intervals(
    interval,
    expected_distances,
):

    checkpoints = sample_route(
        make_route(),
        interval,
    )

    assert [
        cp["distance_miles"]
        for cp in checkpoints
    ] == expected_distances


def test_origin_and_destination_preserved():

    route = make_route()

    checkpoints = sample_route(route, 25)

    first = checkpoints[0]
    last = checkpoints[-1]

    assert first["is_origin"] is True
    assert first["is_destination"] is False

    assert last["is_origin"] is False
    assert last["is_destination"] is True

    assert first["distance_meters"] == 0

    assert last["distance_meters"] == (
        route["distance_meters"]
    )

    assert first["elapsed_seconds"] == 0

    assert last["elapsed_seconds"] == (
        route["duration_seconds"]
    )

    assert first["eta"] == "2026-12-13T08:00:00Z"

    assert last["eta"] == "2026-12-13T10:00:00Z"

    assert [
        first["latitude"],
        first["longitude"],
    ] == route["geometry"][0]

    assert [
        last["latitude"],
        last["longitude"],
    ] == route["geometry"][-1]


def test_exact_interval_has_no_duplicate_destination():

    checkpoints = sample_route(
        make_route(miles=100),
        25,
    )

    assert len(checkpoints) == 5

    assert [
        cp["distance_miles"]
        for cp in checkpoints
    ] == [0, 25, 50, 75, 100]


def test_short_route_includes_both_endpoints():

    checkpoints = sample_route(
        make_route(miles=5),
        25,
    )

    assert len(checkpoints) == 2

    assert checkpoints[-1]["distance_miles"] == 5


def test_final_partial_segment_distance():

    checkpoints = sample_route(
        make_route(miles=112),
        25,
    )

    assert (
        checkpoints[-1]["distance_from_previous_meters"]
        / METERS_PER_MILE
    ) == pytest.approx(12)

    assert sum(
        cp["distance_from_previous_meters"]
        for cp in checkpoints
    ) == pytest.approx(
        112 * METERS_PER_MILE
    )


def test_interpolation_uses_geometry_distance():

    checkpoints = sample_route(
        make_route(miles=100),
        25,
    )

    first_sample = checkpoints[1]

    assert first_sample["latitude"] == pytest.approx(0)

    # 25% of a three-degree equatorial geometry.
    assert first_sample["longitude"] == pytest.approx(
        0.75
    )

    assert first_sample["geometry_index"] == 0

    assert first_sample["geometry_fraction"] == (
        pytest.approx(0.75)
    )


def test_eta_uses_variable_provider_progress():

    route = make_route(miles=100)

    route["progress"].insert(
        1,
        {
            "point_index": 1,
            "distance_meters": 50 * METERS_PER_MILE,
            "elapsed_seconds": 1800,
        },
    )

    checkpoints = sample_route(route, 25)

    assert [
        cp["elapsed_seconds"]
        for cp in checkpoints
    ] == [0, 900, 1800, 4500, 7200]

    assert checkpoints[1]["eta"] == (
        "2026-12-13T08:15:00Z"
    )

    assert checkpoints[2]["eta"] == (
        "2026-12-13T08:30:00Z"
    )

    assert checkpoints[3]["eta"] == (
        "2026-12-13T09:15:00Z"
    )

    assert checkpoints[2]["longitude"] == (
        pytest.approx(1.0)
    )


def test_duplicate_geometry_points_supported():

    route = make_route(miles=100)

    route["geometry"] = [
        [0.0, 0.0],
        [0.0, 0.0],
        [0.0, 1.0],
        [0.0, 3.0],
    ]

    route["progress"][-1]["point_index"] = 3

    checkpoints = sample_route(route, 25)

    assert len(checkpoints) == 5

    assert checkpoints[1]["longitude"] == pytest.approx(
        0.75
    )


def test_antimeridian_interpolation():

    coordinate = interpolate_coordinate(
        [0.0, 179.0],
        [0.0, -179.0],
        0.5,
    )

    assert abs(coordinate[1]) == pytest.approx(180)


def test_invalid_sampling_interval():

    with pytest.raises(CheckpointError):

        sample_route(
            make_route(),
            15,
        )


def test_inconsistent_geometry_rejected():

    route = make_route()

    route["geometry"] = [
        [0.0, 0.0],
        [0.0, 0.0],
        [0.0, 0.0],
    ]

    with pytest.raises(CheckpointError):

        sample_route(route, 25)


def valid_request(interval=25):
    """Generate a valid future departure request."""

    return {
        "origin": "Chicago, Illinois, USA",
        "destination": "Denver, Colorado, USA",
        "departure_time": (
            datetime.now(timezone.utc)
            + timedelta(hours=1)
        ).isoformat(),
        "sampling_interval_miles": interval,
    }


@pytest.fixture
def api_client():

    cache.clear()

    return APIClient()


@override_settings(ALLOWED_HOSTS=["testserver"])
def test_routes_endpoint_returns_checkpoints(
    api_client,
):

    payload = valid_request(25)

    route = make_route()

    departure = datetime.fromisoformat(
        payload["departure_time"]
    )

    route["departure_time"] = departure.isoformat()

    route["arrival_time"] = (
        departure + timedelta(
            seconds=route["duration_seconds"]
        )
    ).isoformat()

    with patch(
        "planner.views.plan_routes",
        autospec=True,
    ) as planner:

        planner.return_value = {
            "route_count": 1,
            "routes": [route],
            "warnings": [],
        }

        response = api_client.post(
            reverse("planner:routes"),
            payload,
            format="json",
        )

        planner.assert_called_once_with(
            origin=payload["origin"],
            destination=payload["destination"],
            departure_time=departure,
        )

    assert response.status_code == 200

    result = response.json()

    assert result["sampling_interval_miles"] == 25
    assert result["total_checkpoints"] == 6

    assert result["routes"][0]["checkpoint_count"] == 6

    checkpoints = result["routes"][0]["checkpoints"]

    assert len(checkpoints) == 6

    assert [
        cp["distance_miles"]
        for cp in checkpoints
    ] == [0, 25, 50, 75, 100, 112]

    assert checkpoints[0]["is_origin"] is True

    assert checkpoints[-1]["is_destination"] is True


@override_settings(ALLOWED_HOSTS=["testserver"])
def test_routes_endpoint_rejects_invalid_interval(
    api_client,
):

    with patch("planner.views.plan_routes") as planner:

        response = api_client.post(
            reverse("planner:routes"),
            valid_request(15),
            format="json",
        )

        planner.assert_not_called()

    assert response.status_code == 400

    assert "sampling_interval_miles" in response.json()


@override_settings(ALLOWED_HOSTS=["testserver"])
def test_routes_endpoint_default_interval(
    api_client,
):

    payload = valid_request()

    payload.pop("sampling_interval_miles")

    with patch("planner.views.plan_routes") as planner:

        planner.return_value = {
            "route_count": 1,
            "routes": [make_route()],
            "warnings": [],
        }

        response = api_client.post(
            reverse("planner:routes"),
            payload,
            format="json",
        )

    assert response.status_code == 200

    assert (
        response.json()["sampling_interval_miles"]
        == 25
    )

    assert response.json()["total_checkpoints"] == 6


@override_settings(ALLOWED_HOSTS=["testserver"])
def test_checkpoint_failure_returns_controlled_error(
    api_client,
):

    route = make_route()

    route["geometry"] = [[0.0, 0.0]] * 3

    with patch("planner.views.plan_routes") as planner:

        planner.return_value = {
            "route_count": 1,
            "routes": [route],
            "warnings": [],
        }

        response = api_client.post(
            reverse("planner:routes"),
            valid_request(),
            format="json",
        )

    assert response.status_code == 502

    assert response.json()["error"]["code"] == (
        "checkpoint_generation_failed"
    )