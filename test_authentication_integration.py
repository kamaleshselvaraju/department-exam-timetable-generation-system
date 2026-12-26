import uuid
import unittest
from unittest.mock import patch

import pymysql
import app as application
from werkzeug.security import generate_password_hash


TEST_DATABASE = "department_ci_test"
TEST_PASSWORD = "CI-Authentication-Only-2026!"

EXPECTED_TABLES = {
    "academic_settings",
    "classroom",
    "department_timetable",
    "exam_timetable",
    "faculty",
    "faculty_shift",
    "faculty_teaching_shift",
    "login_attempts",
    "student",
    "subject",
    "users",
}

ROLE_CONFIG = {
    "admin": {
        "endpoint": "/admin_login_check",
        "identifier_key": "username",
        "failure_message": "Invalid Username or Password",
    },
    "faculty": {
        "endpoint": "/faculty_login_check",
        "identifier_key": "email",
        "failure_message": "Invalid Email ID or Password",
    },
    "student": {
        "endpoint": "/student_login_api",
        "identifier_key": "register_number",
        "failure_message": "Invalid Register Number or Password",
    },
}


def connect_test_database():
    return pymysql.connect(
        host=application.HOST,
        user=application.USER,
        password=application.PASSWORD,
        port=int(application.PORT),
        database=TEST_DATABASE,
        charset="utf8mb4",
        cursorclass=pymysql.cursors.DictCursor,
        autocommit=False,
    )


