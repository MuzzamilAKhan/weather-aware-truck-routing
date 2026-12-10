from datetime import datetime, timezone
from urllib.parse import quote

import httpx
from django.conf import settings


METERS_PER_MILE = 1609.344


class RoutingError(Exception):
    """Controlled routing and geocoding service error."""

    def __init__(
        self,
        message: str,
        code: str,
        status_code: int = 502,
    ):
        super().__init__(message)
        self.message = message
        self.code = code
        self.status_code = status_code


class TomTomClient:
    """Adapter for TomTom Geocoding and Routing APIs."""

    def __init__(self, client: httpx.Client):
        self.client = client
        self.api_key = settings.TOMTOM_API_KEY
        self.base_url = settings.TOMTOM_BASE_URL

        if not self.api_key:
            raise RoutingError(
                "Routing provider is not configured.",
                "provider_not_configured",
                503,
            )

    def _get(self, path: str, params: dict) -> dict:
        try:
            response = self.client.get(
                f"{self.base_url}{path}",
                params={
                    **params,
                    "key": self.api_key,
                },
            )

        except httpx.TimeoutException:
            raise RoutingError(
                "Routing provider timed out.",
                "provider_timeout",
                504,
            ) from None

        except httpx.RequestError:
            raise RoutingError(
                "Routing provider is unavailable.",
                "provider_unavailable",
                503,
            ) from None

        if response.status_code == 429:
            raise RoutingError(
                "Routing provider usage limit reached.",
                "provider_rate_limited",
                503,
            )

        if response.status_code != 200:
            raise RoutingError(
                "Routing provider rejected the request.",
                "provider_error",
                502,
            )

        try:
            payload = response.json()

            if not isinstance(payload, dict):
                raise ValueError("Invalid response")

            return payload

        except ValueError:
            raise RoutingError(
                "Invalid routing provider response.",
                "invalid_provider_response",
                502,
            ) from None

    def geocode(self, query: str) -> dict:
        encoded_query = quote(query, safe="")

        payload = self._get(
            f"/search/2/geocode/{encoded_query}.json",
            {
                "limit": 1,
            },
        )

        try:
            results = payload["results"]

            if not isinstance(results, list):
                raise ValueError("Invalid results")

            if not results:
                raise RoutingError(
                    f"Location could not be resolved: {query}",
                    "location_not_found",
                    422,
                )

            result = results[0]
            position = result["position"]

            latitude = float(position["lat"])
            longitude = float(position["lon"])

            if not (
                -90 <= latitude <= 90
                and -180 <= longitude <= 180
            ):
                raise ValueError("Invalid coordinates")

            return {
                "query": query,
                "address": result["address"].get(
                    "freeformAddress",
                    query,
                ),
                "latitude": latitude,
                "longitude": longitude,
            }

        except (KeyError, TypeError, ValueError, IndexError):
            raise RoutingError(
                "Invalid geocoding response.",
                "invalid_geocoding_response",
            ) from None

    @staticmethod
    def _utc_timestamp(value: str) -> str:
        timestamp = datetime.fromisoformat(value)

        if timestamp.tzinfo is None:
            raise ValueError("Missing timezone")

        return (
            timestamp.astimezone(timezone.utc)
            .isoformat()
            .replace("+00:00", "Z")
        )

    def _normalize_route(
        self,
        route: dict,
        route_id: str,
    ) -> dict:

        try:
            summary = route["summary"]
            legs = route["legs"]

            # The assessment currently supports
            # origin-to-destination journeys without waypoints.
            if len(legs) != 1:
                raise ValueError("Unexpected route legs")

            distance_meters = int(summary["lengthInMeters"])
            duration_seconds = int(
                summary["travelTimeInSeconds"]
            )

            geometry = [
                [
                    float(point["latitude"]),
                    float(point["longitude"]),
                ]
                for point in legs[0]["points"]
            ]

            progress = [
                {
                    "point_index": int(point["pointIndex"]),
                    "distance_meters": int(
                        point["distanceInMeters"]
                    ),
                    "elapsed_seconds": int(
                        point["travelTimeInSeconds"]
                    ),
                }
                for point in route["progress"]
            ]

            if (
                distance_meters <= 0
                or duration_seconds <= 0
                or len(geometry) < 2
                or len(progress) < 2
            ):
                raise ValueError("Incomplete route")

            if any(
                not (
                    -90 <= lat <= 90
                    and -180 <= lon <= 180
                )
                for lat, lon in geometry
            ):
                raise ValueError("Invalid route coordinates")

            first = progress[0]
            last = progress[-1]

            if first != {
                "point_index": 0,
                "distance_meters": 0,
                "elapsed_seconds": 0,
            }:
                raise ValueError("Invalid starting progress")

            if (
                last["point_index"] != len(geometry) - 1
                or last["distance_meters"] != distance_meters
                or last["elapsed_seconds"] != duration_seconds
            ):
                raise ValueError("Invalid ending progress")

            for previous, current in zip(
                progress,
                progress[1:],
            ):
                if (
                    current["point_index"]
                    <= previous["point_index"]
                    or current["distance_meters"]
                    < previous["distance_meters"]
                    or current["elapsed_seconds"]
                    < previous["elapsed_seconds"]
                ):
                    raise ValueError("Non-monotonic progress")

            return {
                "id": route_id,
                "distance_meters": distance_meters,
                "distance_miles": round(
                    distance_meters / METERS_PER_MILE,
                    2,
                ),
                "duration_seconds": duration_seconds,
                "departure_time": self._utc_timestamp(
                    summary["departureTime"]
                ),
                "arrival_time": self._utc_timestamp(
                    summary["arrivalTime"]
                ),
                "geometry": geometry,
                "progress": progress,
            }

        except (KeyError, TypeError, ValueError, IndexError, OverflowError):
            raise RoutingError(
                "Routing provider returned incomplete route data.",
                "invalid_route_response",
            ) from None

    def calculate_routes(
        self,
        origin: dict,
        destination: dict,
        departure_time: datetime,
    ) -> list[dict]:

        locations = (
            f"{origin['latitude']},{origin['longitude']}:"
            f"{destination['latitude']},"
            f"{destination['longitude']}"
        )

        departure = departure_time.astimezone(
            timezone.utc
        ).strftime("%Y-%m-%dT%H:%M:%SZ")

        payload = self._get(
            f"/routing/1/calculateRoute/{locations}/json",
            {
                "travelMode": "truck",
                "vehicleCommercial": "true",
                "routeType": "fastest",
                "traffic": "true",
                "maxAlternatives": 2,
                "alternativeType": "anyRoute",
                "routeRepresentation": "polyline",
                "departAt": departure,
                "extendedRouteRepresentation": [
                    "distance",
                    "travelTime",
                ],
            },
        )

        raw_routes = payload.get("routes")

        if not isinstance(raw_routes, list):
            raise RoutingError(
                "Invalid route response.",
                "invalid_route_response",
            )

        if not raw_routes:
            raise RoutingError(
                "No truck routes could be calculated.",
                "routes_not_found",
                422,
            )

        routes = []
        seen_geometries = set()

        for raw_route in raw_routes:
            route = self._normalize_route(
                raw_route,
                f"route-{len(routes) + 1}",
            )

            signature = tuple(
                tuple(point)
                for point in route["geometry"]
            )

            if signature in seen_geometries:
                continue

            seen_geometries.add(signature)
            routes.append(route)

            if len(routes) == 3:
                break

        return routes


def plan_routes(
    origin: str,
    destination: str,
    departure_time: datetime,
) -> dict:

    with httpx.Client(
        timeout=settings.EXTERNAL_API_TIMEOUT,
    ) as http_client:

        provider = TomTomClient(http_client)

        origin_location = provider.geocode(origin)
        destination_location = provider.geocode(destination)

        if (
            origin_location["latitude"]
            == destination_location["latitude"]
            and origin_location["longitude"]
            == destination_location["longitude"]
        ):
            raise RoutingError(
                "Origin and destination resolve to the same location.",
                "identical_locations",
                422,
            )

        routes = provider.calculate_routes(
            origin_location,
            destination_location,
            departure_time,
        )

        warnings = []

        if len(routes) < 3:
            warnings.append(
                "Fewer than three distinct routes were "
                "available from the routing provider."
            )

        return {
            "origin": origin_location,
            "destination": destination_location,
            "route_count": len(routes),
            "routes": routes,
            "warnings": warnings,
        }