from datetime import datetime, timedelta, timezone
from hashlib import sha256
from math import isfinite

import httpx

from django.conf import settings
from django.core.cache import cache

BATCH_SIZE = 50
FORECAST_DAYS = 4
CACHE_VERSION = "v1"

EXPECTED_UNITS = {
    "wind_speed_10m": "mp/h",
    "wind_gusts_10m": "mp/h",
    "rain": "mm",
    "showers": "mm",
    "snowfall": "cm",
    "temperature_2m": "°F",
    "weather_code": "wmo code",
    "precipitation_probability": "%",
}

HOURLY_VARIABLES = tuple(EXPECTED_UNITS)


class WeatherError(Exception):
    """Controlled weather provider error."""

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


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def parse_utc(value) -> datetime:
    """Normalize provider timestamps to UTC."""

    if isinstance(value, datetime):
        timestamp = value
    else:
        timestamp = datetime.fromisoformat(value)

    # Open-Meteo timestamps omit the offset when
    # the requested timezone is explicitly GMT.
    if timestamp.tzinfo is None:
        timestamp = timestamp.replace(
            tzinfo=timezone.utc,
        )

    return timestamp.astimezone(timezone.utc)


def format_utc(timestamp: datetime) -> str:

    return (
        timestamp.astimezone(timezone.utc)
        .isoformat(timespec="seconds")
        .replace("+00:00", "Z")
    )


def coordinate_key(
    latitude: float,
    longitude: float,
) -> tuple[float, float]:
    """Normalize coordinates for deduplication."""

    latitude = float(latitude)
    longitude = float(longitude)

    if not (-90 <= latitude <= 90 and -180 <= longitude <= 180):
        raise WeatherError(
            "Invalid weather coordinates.",
            "invalid_weather_coordinates",
            400,
        )

    return (
        round(latitude, 5),
        round(longitude, 5),
    )


def valid_number(
    value,
    nonnegative: bool = False,
):
    """Convert invalid weather values to None."""

    if (
        not isinstance(value, (int, float))
        or isinstance(value, bool)
        or not isfinite(value)
    ):
        return None

    if nonnegative and value < 0:
        return None

    return float(value)


def rain_inches(rain, showers):

    rain = valid_number(rain, nonnegative=True)
    showers = valid_number(
        showers,
        nonnegative=True,
    )

    if rain is None or showers is None:
        return None

    return (rain + showers) / 25.4


def snow_inches(snowfall):

    snowfall = valid_number(
        snowfall,
        nonnegative=True,
    )

    if snowfall is None:
        return None

    return snowfall / 2.54


def interpolate_value(
    first,
    second,
    fraction: float,
):

    if first is None:
        return None

    if fraction == 0:
        return first

    if second is None:
        return None

    return first + (second - first) * fraction


