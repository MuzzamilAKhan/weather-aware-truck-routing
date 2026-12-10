from django.test import SimpleTestCase
from django.urls import reverse


class TestHealthCheck(SimpleTestCase):

    def test_health_endpoint_returns_success(self):
        response = self.client.get(
            reverse("planner:health")
        )

        self.assertEqual(response.status_code, 200)

    def test_health_endpoint_response_contract(self):
        response = self.client.get(
            reverse("planner:health")
        )

        self.assertEqual(
            response.json(),
            {
                "status": "healthy",
                "service": "weatherroute-api",
                "version": "1.0.0",
            },
        )

    def test_health_endpoint_rejects_post_requests(self):
        response = self.client.post(
            reverse("planner:health"),
            data={},
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 405)

    def test_health_endpoint_returns_json(self):
        response = self.client.get(
            reverse("planner:health")
        )

        self.assertIn(
            "application/json",
            response["Content-Type"],
        )