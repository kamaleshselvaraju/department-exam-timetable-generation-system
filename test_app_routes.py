import unittest
from unittest.mock import patch

import app as application


class FlaskRouteSecurityTests(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        application.app.config["TESTING"] = True

    def setUp(self):
        self.client = application.app.test_client()

        # Prevent every test from connecting to MySQL.
        self.connection_guard = patch.object(
            application,
            "get_connection",
            side_effect=AssertionError(
                "Database connection attempted during isolated route tests."
            ),
        )
        self.connection_guard.start()
        self.addCleanup(self.connection_guard.stop)

    def test_homepage_loads(self):
        response = self.client.get("/")

        self.assertEqual(response.status_code, 200)

    def test_all_login_pages_load(self):
        routes = [
            "/admin_login",
            "/faculty_login",
            "/student_login",
        ]

        for route in routes:
            with self.subTest(route=route):
                response = self.client.get(route)
                self.assertEqual(response.status_code, 200)

    def test_security_headers_are_present(self):
        response = self.client.get("/")

        expected_headers = {
            "X-Content-Type-Options": "nosniff",
            "X-Frame-Options": "DENY",
            "Referrer-Policy": "strict-origin-when-cross-origin",
            "Permissions-Policy": (
                "camera=(), microphone=(), geolocation=()"
            ),
        }

        for header, expected_value in expected_headers.items():
            with self.subTest(header=header):
                self.assertEqual(
                    response.headers.get(header),
                    expected_value,
                )

        self.assertIn(
            "default-src 'self'",
            response.headers.get("Content-Security-Policy", ""),
        )

    def test_admin_dashboard_requires_login(self):
        response = self.client.get("/dashboard")

        self.assertEqual(response.status_code, 302)
        self.assertTrue(response.location.endswith("/admin_login"))

    def test_faculty_dashboard_requires_login(self):
        response = self.client.get("/faculty_dashboard")

        self.assertEqual(response.status_code, 302)
        self.assertTrue(response.location.endswith("/faculty_login"))

    def test_student_dashboard_requires_login(self):
        response = self.client.get("/student_dashboard")

        self.assertEqual(response.status_code, 302)
        self.assertTrue(response.location.endswith("/student_login"))

    def test_admin_api_requires_authentication(self):
        response = self.client.get("/dashboard_count")

        self.assertEqual(response.status_code, 401)
        self.assertEqual(
            response.get_json().get("message"),
            "Admin login required.",
        )

    def test_faculty_api_requires_authentication(self):
        response = self.client.get("/get_faculty_dashboard")

        self.assertEqual(response.status_code, 401)
        self.assertEqual(
            response.get_json().get("message"),
            "Faculty login required.",
        )

    def test_student_api_requires_authentication(self):
        response = self.client.get("/get_student_dashboard")

        self.assertEqual(response.status_code, 401)
        self.assertEqual(
            response.get_json().get("message"),
            "Student login required.",
        )

    def test_legacy_admin_session_without_user_id_is_cleared(self):
        with self.client.session_transaction() as session:
            session["admin"] = "synthetic-test-admin"

        response = self.client.get("/select_shift")

        self.assertEqual(response.status_code, 302)
        self.assertTrue(response.location.endswith("/admin_login"))

        with self.client.session_transaction() as session:
            self.assertNotIn("admin", session)

    def test_cross_origin_post_is_rejected(self):
        response = self.client.post(
            "/set_admin_shift",
            json={"shift": "Shift I"},
            headers={
                "Origin": "https://attacker.example",
            },
        )

        self.assertEqual(response.status_code, 403)
        self.assertFalse(response.get_json().get("success"))
        self.assertEqual(
            response.get_json().get("message"),
            "Cross-origin request rejected.",
        )

    def test_cross_site_fetch_is_rejected(self):
        response = self.client.post(
            "/set_admin_shift",
            json={"shift": "Shift I"},
            headers={
                "Sec-Fetch-Site": "cross-site",
            },
        )

        self.assertEqual(response.status_code, 403)
        self.assertFalse(response.get_json().get("success"))
        self.assertEqual(
            response.get_json().get("message"),
            "Cross-site request rejected.",
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)