class AuthenticationIntegrationTests(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        connection = connect_test_database()

        try:
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    SELECT TABLE_NAME
                    FROM information_schema.TABLES
                    WHERE TABLE_SCHEMA = %s
                    """,
                    (TEST_DATABASE,),
                )
                actual_tables = {
                    row["TABLE_NAME"] for row in cursor.fetchall()
                }

                if actual_tables != EXPECTED_TABLES:
                    raise RuntimeError(
                        "Unexpected test database table set. "
                        "Authentication integration tests stopped."
                    )
        finally:
            connection.close()

        cls.original_testing = application.app.config.get("TESTING", False)
        application.app.config["TESTING"] = True

        cls.connection_patch = patch.object(
            application,
            "get_connection",
            side_effect=connect_test_database,
        )
        cls.connection_patch.start()

    @classmethod
    def tearDownClass(cls):
        cls.connection_patch.stop()
        application.app.config["TESTING"] = cls.original_testing

    def setUp(self):
        self.token = uuid.uuid4().hex[:12].upper()

        self.admin_username = "ci_auth_admin_" + self.token.lower()
        self.faculty_email = (
            "ci_auth_" + self.token.lower() + "@example.invalid"
        )
        self.register_number = "CIAUTH" + self.token

        self.identifiers = {
            "admin": self.admin_username,
            "faculty": self.faculty_email,
            "student": self.register_number,
        }

        self.tracked_login_attempts = [
            (role, identifier)
            for role, identifier in self.identifiers.items()
        ]

        self.client = application.app.test_client()
        password_hash = generate_password_hash(TEST_PASSWORD)

        connection = connect_test_database()

        try:
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    INSERT INTO users
                        (username, password, role, session_version)
                    VALUES (%s, %s, 'Admin', 3)
                    """,
                    (self.admin_username, password_hash),
                )

                cursor.execute(
                    """
                    INSERT INTO faculty
                        (faculty_name, department, designation, password,
                         email, shift, must_change_password, session_version)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                    """,
                    (
                        "CI Authentication Faculty " + self.token,
                        "MCA1",
                        "Test Faculty",
                        password_hash,
                        self.faculty_email,
                        "Shift I",
                        0,
                        4,
                    ),
                )

                cursor.execute(
                    """
                    INSERT INTO student
                        (register_number, student_name, department,
                         semester, shift, password, must_change_password,
                         session_version)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                    """,
                    (
                        self.register_number,
                        "CI Authentication Student " + self.token,
                        "MCA1",
                        1,
                        "Shift I",
                        password_hash,
                        0,
                        5,
                    ),
                )

            connection.commit()

        except Exception:
            connection.rollback()
            raise

        finally:
            connection.close()

        self.accounts = {
            "admin": self.query_one(
                "SELECT * FROM users WHERE username = %s",
                (self.admin_username,),
            ),
            "faculty": self.query_one(
                "SELECT * FROM faculty WHERE email = %s",
                (self.faculty_email,),
            ),
            "student": self.query_one(
                "SELECT * FROM student WHERE register_number = %s",
                (self.register_number,),
            ),
        }

        for role, account in self.accounts.items():
            self.assertIsNotNone(
                account,
                "Synthetic " + role + " fixture was not created.",
            )

    def query_one(self, sql, params=()):
        connection = connect_test_database()

        try:
            with connection.cursor() as cursor:
                cursor.execute(sql, params)
                return cursor.fetchone()
        finally:
            connection.close()

    def login(self, role, identifier=None, password=None):
        config = ROLE_CONFIG[role]
        identifier = (
            self.identifiers[role] if identifier is None else identifier
        )

        self.tracked_login_attempts.append((role, identifier))

        payload = {
            config["identifier_key"]: identifier,
            "password": TEST_PASSWORD if password is None else password,
        }

        return self.client.post(
            config["endpoint"],
            json=payload,
        )

    def login_attempt(self, role, identifier):
        identifier_hash = application._login_identifier_hash(identifier)

        return self.query_one(
            """
            SELECT account_role, identifier_hash,
                   failed_attempts, locked_until
            FROM login_attempts
            WHERE account_role = %s AND identifier_hash = %s
            """,
            (role, identifier_hash),
        )

    def insert_login_attempt(
        self,
        role,
        identifier,
        failed_attempts,
        locked_until=None,
    ):
        self.tracked_login_attempts.append((role, identifier))
        identifier_hash = application._login_identifier_hash(identifier)
        connection = connect_test_database()

        try:
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    INSERT INTO login_attempts
                        (account_role, identifier_hash,
                         failed_attempts, locked_until)
                    VALUES (%s, %s, %s, %s)
                    """,
                    (
                        role,
                        identifier_hash,
                        failed_attempts,
                        locked_until,
                    ),
                )
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    def tearDown(self):
        connection = connect_test_database()

        try:
            with connection.cursor() as cursor:
                for role, identifier in set(self.tracked_login_attempts):
                    identifier_hash = application._login_identifier_hash(
                        identifier
                    )
                    cursor.execute(
                        """
                        DELETE FROM login_attempts
                        WHERE account_role = %s AND identifier_hash = %s
                        """,
                        (role, identifier_hash),
                    )

                cursor.execute(
                    "DELETE FROM users WHERE username = %s",
                    (self.admin_username,),
                )
                cursor.execute(
                    "DELETE FROM faculty WHERE email = %s",
                    (self.faculty_email,),
                )
                cursor.execute(
                    "DELETE FROM student WHERE register_number = %s",
                    (self.register_number,),
                )

            connection.commit()

        except Exception:
            connection.rollback()
            raise

        finally:
            connection.close()

    def test_successful_login_establishes_role_session(self):
        for role, config in ROLE_CONFIG.items():
            with self.subTest(role=role):
                response = self.login(role)
                payload = response.get_json()
                account = self.accounts[role]

                self.assertEqual(response.status_code, 200)

                expected_redirects = {
                    "admin": "/select_shift",
                    "faculty": "/faculty_dashboard",
                    "student": "/student_dashboard",
                }

                self.assertEqual(
                    payload.get("redirect"),
                    expected_redirects[role],
                )

                with self.client.session_transaction() as browser_session:
                    self.assertTrue(browser_session.permanent)

                    if role == "admin":
                        self.assertTrue(payload["success"])
                        self.assertEqual(
                            browser_session["admin_user_id"],
                            account["user_id"],
                        )
                        self.assertEqual(
                            browser_session["admin_session_version"], 3
                        )
                    elif role == "faculty":
                        self.assertEqual(payload["status"], "success")
                        self.assertEqual(
                            browser_session["faculty_id"],
                            account["faculty_id"],
                        )
                        self.assertEqual(
                            browser_session["faculty_session_version"], 4
                        )
                    else:
                        self.assertTrue(payload["success"])
                        self.assertEqual(
                            browser_session["student_id"],
                            account["student_id"],
                        )
                        self.assertEqual(
                            browser_session["student_session_version"], 5
                        )

                self.assertIsNone(
                    self.login_attempt(role, self.identifiers[role])
                )

    def test_invalid_password_records_one_failed_attempt_for_each_role(self):
        for role, config in ROLE_CONFIG.items():
            with self.subTest(role=role):
                response = self.login(role, password="Wrong-Password-2026!")

                self.assertEqual(response.status_code, 401)
                self.assertEqual(
                    response.get_json()["message"],
                    config["failure_message"],
                )

                attempt = self.login_attempt(
                    role,
                    self.identifiers[role],
                )

                self.assertIsNotNone(attempt)
                self.assertEqual(attempt["account_role"], role)
                self.assertEqual(attempt["failed_attempts"], 1)
                self.assertIsNone(attempt["locked_until"])

    def test_unknown_accounts_receive_generic_failure_response(self):
        for role, config in ROLE_CONFIG.items():
            with self.subTest(role=role):
                unknown_identifier = (
                    "unknown_" + self.token.lower()
                )

                if role == "faculty":
                    unknown_identifier += "@example.invalid"

                response = self.login(
                    role,
                    identifier=unknown_identifier,
                    password=TEST_PASSWORD,
                )

                self.assertEqual(response.status_code, 401)
                self.assertEqual(
                    response.get_json()["message"],
                    config["failure_message"],
                )

                attempt = self.login_attempt(role, unknown_identifier)
                self.assertIsNotNone(attempt)
                self.assertEqual(attempt["failed_attempts"], 1)

    def test_fifth_failed_attempt_locks_each_role_for_15_minutes(self):
        for role, config in ROLE_CONFIG.items():
            with self.subTest(role=role):
                identifier = self.identifiers[role]

                self.insert_login_attempt(
                    role,
                    identifier,
                    failed_attempts=4,
                )

                response = self.login(
                    role,
                    password="Wrong-Password-2026!",
                )

                self.assertEqual(response.status_code, 429)
                self.assertIn(
                    "15 minutes",
                    response.get_json()["message"],
                )

                attempt = self.login_attempt(role, identifier)

                self.assertEqual(attempt["failed_attempts"], 5)
                self.assertIsNotNone(attempt["locked_until"])

                lock_state = self.query_one(
                    """
                    SELECT locked_until > NOW() AS is_locked
                    FROM login_attempts
                    WHERE account_role = %s AND identifier_hash = %s
                    """,
                    (
                        role,
                        application._login_identifier_hash(identifier),
                    ),
                )

                self.assertEqual(int(lock_state["is_locked"]), 1)

                blocked_response = self.login(
                    role,
                    password=TEST_PASSWORD,
                )

                self.assertEqual(blocked_response.status_code, 429)

                unchanged_attempt = self.login_attempt(role, identifier)
                self.assertEqual(
                    unchanged_attempt["failed_attempts"],
                    5,
                )

                with self.client.session_transaction() as browser_session:
                    if role == "admin":
                        self.assertNotIn("admin_user_id", browser_session)
                    elif role == "faculty":
                        self.assertNotIn("faculty_id", browser_session)
                    else:
                        self.assertNotIn("student_id", browser_session)

    def test_successful_login_clears_previous_failed_attempts(self):
        for role in ROLE_CONFIG:
            with self.subTest(role=role):
                identifier = self.identifiers[role]

                self.insert_login_attempt(
                    role,
                    identifier,
                    failed_attempts=3,
                )

                response = self.login(role)

                self.assertEqual(response.status_code, 200)
                self.assertIsNone(
                    self.login_attempt(role, identifier)
                )

    def test_login_attempts_are_isolated_by_role(self):
        shared_identifier = self.register_number

        self.insert_login_attempt(
            "admin",
            shared_identifier,
            failed_attempts=3,
        )

        response = self.login(
            "student",
            identifier=shared_identifier,
            password="Wrong-Password-2026!",
        )

        self.assertEqual(response.status_code, 401)

        admin_attempt = self.login_attempt(
            "admin",
            shared_identifier,
        )
        student_attempt = self.login_attempt(
            "student",
            shared_identifier,
        )

        self.assertEqual(admin_attempt["failed_attempts"], 3)
        self.assertEqual(student_attempt["failed_attempts"], 1)

        self.assertEqual(
            admin_attempt["identifier_hash"],
            student_attempt["identifier_hash"],
        )

    def test_database_failure_returns_503_for_each_login_role(self):
        for role in ROLE_CONFIG:
            with self.subTest(role=role):
                with patch.object(
                    application,
                    "get_connection",
                    side_effect=pymysql.OperationalError(
                        2003,
                        "Simulated authentication database outage",
                    ),
                ):
                    response = self.login(role)

                self.assertEqual(response.status_code, 503)
                self.assertIn(
                    "Unable to complete login",
                    response.get_json()["message"],
                )

                with self.client.session_transaction() as browser_session:
                    self.assertNotIn("admin_user_id", browser_session)
                    self.assertNotIn("faculty_id", browser_session)
                    self.assertNotIn("student_id", browser_session)
    def test_expired_lock_resets_failure_counter_for_each_role(self):
        for role in ROLE_CONFIG:
            with self.subTest(role=role):
                identifier = self.identifiers[role]

                self.insert_login_attempt(
                    role,
                    identifier,
                    failed_attempts=5,
                    locked_until="2020-01-01 00:00:00",
                )

                response = self.login(
                    role,
                    password="Wrong-Password-2026!",
                )

                self.assertEqual(response.status_code, 401)

                attempt = self.login_attempt(role, identifier)
                self.assertEqual(attempt["failed_attempts"], 1)
                self.assertIsNone(attempt["locked_until"])

    def test_first_login_requires_password_change_for_faculty_and_student(self):
        connection = connect_test_database()

        try:
            with connection.cursor() as cursor:
                cursor.execute(
                    "UPDATE faculty SET must_change_password=1 WHERE email=%s",
                    (self.faculty_email,),
                )
                cursor.execute(
                    "UPDATE student SET must_change_password=1 WHERE register_number=%s",
                    (self.register_number,),
                )
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

        for role in ("faculty", "student"):
            with self.subTest(role=role):
                with self.client.session_transaction() as browser_session:
                    browser_session.clear()

                response = self.login(role)

                self.assertEqual(response.status_code, 200)
                payload = response.get_json()
                self.assertTrue(payload["must_change_password"])
                self.assertEqual(payload["redirect"], "/change_password")

                with self.client.session_transaction() as browser_session:
                    self.assertTrue(browser_session["must_change_password"])
