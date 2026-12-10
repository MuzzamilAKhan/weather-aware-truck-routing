from datetime import datetime, timedelta, timezone
from urllib.parse import quote

import httpx
from django.conf import settings


def main() -> int:
    api_key = settings.TOMTOM_API_KEY
    base_url = settings.TOMTOM_BASE_URL

    if not api_key:
        print("ERROR: TOMTOM_API_KEY is not configured.")
        return 1

    print("=" * 60)
    print("WeatherRoute AI - TomTom API Smoke Test")
    print("=" * 60)

    try:
        with httpx.Client(
            timeout=settings.EXTERNAL_API_TIMEOUT
        ) as client:

            # 1. Geocoding verification

            locations = [
                "Chicago, Illinois, USA",
                "Denver, Colorado, USA",
            ]

            coordinates = []

            print("\n[1] Testing Geocoding API")

            for location in locations:
                encoded_location = quote(location, safe="")

                response = client.get(
                    (
                        f"{base_url}/search/2/geocode/"
                        f"{encoded_location}.json"
                    ),
                    params={
                        "key": api_key,
                        "limit": 1,
                        "countrySet": "US",
                    },
                )

                print(f"\nLocation: {location}")
                print(f"HTTP status: {response.status_code}")

                if response.status_code != 200:
                    print("ERROR: Geocoding request failed.")
                    return 1

                results = response.json().get("results", [])

                if not results:
                    print("ERROR: No geocoding results.")
                    return 1

                result = results[0]
                position = result["position"]

                latitude = position["lat"]
                longitude = position["lon"]

                coordinates.append(
                    (latitude, longitude)
                )

                print(
                    "Resolved address:",
                    result.get("address", {}).get(
                        "freeformAddress"
                    ),
                )

                print(f"Latitude: {latitude}")
                print(f"Longitude: {longitude}")

            # 2. Truck routing verification

            print("\n[2] Testing Truck Routing API")

            origin, destination = coordinates

            route_locations = (
                f"{origin[0]},{origin[1]}:"
                f"{destination[0]},{destination[1]}"
            )

            departure = (
                datetime.now(timezone.utc)
                + timedelta(hours=1)
            ).strftime("%Y-%m-%dT%H:%M:%SZ")

            response = client.get(
                (
                    f"{base_url}/routing/1/calculateRoute/"
                    f"{route_locations}/json"
                ),
                params={
                    "key": api_key,
                    "travelMode": "truck",
                    "vehicleCommercial": "true",
                    "routeType": "fastest",
                    "traffic": "true",
                    "maxAlternatives": 2,
                    "routeRepresentation": "polyline",
                    "departAt": departure,
                    "extendedRouteRepresentation": [
                        "distance",
                        "travelTime",
                    ],
                },
            )

            print(f"Departure UTC: {departure}")
            print(f"HTTP status: {response.status_code}")

            if response.status_code != 200:
                print("ERROR: Routing request failed.")
                return 1

            payload = response.json()
            routes = payload.get("routes", [])

            print(f"Routes returned: {len(routes)}")

            if not routes:
                print("ERROR: No routes returned.")
                return 1

            # 3. Verify routing response structure

            all_valid = True

            for index, route in enumerate(routes, start=1):

                summary = route.get("summary", {})
                legs = route.get("legs", [])
                progress = route.get("progress", [])

                points_count = sum(
                    len(leg.get("points", []))
                    for leg in legs
                )

                distance_meters = summary.get(
                    "lengthInMeters", 0
                )

                duration_seconds = summary.get(
                    "travelTimeInSeconds", 0
                )

                distance_miles = (
                    distance_meters / 1609.344
                )

                duration_hours = (
                    duration_seconds / 3600
                )

                progress_valid = (
                    len(progress) >= 2
                    and all(
                        {
                            "pointIndex",
                            "distanceInMeters",
                            "travelTimeInSeconds",
                        }.issubset(point)
                        for point in progress
                    )
                )

                route_valid = (
                    distance_meters > 0
                    and duration_seconds > 0
                    and points_count >= 2
                    and progress_valid
                )

                all_valid = all_valid and route_valid

                print("\n" + "-" * 60)
                print(f"Route {index}")
                print("-" * 60)

                print(
                    f"Distance: {distance_miles:.2f} miles"
                )

                print(
                    f"Travel time: {duration_hours:.2f} hours"
                )

                print(
                    "Departure:",
                    summary.get("departureTime"),
                )

                print(
                    "Arrival:",
                    summary.get("arrivalTime"),
                )

                print(f"Route legs: {len(legs)}")
                print(f"Geometry points: {points_count}")
                print(f"Progress points: {len(progress)}")

                print(
                    "Extended progress valid:",
                    progress_valid,
                )

                if progress:
                    print("First progress:", progress[0])
                    print("Last progress:", progress[-1])

                print(
                    "Response validation:",
                    "PASSED" if route_valid else "FAILED",
                )

            print("\n" + "=" * 60)

            if len(routes) < 3:
                print(
                    "WARNING: Provider returned fewer than "
                    "three route options."
                )

            if not all_valid:
                print("RESULT: Response validation failed.")
                return 1

            print("RESULT: TomTom API smoke test PASSED")
            print("=" * 60)

            return 0

    except httpx.TimeoutException:
        print("ERROR: External API request timed out.")
        return 1

    except httpx.RequestError:
        print("ERROR: External API network request failed.")
        return 1

    except (ValueError, KeyError, TypeError):
        print("ERROR: Unexpected provider response format.")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())