class OpenMeteoClient:
    """Batch weather forecast adapter with caching."""

    def __init__(
        self,
        client: httpx.Client,
    ):
        self.client = client

        self.base_url = settings.OPEN_METEO_BASE_URL.rstrip("/")

        self.batch_size = BATCH_SIZE

        self.cache_timeout = settings.CACHE_TIMEOUT_SECONDS

        self.stats = {
            "requested_locations": 0,
            "unique_locations": 0,
            "cache_hits": 0,
            "cache_misses": 0,
            "provider_requests": 0,
        }

    def _cache_key(
        self,
        coordinates: tuple[float, float],
        forecast_date: str,
    ) -> str:

        latitude, longitude = coordinates

        identity = (
            f"{self.base_url}:"
            f"{forecast_date}:"
            f"{FORECAST_DAYS}:"
            f"{','.join(HOURLY_VARIABLES)}:"
            f"{latitude:.5f}:"
            f"{longitude:.5f}"
        )

        digest = sha256(identity.encode("utf-8")).hexdigest()

        return f"weather:open-meteo:" f"{CACHE_VERSION}:{digest}"

    def _request_batch(
        self,
        coordinates: list[tuple[float, float]],
    ) -> list[dict]:

        params = {
            "latitude": ",".join(str(lat) for lat, _ in coordinates),
            "longitude": ",".join(str(lon) for _, lon in coordinates),
            "hourly": ",".join(HOURLY_VARIABLES),
            "timezone": "GMT",
            "forecast_days": FORECAST_DAYS,
            "wind_speed_unit": "mph",
            "temperature_unit": "fahrenheit",
            "precipitation_unit": "mm",
        }

        self.stats["provider_requests"] += 1

        try:

            response = self.client.get(
                f"{self.base_url}/forecast",
                params=params,
            )

        except httpx.TimeoutException:

            raise WeatherError(
                "Weather provider timed out.",
                "weather_provider_timeout",
                504,
            ) from None

        except httpx.RequestError:

            raise WeatherError(
                "Weather provider is unavailable.",
                "weather_provider_unavailable",
                503,
            ) from None

        if response.status_code == 429:

            raise WeatherError(
                "Weather provider usage limit reached.",
                "weather_provider_rate_limited",
                503,
            )

        if response.status_code != 200:

            raise WeatherError(
                "Weather provider rejected the request.",
                "weather_provider_error",
                502,
            )

        try:

            payload = response.json()

            if isinstance(payload, dict):
                payload = [payload]

            if not isinstance(payload, list):
                raise ValueError("Invalid payload type")

            if len(payload) != len(coordinates):
                raise ValueError("Forecast location count mismatch")

            return payload

        except ValueError:

            raise WeatherError(
                "Invalid weather provider response.",
                "invalid_weather_response",
            ) from None

    def _normalize_forecast(
        self,
        payload: dict,
        coordinates: tuple[float, float],
    ) -> dict:

        try:

            if payload["utc_offset_seconds"] != 0:
                raise ValueError("Unexpected timezone")

            hourly = payload["hourly"]
            units = payload["hourly_units"]

            timestamps = [parse_utc(value) for value in hourly["time"]]

            count = len(timestamps)

            if count == 0:
                raise ValueError("Empty forecast")

            if any(
                value.minute or value.second or value.microsecond
                for value in timestamps
            ):
                raise ValueError("Invalid hourly timestamps")

            for first, second in zip(
                timestamps,
                timestamps[1:],
            ):

                if second - first != timedelta(hours=1):
                    raise ValueError("Non-contiguous forecast")

            for variable in HOURLY_VARIABLES:

                if units.get(variable) != (EXPECTED_UNITS[variable]):
                    raise ValueError(f"Unexpected unit: {variable}")

                if len(hourly[variable]) != count:
                    raise ValueError("Forecast array length mismatch")

            grid_latitude = float(payload["latitude"])

            grid_longitude = float(payload["longitude"])

            if not (-90 <= grid_latitude <= 90 and -180 <= grid_longitude <= 180):
                raise ValueError("Invalid weather grid coordinates")

            records = {}

            for index, timestamp in enumerate(timestamps):

                records[format_utc(timestamp)] = {
                    "wind_speed_mph": valid_number(
                        hourly["wind_speed_10m"][index],
                        nonnegative=True,
                    ),
                    "wind_gust_mph": valid_number(
                        hourly["wind_gusts_10m"][index],
                        nonnegative=True,
                    ),
                    "rain_in_per_hour": rain_inches(
                        hourly["rain"][index],
                        hourly["showers"][index],
                    ),
                    "snow_in_per_hour": snow_inches(
                        hourly["snowfall"][index],
                    ),
                    "temperature_f": valid_number(
                        hourly["temperature_2m"][index],
                    ),
                    "weather_code": valid_number(
                        hourly["weather_code"][index],
                        nonnegative=True,
                    ),
                    "precipitation_probability": (
                        valid_number(
                            hourly["precipitation_probability"][index],
                            nonnegative=True,
                        )
                    ),
                }

            return {
                "source": "Open-Meteo",
                "latitude": coordinates[0],
                "longitude": coordinates[1],
                "grid_latitude": grid_latitude,
                "grid_longitude": grid_longitude,
                "fetched_at": format_utc(utc_now()),
                "forecast_start": format_utc(timestamps[0]),
                "forecast_end": format_utc(timestamps[-1]),
                "hourly": records,
            }

        except (
            KeyError,
            TypeError,
            ValueError,
            IndexError,
            AttributeError,
            OverflowError,
        ):

            raise WeatherError(
                "Weather provider returned incomplete " "or invalid forecast data.",
                "invalid_forecast_data",
            ) from None

    def fetch_forecasts(
        self,
        coordinates: list[tuple[float, float]],
    ) -> dict:

        self.stats = {
            "requested_locations": len(coordinates),
            "unique_locations": 0,
            "cache_hits": 0,
            "cache_misses": 0,
            "provider_requests": 0,
        }

        unique_coordinates = list(
            dict.fromkeys(coordinate_key(lat, lon) for lat, lon in coordinates)
        )

        self.stats["unique_locations"] = len(unique_coordinates)

        if not unique_coordinates:
            return {}

        forecast_date = utc_now().date().isoformat()

        cache_keys = {
            coordinate: self._cache_key(
                coordinate,
                forecast_date,
            )
            for coordinate in unique_coordinates
        }

        cached = cache.get_many(list(cache_keys.values()))

        forecasts = {}
        missing = []

        for coordinate in unique_coordinates:

            key = cache_keys[coordinate]

            if key in cached:

                forecasts[coordinate] = cached[key]

                self.stats["cache_hits"] += 1

            else:

                missing.append(coordinate)

                self.stats["cache_misses"] += 1

        for index in range(
            0,
            len(missing),
            self.batch_size,
        ):

            batch = missing[index : index + self.batch_size]

            payloads = self._request_batch(batch)

            cache_entries = {}

            for coordinate, payload in zip(
                batch,
                payloads,
            ):

                forecast = self._normalize_forecast(
                    payload,
                    coordinate,
                )

                forecasts[coordinate] = forecast

                cache_entries[cache_keys[coordinate]] = forecast

            cache.set_many(
                cache_entries,
                timeout=self.cache_timeout,
            )

        return forecasts


