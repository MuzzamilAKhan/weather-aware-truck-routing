from rest_framework import status
from rest_framework.decorators import (
    api_view,
    throttle_classes,
)
from rest_framework.response import Response
from rest_framework.throttling import AnonRateThrottle

from .serializers import RouteRequestSerializer
from .services.tomtom import RoutingError, plan_routes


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

    serializer = RouteRequestSerializer(
        data=request.data,
    )

    serializer.is_valid(raise_exception=True)

    try:
        result = plan_routes(
            **serializer.validated_data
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

    return Response(
        result,
        status=status.HTTP_200_OK,
    )