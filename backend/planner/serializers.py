from django.utils import timezone
from django.utils.dateparse import parse_datetime

from rest_framework import serializers

from .services.checkpoints import SUPPORTED_INTERVALS


class AwareDateTimeField(serializers.DateTimeField):
    """Require an explicit timezone in departure timestamps."""

    def to_internal_value(self, value):
        if isinstance(value, str):
            try:
                parsed = parse_datetime(value)

            except ValueError:
                parsed = None

            if parsed is None or timezone.is_naive(parsed):
                raise serializers.ValidationError(
                    "Provide an ISO 8601 timestamp with "
                    "a timezone offset or UTC suffix."
                )

        return super().to_internal_value(value)


class RouteRequestSerializer(serializers.Serializer):
    """Validate truck route planning requests."""

    origin = serializers.CharField(
        min_length=2,
        max_length=200,
        trim_whitespace=True,
    )

    destination = serializers.CharField(
        min_length=2,
        max_length=200,
        trim_whitespace=True,
    )

    departure_time = AwareDateTimeField()

    sampling_interval_miles = serializers.ChoiceField(
        choices=sorted(SUPPORTED_INTERVALS),
        default=25,
    )

    include_weather = serializers.BooleanField(
        default=False,
    )

    load_weight_lbs = serializers.IntegerField(
        min_value=0,
        required=False,
    )

    def validate_departure_time(self, value):
        if value <= timezone.now():
            raise serializers.ValidationError("Departure time must be in the future.")

        return value

    def validate(self, attrs):
        origin = attrs["origin"].casefold()
        destination = attrs["destination"].casefold()

        if origin == destination:
            raise serializers.ValidationError(
                {
                    "destination": ("Destination must differ from origin."),
                }
            )

        return attrs
