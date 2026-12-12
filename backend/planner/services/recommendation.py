from .risk import (
    analyze_route_risk,
    classify_weather,
)


RANKING_CRITERIA = (
    "severe_miles",
    "high_miles",
    "average_risk",
    "duration_seconds",
)


def route_ranking_key(route: dict) -> tuple:
    """
    Strict lexicographic ranking according to
    the assessment's priority order.
    """

    summary = route["risk_summary"]

    return (
        summary["meters_by_risk"]["severe"],
        summary["meters_by_risk"]["high"],
        summary["average_risk"],
        route["duration_seconds"],
    )


def rank_routes(routes: list[dict]) -> dict:

    eligible = [
        route
        for route in routes
        if route["risk_summary"][
            "eligible_for_recommendation"
        ]
    ]

    ranked = sorted(
        eligible,
        key=route_ranking_key,
    )

    for route in routes:

        route["rank"] = None

        route["is_recommended"] = False

    for rank, route in enumerate(
        ranked,
        start=1,
    ):

        route["rank"] = rank

    excluded = [
        {
            "route_id": route["id"],
            "reason": route["risk_summary"][
                "exclusion_reason"
            ],
        }
        for route in routes
        if not route["risk_summary"][
            "eligible_for_recommendation"
        ]
    ]

    if not ranked:

        return {
            "status": "no_eligible_route",
            "recommended_route_id": None,
            "ranked_route_ids": [],
            "excluded_routes": excluded,
            "criteria": list(RANKING_CRITERIA),
            "deciding_criterion": None,
            "reason": (
                "No route is eligible for recommendation "
                "under the current weather and load rules. "
                "Review conditions or change departure time."
            ),
        }

    best = ranked[0]

    best["is_recommended"] = True

    deciding_criterion = None

    if len(ranked) == 1:

        reason = (
            "This is the only route eligible under "
            "the supplied weather and load rules."
        )

    else:

        best_key = route_ranking_key(best)

        alternative_key = route_ranking_key(
            ranked[1]
        )

        for criterion, first, second in zip(
            RANKING_CRITERIA,
            best_key,
            alternative_key,
        ):

            if first != second:

                deciding_criterion = criterion

                break

        explanations = {
            "severe_miles": (
                "Lowest severe-risk mileage."
            ),
            "high_miles": (
                "Equal severe-risk mileage, but "
                "lower high-risk mileage."
            ),
            "average_risk": (
                "Equal severe and high-risk mileage, "
                "but lower distance-weighted average risk."
            ),
            "duration_seconds": (
                "Equivalent risk metrics with "
                "shorter estimated travel time."
            ),
        }

        reason = explanations.get(
            deciding_criterion,
            "Equivalent risk and travel-time metrics; "
            "provider route order used as a tie-breaker.",
        )

    return {
        "status": "recommended",
        "recommended_route_id": best["id"],
        "ranked_route_ids": [
            route["id"]
            for route in ranked
        ],
        "excluded_routes": excluded,
        "criteria": list(RANKING_CRITERIA),
        "deciding_criterion": deciding_criterion,
        "reason": reason,
    }


def apply_risk_analysis(
    result: dict,
    load_weight_lbs: int,
) -> dict:

    for route in result["routes"]:

        analyze_route_risk(
            route,
            load_weight_lbs,
        )

    result["load_weight_lbs"] = load_weight_lbs

    result["recommendation"] = rank_routes(
        result["routes"]
    )

    # Prepare load-aware risk classifications
    # for every heatmap point and forecast hour.

    timeline = result.get("weather_timeline")

    if timeline:

        for point in timeline["points"]:

            point["risk_levels"] = []

            for index in range(
                timeline["frame_count"]
            ):

                weather = {
                    field: point[field][index]
                    for field in (
                        "wind_speed_mph",
                        "rain_in_per_hour",
                        "snow_in_per_hour",
                    )
                }

                risk = classify_weather(
                    weather,
                    load_weight_lbs,
                )

                point["risk_levels"].append(
                    risk["level"]
                )

    if result["recommendation"]["status"] == (
        "no_eligible_route"
    ):

        result.setdefault("warnings", []).append(
            "No route is eligible for recommendation "
            "under the current weather and load rules."
        )

    return result