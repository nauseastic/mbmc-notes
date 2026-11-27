from django.test import TestCase, override_settings
from rest_framework.test import APIClient

ORIGIN = "http://localhost:5173"


@override_settings(
    CORS_ALLOWED_ORIGINS=[ORIGIN],
    CORS_ALLOWED_ORIGIN_REGEXES=[],
)
class CorsTests(TestCase):
    def test_allowed_origin_gets_header(self):
        r = APIClient().get("/api/health", HTTP_ORIGIN=ORIGIN)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r["Access-Control-Allow-Origin"], ORIGIN)
        self.assertEqual(r["Access-Control-Expose-Headers"], "Content-Disposition")

    def test_disallowed_origin_gets_no_header(self):
        r = APIClient().get("/api/health", HTTP_ORIGIN="https://evil.example")
        self.assertEqual(r.status_code, 200)
        self.assertNotIn("Access-Control-Allow-Origin", r)

    def test_preflight_allows_authorization_header(self):
        r = APIClient().options(
            "/api/auth/login",
            HTTP_ORIGIN=ORIGIN,
            HTTP_ACCESS_CONTROL_REQUEST_METHOD="POST",
            HTTP_ACCESS_CONTROL_REQUEST_HEADERS="authorization,content-type",
        )
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r["Access-Control-Allow-Origin"], ORIGIN)
        self.assertIn("POST", r["Access-Control-Allow-Methods"])
        self.assertIn("authorization", r["Access-Control-Allow-Headers"].lower())
