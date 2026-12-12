from unittest.mock import patch

import pytest

from django.core.cache import cache
from django.test import override_settings
from django.urls import reverse

from rest_framework.test import APIClient

from planner.services.risk import (
    classify_weather,
    analyze_route_risk,
)

from planner.services.recommendation import (
    rank_routes,
    apply_risk_analysis,
)

from planner.services.tomtom import METERS_PER_MILE

from planner.test_trip_weather import (
    FakeWeatherProvider,
    REFERENCE_TIME,
    make_route,
    valid_request,
)


def weather(
    wind=10,
    rain=0,
    snow=0,
):
    return {
        "wind_speed_mph": wind,
        "rain_in_per_hour": rain,
        "snow_in_per_hour": snow,
    }


@pytest.mark.parametrize(
    ("wind", "expected"),
    [
        (24.99, "low"),
        (25, "moderate"),
        (34.99, "moderate"),
        (35, "high"),
        (44.99, "high"),
        (45, "severe"),
        (54.99, "severe"),
        (55, "no_travel"),
    ],
)
def test_wind_thresholds(wind, expected):

    result = classify_weather(
        weather(wind=wind),
        20000,
    )

    assert result["level"] == expected


@pytest.mark.parametrize(
    ("rain", "expected"),
    [
        (0.099, "low"),
        (0.10, "moderate"),
        (0.249, "moderate"),
        (0.25, "high"),
        (0.50, "severe"),
        (1.0, "severe"),
        (1.0001, "no_travel"),
    ],
)
def test_rain_thresholds(rain, expected):

    result = classify_weather(
        weather(rain=rain),
        20000,
    )

    assert result["level"] == expected


@pytest.mark.parametrize(
    ("snow", "expected"),
    [
        (0.499, "low"),
        (0.5, "moderate"),
        (0.999, "moderate"),
        (1.0, "high"),
        (2.0, "severe"),
        (3.0, "severe"),
        (3.0001, "no_travel"),
    ],
)
def test_snow_thresholds(snow, expected):

    result = classify_weather(
        weather(snow=snow),
        20000,
    )

    assert result["level"] == expected


@pytest.mark.parametrize(
    ("wind", "load", "expected"),
    [
        (45, 30000, "severe"),
        (45, 30001, "no_travel"),
        (35, 40000, "high"),
        (35, 40001, "severe"),
        (55, 0, "no_travel"),
        (55, 60000, "no_travel"),
    ],
)
def test_load_overrides(
    wind,
    load,
    expected,
):

    result = classify_weather(
        weather(wind=wind),
        load,
    )

    assert result["level"] == expected


def test_combined_weather_uses_maximum_risk():

    result = classify_weather(
        weather(
            wind=30,
            rain=0.6,
            snow=1.5,
        ),
        20000,
    )

    assert result["level"] == "severe"

    assert result["dominant_factors"] == ["rain"]


def test_missing_weather_is_unknown():

    result = classify_weather(
        weather(wind=None),
        20000,
    )

    assert result["level"] == "unknown"

    assert result["score"] is None

    assert result["complete"] is False


def test_no_travel_overrides_missing_weather():

    result = classify_weather(
        weather(wind=55, rain=None),
        20000,
    )

    assert result["level"] == "no_travel"

    assert result["complete"] is False


def make_risk_route(
    route_id="route-1",
    checkpoint_weather=None,
):

    if checkpoint_weather is None:

        checkpoint_weather = [
            weather(),
            weather(),
            weather(wind=47),
        ]

    return {
        "id": route_id,
        "distance_meters": (
            37 * METERS_PER_MILE
        ),
        "duration_seconds": 3600,
        "checkpoints": [
            {
                "weather": checkpoint_weather[0],
                "distance_from_previous_meters": 0,
            },
            {
                "weather": checkpoint_weather[1],
                "distance_from_previous_meters": (
                    25 * METERS_PER_MILE
                ),
            },
            {
                "weather": checkpoint_weather[2],
                "distance_from_previous_meters": (
                    12 * METERS_PER_MILE
                ),
            },
        ],
    }


def test_distance_weighted_route_risk():

    route = make_risk_route()

    summary = analyze_route_risk(
        route,
        20000,
    )

    assert summary["miles_by_risk"][
        "low"
    ] == pytest.approx(25)

    assert summary["miles_by_risk"][
        "severe"
    ] == pytest.approx(12)

    assert summary["average_risk"] == (
        pytest.approx(
            (25 * 1 + 12 * 4) / 37
        )
    )

    assert sum(
        summary["miles_by_risk"].values()
    ) == pytest.approx(37)

    assert route["checkpoints"][0][
        "segment_risk"
    ] is None

    assert route["checkpoints"][-1][
        "segment_risk"
    ]["level"] == "severe"


def test_destination_no_travel_excludes_route():

    route = make_risk_route(
        checkpoint_weather=[
            weather(),
            weather(),
            weather(wind=55),
        ]
    )

    summary = analyze_route_risk(
        route,
        20000,
    )

    assert not summary[
        "eligible_for_recommendation"
    ]

    assert summary["exclusion_reason"] == (
        "no_travel"
    )

    assert summary["miles_by_risk"][
        "no_travel"
    ] == pytest.approx(12)


