import os
import uuid
import unittest
from unittest.mock import patch

import pymysql
import app as application
from werkzeug.security import generate_password_hash


TEST_DATABASE = "department_ci_test"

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


class DatabaseIntegrationTests(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        # Refuse to run if the expected dedicated database is unavailable.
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
                        "Integration tests have been stopped."
                    )
        finally:
            connection.close()

        cls.original_get_connection = application.get_connection
        cls.connection_patch = patch.object(
            application,
            "get_connection",
            side_effect=connect_test_database,
        )
        cls.connection_patch.start()

        cls.password_patch = patch.dict(
            os.environ,
            {
                "FACULTY_INITIAL_PASSWORD": "CI-Test-Faculty-Only-2026!",
                "STUDENT_INITIAL_PASSWORD": "CI-Test-Student-Only-2026!",
            },
        )
        cls.password_patch.start()

        application.app.config["TESTING"] = True

    @classmethod
    def tearDownClass(cls):
        cls.password_patch.stop()
        cls.connection_patch.stop()
        application.get_connection = cls.original_get_connection

    def setUp(self):
        self.token = uuid.uuid4().hex[:12].upper()
        self.admin_username = "ci_admin_" + self.token.lower()

        self.faculty_email = None
        self.subject_code = None
        self.room_number = None
        self.register_number = None

        connection = connect_test_database()
        try:
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    INSERT INTO users
                        (username, password, role, session_version)
                    VALUES (%s, %s, %s, %s)
                    """,
                    (
                        self.admin_username,
                        generate_password_hash("CI-TEST-ONLY-NOT-REAL"),
                        "Admin",
                        0,
                    ),
                )
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

        self.client = application.app.test_client()

        with self.client.session_transaction() as session:
            session["admin"] = self.admin_username
            session["admin_user_id"] = self.get_admin_id()
            session["admin_session_version"] = 0
            session["admin_shift"] = "Shift I"

    def get_admin_id(self):
        connection = connect_test_database()
        try:
            with connection.cursor() as cursor:
                cursor.execute(
                    "SELECT user_id FROM users WHERE username = %s",
                    (self.admin_username,),
                )
                row = cursor.fetchone()
                if not row:
                    raise RuntimeError("Synthetic test admin was not created.")
                return row["user_id"]
        finally:
            connection.close()

    def query_one(self, sql, params):
        connection = connect_test_database()
        try:
            with connection.cursor() as cursor:
                cursor.execute(sql, params)
                return cursor.fetchone()
        finally:
            connection.close()

    def create_faculty(self):
        self.faculty_email = (
            "ci_" + self.token.lower() + "@example.invalid"
        )

        response = self.client.post(
            "/add_faculty",
            json={
                "faculty_name": "CI Test Faculty " + self.token,
                "department": "MCA",
                "designation": "Test Faculty",
                "email": self.faculty_email,
            },
        )

        self.assertEqual(response.status_code, 200, response.get_data(as_text=True))

        faculty = self.query_one(
            "SELECT * FROM faculty WHERE email = %s",
            (self.faculty_email,),
        )
        self.assertIsNotNone(faculty)
        return faculty

    def tearDown(self):
        # Delete only records carrying this test's unique identifiers.
        connection = connect_test_database()
        try:
            with connection.cursor() as cursor:

                if self.subject_code:
                    cursor.execute(
                        "DELETE FROM subject WHERE subject_code = %s",
                        (self.subject_code,),
                    )

                if self.register_number:
                    cursor.execute(
                        "DELETE FROM student WHERE register_number = %s",
                        (self.register_number,),
                    )

                if self.room_number:
                    cursor.execute(
                        "DELETE FROM classroom WHERE room_number = %s",
                        (self.room_number,),
                    )

                if self.faculty_email:
                    cursor.execute(
                        "SELECT faculty_id FROM faculty WHERE email = %s",
                        (self.faculty_email,),
                    )
                    faculty = cursor.fetchone()

                    if faculty:
                        faculty_id = faculty["faculty_id"]
                        cursor.execute(
                            "DELETE FROM faculty_teaching_shift WHERE faculty_id = %s",
                            (faculty_id,),
                        )
                        cursor.execute(
                            "DELETE FROM faculty_shift WHERE faculty_id = %s",
                            (faculty_id,),
                        )
                        cursor.execute(
                            "DELETE FROM faculty WHERE faculty_id = %s",
                            (faculty_id,),
                        )

                cursor.execute(
                    "DELETE FROM users WHERE username = %s",
                    (self.admin_username,),
                )

            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    def test_add_faculty_creates_account_and_shift_memberships(self):
        faculty = self.create_faculty()

        self.assertEqual(faculty["department"], "MCA")
        self.assertEqual(faculty["shift"], "Shift I")
        self.assertEqual(faculty["must_change_password"], 1)
        self.assertTrue(faculty["password"])

        membership = self.query_one(
            """
            SELECT faculty_id
            FROM faculty_shift
            WHERE faculty_id = %s AND shift = %s
            """,
            (faculty["faculty_id"], "Shift I"),
        )
        teaching = self.query_one(
            """
            SELECT faculty_id
            FROM faculty_teaching_shift
            WHERE faculty_id = %s AND shift = %s
            """,
            (faculty["faculty_id"], "Shift I"),
        )

        self.assertIsNotNone(membership)
        self.assertIsNotNone(teaching)

    def test_add_subject_assigns_teaching_faculty(self):
        faculty = self.create_faculty()
        self.subject_code = "CI" + self.token

        response = self.client.post(
            "/add_subject",
            json={
                "subject_code": self.subject_code,
                "subject_name": "CI Integration Test Subject",
                "department": "MCA1",
                "semester": "1",
                "faculty_id": faculty["faculty_id"],
                "weekly_periods": 4,
            },
        )

        self.assertEqual(response.status_code, 200, response.get_data(as_text=True))

        subject = self.query_one(
            "SELECT * FROM subject WHERE subject_code = %s",
            (self.subject_code,),
        )

        self.assertIsNotNone(subject)
        self.assertEqual(subject["faculty_id"], faculty["faculty_id"])
        self.assertEqual(subject["department"], "MCA1")
        self.assertEqual(subject["semester"], 1)
        self.assertEqual(subject["weekly_periods"], 4)
        self.assertEqual(subject["shift"], "Shift I")

    def test_add_classroom_creates_record(self):
        self.room_number = "CI" + self.token

        response = self.client.post(
            "/add_room",
            json={
                "room_number": self.room_number,
                "room_name": "CI Integration Test Lab",
                "room_type": "Lab",
                "capacity": 30,
            },
        )

        self.assertEqual(response.status_code, 200, response.get_data(as_text=True))

        room = self.query_one(
            "SELECT * FROM classroom WHERE room_number = %s AND shift = %s",
            (self.room_number, "Shift I"),
        )

        self.assertIsNotNone(room)
        self.assertEqual(room["room_type"], "Lab")
        self.assertEqual(room["capacity"], 30)

    def test_add_student_creates_account_with_password_change_required(self):
        self.register_number = "CI" + self.token

        response = self.client.post(
            "/add_student",
            json={
                "register_number": self.register_number,
                "student_name": "CI Integration Test Student",
                "department": "MCA",
                "semester": 1,
            },
        )

        self.assertEqual(response.status_code, 200, response.get_data(as_text=True))

        student = self.query_one(
            "SELECT * FROM student WHERE register_number = %s",
            (self.register_number,),
        )

        self.assertIsNotNone(student)
        self.assertEqual(student["department"], "MCA")
        self.assertEqual(student["semester"], 1)
        self.assertEqual(student["shift"], "Shift I")
        self.assertEqual(student["must_change_password"], 1)
        self.assertTrue(student["password"])

    def test_duplicate_student_register_number_is_rejected(self):
        self.register_number = "CI" + self.token

        payload = {
            "register_number": self.register_number,
            "student_name": "CI Duplicate Test Student",
            "department": "MCA",
            "semester": 1,
        }

        first_response = self.client.post("/add_student", json=payload)
        self.assertEqual(
            first_response.status_code,
            200,
            first_response.get_data(as_text=True),
        )

        second_response = self.client.post("/add_student", json=payload)

        self.assertEqual(second_response.status_code, 409)
        self.assertIn(
            "already exists",
            second_response.get_json()["message"].lower(),
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)
