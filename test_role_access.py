import unittest
from unittest.mock import patch

import app as application
from test_session_security import ROLE_FIXTURES


class FakeCursor:
    def __init__(self, connection):
        self.connection = connection
        self.closed = False

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        self.close()
        return False

    def execute(self, sql, params=None):
        self.connection.executed.append((sql, params))

    def fetchone(self):
        if not self.connection.rows:
            raise AssertionError("Unexpected database fetchone() call.")
        return self.connection.rows.pop(0)

    def close(self):
        self.closed = True


class FakeConnection:
    def __init__(self, *rows):
        self.rows = list(rows)
        self.executed = []
        self.closed = False

    def cursor(self):
        return FakeCursor(self)

    def close(self):
        self.closed = True


class RoleBasedAccessTests(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.previous_testing = application.app.config.get("TESTING", False)
        application.app.config["TESTING"] = True

    @classmethod
    def tearDownClass(cls):
        application.app.config["TESTING"] = cls.previous_testing

    def setUp(self):
        self.client = application.app.test_client()

    def set_role_session(self, role, admin_shift="Shift I"):
        fixture = ROLE_FIXTURES[role]
        values = dict(fixture["session"])

        if role == "admin" and admin_shift is not None:
            values["admin_shift"] = admin_shift

        with self.client.session_transaction() as browser_session:
            browser_session.clear()
            browser_session.update(values)

    def make_validation_row(self, role):
        row = dict(ROLE_FIXTURES[role]["validation_row"])
        row["session_version"] = 7

        if role == "admin":
            row.pop("must_change_password", None)
        else:
            row["must_change_password"] = 0

        return row

    def get_as(self, role, path, route_connection=None, admin_shift="Shift I"):
        self.set_role_session(role, admin_shift=admin_shift)

        validation_connection = FakeConnection(
            self.make_validation_row(role)
        )

        connections = [validation_connection]

        if route_connection is not None:
            connections.append(route_connection)

        with patch.object(
            application,
            "get_connection",
            side_effect=connections,
        ):
            response = self.client.get(path)

        self.assertTrue(validation_connection.closed)

        if route_connection is not None:
            self.assertTrue(route_connection.closed)

        return response

    def test_each_role_can_open_own_dashboard(self):
        dashboard_paths = {
            "admin": "/dashboard",
            "faculty": "/faculty_dashboard",
            "student": "/student_dashboard",
        }

        for role, path in dashboard_paths.items():
            with self.subTest(role=role):
                response = self.get_as(role, path)
                self.assertEqual(response.status_code, 200)

    def test_dashboard_pages_reject_other_roles(self):
        dashboard_paths = {
            "admin": ("/dashboard", "/admin_login"),
            "faculty": ("/faculty_dashboard", "/faculty_login"),
            "student": ("/student_dashboard", "/student_login"),
        }

        for current_role in ROLE_FIXTURES:
            for target_role, (path, login_path) in dashboard_paths.items():
                if current_role == target_role:
                    continue

                with self.subTest(
                    current_role=current_role,
                    target_role=target_role,
                ):
                    response = self.get_as(current_role, path)

                    self.assertEqual(response.status_code, 302)
                    self.assertTrue(
                        response.location.endswith(login_path),
                        response.location,
                    )

    def test_dashboard_apis_reject_other_roles(self):
        api_paths = {
            "admin": "/dashboard_count",
            "faculty": "/get_faculty_dashboard",
            "student": "/get_student_dashboard",
        }

        for current_role in ROLE_FIXTURES:
            for target_role, path in api_paths.items():
                if current_role == target_role:
                    continue

                with self.subTest(
                    current_role=current_role,
                    target_role=target_role,
                ):
                    response = self.get_as(current_role, path)
                    self.assertEqual(response.status_code, 401)

    def test_admin_dashboard_requires_shift_selection(self):
        for path, expected_status in (
            ("/dashboard", 302),
            ("/dashboard_count", 403),
        ):
            with self.subTest(path=path):
                response = self.get_as(
                    "admin",
                    path,
                    admin_shift=None,
                )

                self.assertEqual(response.status_code, expected_status)

                if path == "/dashboard":
                    self.assertTrue(
                        response.location.endswith("/select_shift")
                    )

    def test_each_role_can_access_own_dashboard_api(self):
        admin_counts = FakeConnection(
            {"total": 0},
            {"total": 0},
            {"total": 0},
            {"total": 0},
            {"total": 0},
            {"total": 0},
        )

        admin_response = self.get_as(
            "admin",
            "/dashboard_count",
            route_connection=admin_counts,
        )
        self.assertEqual(admin_response.status_code, 200)
        self.assertIsNotNone(admin_response.get_json())

        faculty_profile = {
            "faculty_name": "CI Session Faculty",
            "department": "MCA1",
            "email": "faculty@example.invalid",
            "designation": "Assistant Professor",
        }

        faculty_response = self.get_as(
            "faculty",
            "/get_faculty_dashboard",
            route_connection=FakeConnection(faculty_profile),
        )
        self.assertEqual(faculty_response.status_code, 200)
        self.assertEqual(
            faculty_response.get_json()["faculty_name"],
            "CI Session Faculty",
        )

        student_response = self.get_as(
            "student",
            "/get_student_dashboard",
        )
        self.assertEqual(student_response.status_code, 200)
        self.assertTrue(student_response.get_json()["success"])
        self.assertEqual(
            student_response.get_json()["student_name"],
            "CI Session Student",
        )


if __name__ == "__main__":
    unittest.main()