def weather_at_eta(
    forecast: dict,
    eta,
) -> dict:
    """
    Resolve weather at a checkpoint's estimated arrival.

    Instantaneous variables are linearly interpolated.
    Preceding-hour variables use the enclosing hour's
    ending timestamp.
    """

    timestamp = parse_utc(eta)

    lower_hour = timestamp.replace(
        minute=0,
        second=0,
        microsecond=0,
    )

    fraction = (timestamp - lower_hour).total_seconds() / 3600

    upper_hour = lower_hour + timedelta(hours=1) if fraction > 0 else lower_hour

    hourly = forecast["hourly"]

    lower = hourly.get(
        format_utc(lower_hour),
        {},
    )

    upper = hourly.get(
        format_utc(upper_hour),
        {},
    )

    wind = interpolate_value(
        lower.get("wind_speed_mph"),
        upper.get("wind_speed_mph"),
        fraction,
    )

    temperature = interpolate_value(
        lower.get("temperature_f"),
        upper.get("temperature_f"),
        fraction,
    )

    rain = upper.get("rain_in_per_hour")
    snow = upper.get("snow_in_per_hour")

    required_values = {
        "wind_speed_mph": wind,
        "rain_in_per_hour": rain,
        "snow_in_per_hour": snow,
    }

    missing_fields = [
        field for field, value in required_values.items() if value is None
    ]

    return {
        "source": "Open-Meteo",
        "status": ("available" if not missing_fields else "unknown"),
        "eta": format_utc(timestamp),
        "forecast_hour": format_utc(upper_hour),
        "wind_speed_mph": wind,
        "wind_gust_mph": upper.get("wind_gust_mph"),
        "rain_in_per_hour": rain,
        "snow_in_per_hour": snow,
        "temperature_f": temperature,
        "weather_code": upper.get("weather_code"),
        "precipitation_probability": upper.get("precipitation_probability"),
        "missing_fields": missing_fields,
    }
