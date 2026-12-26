import unittest
from unittest.mock import patch

import pymysql
import app as application


ROLE_FIXTURES = {
    "admin": {
        "session": {
            "admin": "ci-session-admin",
            "admin_user_id": 101,
            "admin_session_version": 7,
        },
        "version_key": "admin_session_version",
        "account_id": 101,
        "account_key": "user_id",
        "table": "users",
        "login_path": "/admin_login",
        "success_path": "/select_shift",
        "validation_row": {
            "user_id": 101,
            "session_version": 7,
            "must_change_password": 0,
        },
    },
    "faculty": {
        "session": {
            "faculty_id": 201,
            "faculty_session_version": 7,
        },
        "version_key": "faculty_session_version",
        "account_id": 201,
        "account_key": "faculty_id",
        "table": "faculty",
        "login_path": "/faculty_login",
        "success_path": "/faculty_dashboard",
        "validation_row": {
            "faculty_id": 201,
            "faculty_name": "CI Session Faculty",
            "department": "MCA1",
            "must_change_password": 0,
            "session_version": 7,
        },
    },
    "student": {
        "session": {
            "student_id": 301,
            "student_session_version": 7,
        },
        "version_key": "student_session_version",
        "account_id": 301,
        "account_key": "student_id",
        "table": "student",
        "login_path": "/student_login",
        "success_path": "/student_dashboard",
        "validation_row": {
            "student_id": 301,
            "student_name": "CI Session Student",
            "register_number": "CI-SESSION-301",
            "department": "MCA1",
            "semester": 1,
            "shift": "Shift I",
            "must_change_password": 0,
            "session_version": 7,
        },
    },
}


class FakeCursor:
    def __init__(self, connection):
        self.connection = connection

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        return False

    def execute(self, sql, params=None):
        self.connection.executed.append((sql, params))

    def fetchone(self):
        return self.connection.fetchone_result


class FakeConnection:
    def __init__(self, fetchone_result=None):
        self.fetchone_result = fetchone_result
        self.executed = []
        self.commits = 0
        self.rollbacks = 0
        self.closed = False

    def cursor(self):
        return FakeCursor(self)

    def commit(self):
        self.commits += 1

    def rollback(self):
        self.rollbacks += 1

    def close(self):
        self.closed = True