def ranking_fixture(
    route_id,
    severe,
    high,
    average,
    duration,
):

    return {
        "id": route_id,
        "duration_seconds": duration,
        "risk_summary": {
            "meters_by_risk": {
                "severe": severe * METERS_PER_MILE,
                "high": high * METERS_PER_MILE,
            },
            "average_risk": average,
            "eligible_for_recommendation": True,
            "exclusion_reason": None,
        },
    }


@pytest.mark.parametrize(
    ("first", "second", "criterion"),
    [
        (
            (0, 20, 2.5, 9000),
            (10, 0, 1.5, 1000),
            "severe_miles",
        ),
        (
            (0, 5, 2.5, 9000),
            (0, 10, 1.5, 1000),
            "high_miles",
        ),
        (
            (0, 0, 1.1, 9000),
            (0, 0, 1.5, 1000),
            "average_risk",
        ),
        (
            (0, 0, 1.0, 1000),
            (0, 0, 1.0, 9000),
            "duration_seconds",
        ),
    ],
)
def test_lexicographic_ranking(
    first,
    second,
    criterion,
):

    routes = [
        ranking_fixture(
            "preferred",
            *first,
        ),
        ranking_fixture(
            "alternative",
            *second,
        ),
    ]

    result = rank_routes(routes)

    assert result["recommended_route_id"] == (
        "preferred"
    )

    assert result["deciding_criterion"] == (
        criterion
    )

    assert routes[0]["rank"] == 1

    assert routes[1]["rank"] == 2


def test_all_routes_excluded():

    unsafe = make_risk_route(
        "unsafe",
        [
            weather(),
            weather(wind=55),
            weather(),
        ],
    )

    incomplete = make_risk_route(
        "incomplete",
        [
            weather(),
            weather(wind=None),
            weather(),
        ],
    )

    result = apply_risk_analysis(
        {
            "routes": [unsafe, incomplete],
            "warnings": [],
        },
        35000,
    )

    recommendation = result["recommendation"]

    assert recommendation["status"] == (
        "no_eligible_route"
    )

    assert recommendation[
        "recommended_route_id"
    ] is None

    assert len(
        recommendation["excluded_routes"]
    ) == 2

    assert unsafe["rank"] is None

    assert incomplete["rank"] is None

    assert result["warnings"]


def test_eligible_route_preferred_over_unsafe():

    safe = make_risk_route(
        "eligible",
        [
            weather(),
            weather(),
            weather(),
        ],
    )

    unsafe = make_risk_route(
        "unsafe",
        [
            weather(),
            weather(wind=55),
            weather(),
        ],
    )

    result = apply_risk_analysis(
        {"routes": [unsafe, safe]},
        35000,
    )

    assert result["recommendation"][
        "recommended_route_id"
    ] == "eligible"

    assert safe["is_recommended"] is True

    assert unsafe["is_recommended"] is False


@pytest.fixture
def api_client():

    cache.clear()

    return APIClient()


@override_settings(ALLOWED_HOSTS=["testserver"])
def test_complete_trip_risk_api(api_client):

    payload = valid_request(True)

    payload["load_weight_lbs"] = 35000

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
            payload,
            format="json",
        )

    assert response.status_code == 200

    result = response.json()

    assert result["risk_included"] is True

    assert result["load_weight_lbs"] == 35000

    assert result["recommendation"][
        "recommended_route_id"
    ] == "route-1"

    route = result["routes"][0]

    assert route["rank"] == 1

    assert route["is_recommended"] is True

    for checkpoint in route["checkpoints"]:

        assert "risk" in checkpoint

    timeline = result["weather_timeline"]

    for point in timeline["points"]:

        assert len(point["risk_levels"]) == 49


@pytest.mark.parametrize(
    "invalid_weight",
    [-1, "invalid", None],
)
@override_settings(ALLOWED_HOSTS=["testserver"])
def test_invalid_load_weight(
    api_client,
    invalid_weight,
):

    payload = valid_request(True)

    payload["load_weight_lbs"] = invalid_weight

    with patch(
        "planner.views.plan_routes"
    ) as planner:

        response = api_client.post(
            reverse("planner:routes"),
            payload,
            format="json",
        )

    assert response.status_code == 400

    assert "load_weight_lbs" in response.json()

    planner.assert_not_called()


@override_settings(ALLOWED_HOSTS=["testserver"])
def test_routing_without_load_remains_compatible(
    api_client,
):

    with patch(
        "planner.views.plan_routes",
        return_value={
            "route_count": 1,
            "routes": [make_route()],
            "warnings": [],
        },
    ):

        response = api_client.post(
            reverse("planner:routes"),
            valid_request(False),
            format="json",
        )

    assert response.status_code == 200

    assert response.json()["risk_included"] is False

    assert "recommendation" not in response.json()