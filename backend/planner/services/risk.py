from math import fsum

from .tomtom import METERS_PER_MILE
from .weather import valid_number


RISK_SCORES = {
    "low": 1,
    "moderate": 2,
    "high": 3,
    "severe": 4,
    "no_travel": 5,
}

RISK_LEVELS = (
    "low",
    "moderate",
    "high",
    "severe",
    "no_travel",
    "unknown",
)


def classify_wind(wind_mph):
    if wind_mph is None:
        return "unknown"

    if wind_mph >= 55:
        return "no_travel"

    if wind_mph >= 45:
        return "severe"

    if wind_mph >= 35:
        return "high"

    if wind_mph >= 25:
        return "moderate"

    return "low"


def classify_rain(rain_in_per_hour):
    if rain_in_per_hour is None:
        return "unknown"

    if rain_in_per_hour > 1.0:
        return "no_travel"

    if rain_in_per_hour >= 0.50:
        return "severe"

    if rain_in_per_hour >= 0.25:
        return "high"

    if rain_in_per_hour >= 0.10:
        return "moderate"

    return "low"


def classify_snow(snow_in_per_hour):
    if snow_in_per_hour is None:
        return "unknown"

    if snow_in_per_hour > 3.0:
        return "no_travel"

    if snow_in_per_hour >= 2.0:
        return "severe"

    if snow_in_per_hour >= 1.0:
        return "high"

    if snow_in_per_hour >= 0.5:
        return "moderate"

    return "low"


def maximum_risk(*levels):
    """
    No Travel takes precedence over missing data.

    Otherwise incomplete weather must not be
    interpreted as a known low-risk condition.
    """

    if "no_travel" in levels:
        return "no_travel"

    if "unknown" in levels:
        return "unknown"

    return max(
        levels,
        key=RISK_SCORES.__getitem__,
    )


def classify_weather(
    weather: dict,
    load_weight_lbs: int,
) -> dict:

    wind = valid_number(
        weather.get("wind_speed_mph"),
        nonnegative=True,
    )

    rain = valid_number(
        weather.get("rain_in_per_hour"),
        nonnegative=True,
    )

    snow = valid_number(
        weather.get("snow_in_per_hour"),
        nonnegative=True,
    )

    wind_risk = classify_wind(wind)
    rain_risk = classify_rain(rain)
    snow_risk = classify_snow(snow)

    load_override = None

    if wind is not None:

        if 45 <= wind < 55 and load_weight_lbs > 30000:

            wind_risk = "no_travel"

            load_override = (
                "Wind between 45 and 55 mph with "
                "load above 30,000 lbs."
            )

        elif 35 <= wind < 45 and load_weight_lbs > 40000:

            wind_risk = "severe"

            load_override = (
                "Wind between 35 and 45 mph with "
                "load above 40,000 lbs."
            )

    component_risks = {
        "wind": wind_risk,
        "rain": rain_risk,
        "snow": snow_risk,
    }

    level = maximum_risk(
        *component_risks.values()
    )

    missing_fields = [
        field
        for field, value in {
            "wind_speed_mph": wind,
            "rain_in_per_hour": rain,
            "snow_in_per_hour": snow,
        }.items()
        if value is None
    ]

    dominant_factors = [
        component
        for component, risk in component_risks.items()
        if risk == level
    ]

    return {
        "level": level,
        "score": RISK_SCORES.get(level),
        "component_risks": component_risks,
        "dominant_factors": dominant_factors,
        "load_override": load_override,
        "missing_fields": missing_fields,
        "complete": not missing_fields,
    }


def analyze_route_risk(
    route: dict,
    load_weight_lbs: int,
) -> dict:
    """
    Classify checkpoints and calculate actual
    distance-weighted route risk exposure.

    Each segment receives the maximum risk
    of its starting and ending checkpoints.
    """

    checkpoints = route["checkpoints"]

    checkpoint_counts = {
        level: 0
        for level in RISK_LEVELS
    }

    segment_distances = {
        level: []
        for level in RISK_LEVELS
    }

    incomplete_checkpoints = 0

    for index, checkpoint in enumerate(checkpoints):

        risk = classify_weather(
            checkpoint.get("weather", {}),
            load_weight_lbs,
        )

        checkpoint["risk"] = risk

        checkpoint_counts[risk["level"]] += 1

        if not risk["complete"]:
            incomplete_checkpoints += 1

        if index == 0:

            checkpoint["segment_risk"] = None

            continue

        previous = checkpoints[index - 1]

        segment_level = maximum_risk(
            previous["risk"]["level"],
            risk["level"],
        )

        distance = checkpoint[
            "distance_from_previous_meters"
        ]

        segment_distances[segment_level].append(
            distance
        )

        checkpoint["segment_risk"] = {
            "level": segment_level,
            "score": RISK_SCORES.get(segment_level),
            "distance_meters": distance,
            "distance_miles": (
                distance / METERS_PER_MILE
            ),
        }

    meters_by_risk = {
        level: fsum(distances)
        for level, distances in segment_distances.items()
    }

    total_meters = fsum(
        meters_by_risk.values()
    )

    miles_by_risk = {
        level: meters / METERS_PER_MILE
        for level, meters in meters_by_risk.items()
    }

    average_risk = None

    if total_meters > 0 and incomplete_checkpoints == 0:

        weighted_score = fsum(
            meters_by_risk[level] * score
            for level, score in RISK_SCORES.items()
        )

        average_risk = (
            weighted_score / total_meters
        )

    max_risk = (
        maximum_risk(
            *(
                checkpoint["risk"]["level"]
                for checkpoint in checkpoints
            )
        )
        if checkpoints
        else "unknown"
    )

    exclusion_reason = None

    if checkpoint_counts["no_travel"] > 0:

        exclusion_reason = "no_travel"

    elif incomplete_checkpoints > 0:

        exclusion_reason = "incomplete_weather"

    elif total_meters <= 0:

        exclusion_reason = "invalid_route_distance"

    summary = {
        "checkpoint_counts": checkpoint_counts,
        "meters_by_risk": meters_by_risk,
        "miles_by_risk": miles_by_risk,
        "total_distance_meters": total_meters,
        "average_risk": average_risk,
        "max_risk": max_risk,
        "incomplete_checkpoints": (
            incomplete_checkpoints
        ),
        "eligible_for_recommendation": (
            exclusion_reason is None
        ),
        "exclusion_reason": exclusion_reason,
    }

    route["risk_summary"] = summary

    return summary