class SessionLifecycleSecurityTests(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.previous_testing = application.app.config.get("TESTING", False)
        application.app.config["TESTING"] = True

    @classmethod
    def tearDownClass(cls):
        application.app.config["TESTING"] = cls.previous_testing

    def setUp(self):
        self.client = application.app.test_client()

        self.connection_guard = patch.object(
            application,
            "get_connection",
            side_effect=AssertionError(
                "Unexpected database access in isolated session tests."
            ),
        )
        self.connection_guard.start()
        self.addCleanup(self.connection_guard.stop)

    def set_role_session(self, role, version=7):
        fixture = ROLE_FIXTURES[role]
        values = dict(fixture["session"])
        values[fixture["version_key"]] = version

        with self.client.session_transaction() as browser_session:
            browser_session.clear()
            browser_session.update(values)

    def make_account_row(self, role, version=7, must_change=0):
        row = dict(ROLE_FIXTURES[role]["validation_row"])
        row["session_version"] = version

        if role == "admin":
            row.pop("must_change_password", None)
        else:
            row["must_change_password"] = must_change

        return row

    def assert_session_cleared(self):
        with self.client.session_transaction() as browser_session:
            self.assertEqual(dict(browser_session), {})


    def test_matching_session_version_allows_request_for_each_role(self):
        for role in ROLE_FIXTURES:
            with self.subTest(role=role):
                self.set_role_session(role)
                connection = FakeConnection(self.make_account_row(role))

                with patch.object(
                    application,
                    "get_connection",
                    return_value=connection,
                ):
                    response = self.client.get("/")

                self.assertEqual(response.status_code, 200)
                self.assertTrue(connection.closed)

                with self.client.session_transaction() as browser_session:
                    self.assertEqual(
                        browser_session[ROLE_FIXTURES[role]["version_key"]],
                        7,
                    )

    def test_stale_session_version_rejects_api_and_clears_session(self):
        for role in ROLE_FIXTURES:
            with self.subTest(role=role):
                self.set_role_session(role)
                connection = FakeConnection(
                    self.make_account_row(role, version=8)
                )

                with patch.object(
                    application,
                    "get_connection",
                    return_value=connection,
                ):
                    response = self.client.post(
                        "/set_admin_shift",
                        json={"shift": "Shift I"},
                    )

                self.assertEqual(response.status_code, 401)
                self.assertEqual(
                    response.get_json()["message"],
                    "Your session has expired. Please log in again.",
                )
                self.assertTrue(connection.closed)
                self.assert_session_cleared()

    def test_missing_account_rejects_api_and_clears_session(self):
        for role in ROLE_FIXTURES:
            with self.subTest(role=role):
                self.set_role_session(role)
                connection = FakeConnection(None)

                with patch.object(
                    application,
                    "get_connection",
                    return_value=connection,
                ):
                    response = self.client.post(
                        "/set_admin_shift",
                        json={"shift": "Shift I"},
                    )

                self.assertEqual(response.status_code, 401)
                self.assertEqual(
                    response.get_json()["message"],
                    "Your session has expired. Please log in again.",
                )
                self.assertTrue(connection.closed)
                self.assert_session_cleared()

    def test_stale_browser_session_redirects_to_role_login(self):
        for role, fixture in ROLE_FIXTURES.items():
            with self.subTest(role=role):
                self.set_role_session(role)
                connection = FakeConnection(
                    self.make_account_row(role, version=8)
                )

                with patch.object(
                    application,
                    "get_connection",
                    return_value=connection,
                ):
                    response = self.client.get("/")

                self.assertEqual(response.status_code, 302)
                self.assertTrue(
                    response.location.endswith(fixture["login_path"])
                )
                self.assert_session_cleared()

    def test_password_change_required_redirects_faculty_and_student(self):
        for role in ("faculty", "student"):
            with self.subTest(role=role):
                self.set_role_session(role)
                connection = FakeConnection(
                    self.make_account_row(role, must_change=1)
                )

                with patch.object(
                    application,
                    "get_connection",
                    return_value=connection,
                ):
                    response = self.client.get("/")

                self.assertEqual(response.status_code, 302)
                self.assertTrue(
                    response.location.endswith("/change_password")
                )
                self.assertTrue(connection.closed)

    def test_password_change_page_is_allowed_when_change_is_required(self):
        for role in ("faculty", "student"):
            with self.subTest(role=role):
                self.set_role_session(role)
                connection = FakeConnection(
                    self.make_account_row(role, must_change=1)
                )

                with patch.object(
                    application,
                    "get_connection",
                    return_value=connection,
                ):
                    response = self.client.get("/change_password")

                self.assertEqual(response.status_code, 200)
                self.assertTrue(connection.closed)

    def test_general_logout_invalidates_session_for_each_role(self):
        for role, fixture in ROLE_FIXTURES.items():
            with self.subTest(role=role):
                self.set_role_session(role)

                validation_connection = FakeConnection(
                    self.make_account_row(role)
                )
                logout_connection = FakeConnection()

                with patch.object(
                    application,
                    "get_connection",
                    side_effect=[
                        validation_connection,
                        logout_connection,
                    ],
                ):
                    response = self.client.post("/logout")

                self.assertEqual(response.status_code, 302)
                self.assertTrue(response.location.endswith("/"))

                self.assertEqual(len(logout_connection.executed), 1)
                sql, params = logout_connection.executed[0]
                normalized_sql = " ".join(sql.lower().split())

                self.assertIn(
                    f"update {fixture['table']} set session_version=session_version+1",
                    normalized_sql,
                )
                self.assertIn(f"where {fixture['account_key']}=%s", normalized_sql)
                self.assertEqual(params, (fixture["account_id"],))
                self.assertEqual(logout_connection.commits, 1)
                self.assertEqual(logout_connection.rollbacks, 0)
                self.assertTrue(validation_connection.closed)
                self.assertTrue(logout_connection.closed)
                self.assert_session_cleared()

    def test_student_logout_invalidates_student_session(self):
        role = "student"
        fixture = ROLE_FIXTURES[role]
        self.set_role_session(role)

        validation_connection = FakeConnection(self.make_account_row(role))
        logout_connection = FakeConnection()

        with patch.object(
            application,
            "get_connection",
            side_effect=[
                validation_connection,
                logout_connection,
            ],
        ):
            response = self.client.post("/student_logout")

        self.assertEqual(response.status_code, 302)
        self.assertTrue(response.location.endswith("/"))

        sql, params = logout_connection.executed[0]
        normalized_sql = " ".join(sql.lower().split())

        self.assertIn("update student set session_version=session_version+1", normalized_sql)
        self.assertIn("where student_id=%s", normalized_sql)
        self.assertEqual(params, (fixture["account_id"],))
        self.assertEqual(logout_connection.commits, 1)
        self.assertTrue(validation_connection.closed)
        self.assertTrue(logout_connection.closed)
        self.assert_session_cleared()

    def test_session_validation_database_error_returns_503(self):
        self.set_role_session("admin")

        with patch.object(
            application,
            "get_connection",
            side_effect=pymysql.OperationalError(
                2003,
                "Simulated authentication database outage",
            ),
        ):
            response = self.client.get("/")

        self.assertEqual(response.status_code, 503)
        self.assertEqual(
            response.get_json()["message"],
            "Authentication service is temporarily unavailable. Please retry.",
        )

    def test_logout_clears_session_when_database_update_fails(self):
        self.set_role_session("admin")
        validation_connection = FakeConnection(
            self.make_account_row("admin")
        )

        class CommitFailingConnection(FakeConnection):
            def commit(self):
                raise pymysql.OperationalError(
                    2000,
                    "Simulated logout commit failure",
                )

        logout_connection = CommitFailingConnection()

        with patch.object(
            application,
            "get_connection",
            side_effect=[
                validation_connection,
                logout_connection,
            ],
        ):
            response = self.client.post("/logout")

        self.assertEqual(response.status_code, 302)
        self.assertEqual(logout_connection.rollbacks, 1)
        self.assertTrue(validation_connection.closed)
        self.assertTrue(logout_connection.closed)
        self.assert_session_cleared()
    def test_successful_password_change_updates_session_version_for_each_role(self):
        for role, fixture in ROLE_FIXTURES.items():
            with self.subTest(role=role):
                self.set_role_session(role)

                validation_connection = FakeConnection(
                    self.make_account_row(role)
                )
                password_connection = FakeConnection({
                    "password": "ci-old-password-hash",
                    "session_version": 7,
                })

                with patch.object(
                    application,
                    "check_password_hash",
                    return_value=True,
                ), patch.object(
                    application,
                    "generate_password_hash",
                    return_value="ci-new-password-hash",
                ), patch.object(
                    application,
                    "get_connection",
                    side_effect=[
                        validation_connection,
                        password_connection,
                    ],
                ):
                    response = self.client.post(
                        "/change_password",
                        data={
                            "current_password": "OldPass123!",
                            "new_password": "NewPass123!",
                            "confirm_password": "NewPass123!",
                        },
                    )

                self.assertEqual(response.status_code, 302)
                self.assertTrue(
                    response.location.endswith(fixture["success_path"])
                )

                self.assertEqual(len(password_connection.executed), 2)

                sql, params = password_connection.executed[-1]
                normalized_sql = " ".join(sql.lower().split())

                self.assertIn(
                    f"update {fixture['table']} set password=%s",
                    normalized_sql,
                )
                self.assertIn(
                    f"where {fixture['account_key']}=%s",
                    normalized_sql,
                )
                self.assertEqual(
                    params,
                    ("ci-new-password-hash", fixture["account_id"]),
                )
                self.assertEqual(password_connection.commits, 1)
                self.assertTrue(password_connection.closed)
                self.assertTrue(validation_connection.closed)

                with self.client.session_transaction() as browser_session:
                    self.assertEqual(
                        browser_session[fixture["version_key"]],
                        8,
                    )
                    self.assertFalse(
                        browser_session["must_change_password"]
                    )

    def test_incorrect_current_password_does_not_update_account(self):
        for role, fixture in ROLE_FIXTURES.items():
            with self.subTest(role=role):
                self.set_role_session(role)

                validation_connection = FakeConnection(
                    self.make_account_row(role)
                )
                password_connection = FakeConnection({
                    "password": "ci-existing-password-hash",
                    "session_version": 7,
                })

                with patch.object(
                    application,
                    "check_password_hash",
                    return_value=False,
                ), patch.object(
                    application,
                    "get_connection",
                    side_effect=[
                        validation_connection,
                        password_connection,
                    ],
                ):
                    response = self.client.post(
                        "/change_password",
                        data={
                            "current_password": "WrongPass123!",
                            "new_password": "NewPass123!",
                            "confirm_password": "NewPass123!",
                        },
                    )

                self.assertEqual(response.status_code, 400)
                self.assertEqual(len(password_connection.executed), 1)
                self.assertEqual(password_connection.commits, 0)
                self.assertTrue(password_connection.closed)

                with self.client.session_transaction() as browser_session:
                    self.assertEqual(
                        browser_session[fixture["version_key"]],
                        7,
                    )
