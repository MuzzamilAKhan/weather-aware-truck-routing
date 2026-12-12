from datetime import datetime, timedelta, timezone
from math import isclose
from time import perf_counter

import httpx


API_URL = "http://127.0.0.1:8000/api/v1/routes/"


def main():

    departure = (
        datetime.now(timezone.utc)
        + timedelta(hours=1)
    ).replace(microsecond=0).isoformat()

    payload = {
        "origin": "Chicago, Illinois, USA",
        "destination": "Denver, Colorado, USA",
        "departure_time": departure,
        "sampling_interval_miles": 25,
        "include_weather": True,
        "load_weight_lbs": 35000,
    }

    print("=" * 65)
    print("WeatherRoute AI - Complete Risk Verification")
    print("=" * 65)

    print("Load weight:", payload["load_weight_lbs"])
    print("Departure:", departure)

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
    assert result["risk_included"] is True
    assert result["load_weight_lbs"] == 35000

    routes = result["routes"]

    assert 1 <= len(routes) <= 3

    print("Routes:", len(routes))
    print("Checkpoints:", result["total_checkpoints"])

    eligible = []

    for route in routes:

        summary = route["risk_summary"]

        print("\n" + "-" * 65)

        print("Route:", route["id"])
        print("Distance miles:", route["distance_miles"])
        print("Duration seconds:", route["duration_seconds"])
        print("Rank:", route["rank"])

        print(
            "Maximum risk:",
            summary["max_risk"],
        )

        print(
            "Average risk:",
            summary["average_risk"],
        )

        print(
            "Eligible:",
            summary["eligible_for_recommendation"],
        )

        print(
            "Exclusion reason:",
            summary["exclusion_reason"],
        )

        print("Risk mileage:")

        for level, miles in (
            summary["miles_by_risk"].items()
        ):

            print(f"  {level:<12}: {miles:.2f}")

        assert isclose(
            sum(
                summary["meters_by_risk"].values()
            ),
            route["distance_meters"],
            abs_tol=0.001,
            rel_tol=0,
        )

        for checkpoint in route["checkpoints"]:

            assert "risk" in checkpoint

            assert checkpoint["risk"]["level"] in (
                "low",
                "moderate",
                "high",
                "severe",
                "no_travel",
                "unknown",
            )

        if summary["eligible_for_recommendation"]:

            assert summary["incomplete_checkpoints"] == 0

            assert summary["checkpoint_counts"][
                "no_travel"
            ] == 0

            eligible.append(route)

        else:

            assert route["rank"] is None

            assert not route["is_recommended"]

        print("Risk mileage validation: PASSED")

    eligible.sort(
        key=lambda route: (
            route["risk_summary"][
                "meters_by_risk"
            ]["severe"],
            route["risk_summary"][
                "meters_by_risk"
            ]["high"],
            route["risk_summary"]["average_risk"],
            route["duration_seconds"],
        )
    )

    recommendation = result["recommendation"]

    print("\n" + "=" * 65)
    print("ROUTE RECOMMENDATION")
    print("=" * 65)

    for key, value in recommendation.items():
        print(f"{key}: {value}")

    if eligible:

        assert recommendation["status"] == (
            "recommended"
        )

        assert recommendation[
            "recommended_route_id"
        ] == eligible[0]["id"]

        assert recommendation["ranked_route_ids"] == [
            route["id"]
            for route in eligible
        ]

        assert sum(
            route["is_recommended"]
            for route in routes
        ) == 1

    else:

        assert recommendation["status"] == (
            "no_eligible_route"
        )

        assert recommendation[
            "recommended_route_id"
        ] is None

        assert not any(
            route["is_recommended"]
            for route in routes
        )

    timeline = result["weather_timeline"]

    assert timeline["frame_count"] == 49

    for point in timeline["points"]:

        assert len(point["risk_levels"]) == 49

    print("\nHeatmap frames:", timeline["frame_count"])

    print(
        "Heatmap points:",
        timeline["point_count"],
    )

    print(
        "Load-aware risk classifications:",
        timeline["frame_count"]
        * timeline["point_count"],
    )

    print("Warnings:", result["warnings"])

    print(
        "Response size:",
        round(len(response.content) / 1024, 2),
        "KiB",
    )

    print(
        "API response time:",
        round(elapsed, 2),
        "seconds",
    )

    print(
        "\nRESULT: Complete risk verification PASSED"
    )

    return 0


if __name__ == "__main__":
    raise SystemExit(main())