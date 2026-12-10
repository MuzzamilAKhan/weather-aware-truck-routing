from django.urls import path

from .views import calculate_routes, health_check


app_name = "planner"


urlpatterns = [
    path(
        "health/",
        health_check,
        name="health",
    ),
    path(
        "routes/",
        calculate_routes,
        name="routes",
    ),
]