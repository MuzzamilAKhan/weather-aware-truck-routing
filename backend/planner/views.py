from rest_framework import status
from rest_framework.decorators import (
    api_view,
    throttle_classes,
)
from rest_framework.response import Response
from rest_framework.throttling import AnonRateThrottle

from .serializers import RouteRequestSerializer
from .services.checkpoints import (
    CheckpointError,
    sample_route,
)
from .services.tomtom import (
    RoutingError,
    plan_routes,
)


class RoutePlanningThrottle(AnonRateThrottle):
    scope = "route_planning"
    rate = "10/min"


@api_view(["GET"])
def health_check(request):
    """
    Lightweight application liveness endpoint.
    """
    return Response(
        {
            "status": "healthy",
            "service": "weatherroute-api",
            "version": "1.0.0",
        }
    )


@api_view(["POST"])
@throttle_classes([RoutePlanningThrottle])
def calculate_routes(request):
    """
    Calculate truck routes and generate distance-based
    checkpoints with estimated arrival timestamps.
    """

    serializer = RouteRequestSerializer(
        data=request.data,
    )

    serializer.is_valid(raise_exception=True)

    data = serializer.validated_data
    interval = data["sampling_interval_miles"]

    try:
        result = plan_routes(
            origin=data["origin"],
            destination=data["destination"],
            departure_time=data["departure_time"],
        )

        for route in result["routes"]:
            checkpoints = sample_route(
                route,
                interval,
            )

            route["checkpoints"] = checkpoints
            route["checkpoint_count"] = len(checkpoints)

        result["sampling_interval_miles"] = interval

        result["total_checkpoints"] = sum(
            route["checkpoint_count"]
            for route in result["routes"]
        )

    except RoutingError as exc:
        return Response(
            {
                "error": {
                    "code": exc.code,
                    "message": exc.message,
                }
            },
            status=exc.status_code,
        )

    except CheckpointError:
        return Response(
            {
                "error": {
                    "code": "checkpoint_generation_failed",
                    "message": (
                        "Route checkpoint data could "
                        "not be calculated reliably."
                    ),
                }
            },
            status=status.HTTP_502_BAD_GATEWAY,
        )

    return Response(
        result,
        status=status.HTTP_200_OK,
    )