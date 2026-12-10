from rest_framework.decorators import api_view
from rest_framework.response import Response


@api_view(["GET"])
def health_check(request):
    """
    Lightweight application liveness endpoint.

    External provider availability is intentionally
    not checked as part of the liveness response.
    """
    return Response(
        {
            "status": "healthy",
            "service": "weatherroute-api",
            "version": "1.0.0",
        }
    )