from datetime import datetime, timedelta, timezone

import httpx


def main():
    departure = (
        datetime.now(timezone.utc)
        + timedelta(hours=1)
    ).isoformat()

    request = {
        "origin": "Chicago, Illinois, USA",
        "destination": "Denver, Colorado, USA",
        "departure_time": departure,
    }

    print("=" * 60)
    print("WeatherRoute AI - REST API Smoke Test")
    print("=" * 60)

    try:
        response = httpx.post(
            "http://127.0.0.1:8000/api/v1/routes/",
            json=request,
            timeout=60,
        )

        print("HTTP status:", response.status_code)

        if response.status_code != 200:
            print("ERROR: Route request failed.")
            print(response.text[:1000])
            return 1

        result = response.json()

        print("Origin:", result["origin"]["address"])
        print(
            "Destination:",
            result["destination"]["address"],
        )
        print("Routes:", result["route_count"])

        for route in result["routes"]:

            print("\n" + "-" * 60)
            print("Route ID:", route["id"])
            print("Distance miles:", route["distance_miles"])
            print(
                "Duration hours:",
                round(
                    route["duration_seconds"] / 3600,
                    2,
                ),
            )
            print("Departure UTC:", route["departure_time"])
            print("Arrival UTC:", route["arrival_time"])
            print("Geometry points:", len(route["geometry"]))
            print("Progress points:", len(route["progress"]))
            print("First progress:", route["progress"][0])
            print("Last progress:", route["progress"][-1])

        print("\nWarnings:", result["warnings"])

        print(
            "Response size:",
            round(len(response.content) / 1024, 2),
            "KB",
        )

        print("\nRESULT: Routing REST API smoke test PASSED")

        return 0

    except httpx.RequestError:
        print("ERROR: Local API connection failed.")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())