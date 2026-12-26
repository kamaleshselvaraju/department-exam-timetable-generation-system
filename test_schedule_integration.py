import os
import uuid
import unittest
from datetime import timedelta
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


class ScheduleDatabaseIntegrationTests(unittest.TestCase):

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
                        "Schedule integration tests have been stopped."
                    )
        finally:
            connection.close()

        cls.connection_patch = patch.object(
            application,
            "get_connection",
            side_effect=connect_test_database,
        )
        cls.connection_patch.start()

        cls.password_patch = patch.dict(
            os.environ,
            {
                "FACULTY_INITIAL_PASSWORD": "CI-Schedule-Faculty-Only-2026!",
                "STUDENT_INITIAL_PASSWORD": "CI-Schedule-Student-Only-2026!",
            },
        )
        cls.password_patch.start()

        cls.previous_testing = application.app.config.get("TESTING", False)
        application.app.config["TESTING"] = True

    @classmethod
    def tearDownClass(cls):
        cls.password_patch.stop()
        cls.connection_patch.stop()
        application.app.config["TESTING"] = cls.previous_testing

    def setUp(self):
        self.token = uuid.uuid4().hex[:12].upper()
        self.admin_username = "ci_sched_admin_" + self.token.lower()

        self.faculty_email = None
        self.room_numbers = []
        self.subject_codes = []
        self.academic_setting_id = None
        self.academic_year = None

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
                        generate_password_hash("CI-SCHEDULE-TEST-ONLY"),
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
        row = self.query_one(
            "SELECT user_id FROM users WHERE username = %s",
            (self.admin_username,),
        )
        if not row:
            raise RuntimeError("Synthetic schedule test admin was not created.")
        return row["user_id"]

    def query_one(self, sql, params=()):
        connection = connect_test_database()
        try:
            with connection.cursor() as cursor:
                cursor.execute(sql, params)
                return cursor.fetchone()
        finally:
            connection.close()

    def create_faculty(self):
        self.faculty_email = (
            "ci_sched_" + self.token.lower() + "@example.invalid"
        )

        response = self.client.post(
            "/add_faculty",
            json={
                "faculty_name": "CI Schedule Faculty " + self.token,
                "department": "MCA",
                "designation": "Test Faculty",
                "email": self.faculty_email,
            },
        )

        self.assertEqual(
            response.status_code,
            200,
            response.get_data(as_text=True),
        )

        faculty = self.query_one(
            "SELECT * FROM faculty WHERE email = %s",
            (self.faculty_email,),
        )
        self.assertIsNotNone(faculty)
        return faculty

    def create_room(self, suffix="A"):
        room_number = "CIS" + self.token + suffix
        self.room_numbers.append(room_number)

        response = self.client.post(
            "/add_room",
            json={
                "room_number": room_number,
                "room_name": "CI Schedule Test Room " + suffix,
                "room_type": "Classroom",
                "capacity": 40,
            },
        )

        self.assertEqual(
            response.status_code,
            200,
            response.get_data(as_text=True),
        )

        room = self.query_one(
            "SELECT * FROM classroom WHERE room_number = %s",
            (room_number,),
        )
        self.assertIsNotNone(room)
        return room

    def create_subject(
        self,
        faculty_id=None,
        suffix="A",
        department="MCA1",
        semester=1,
    ):
        subject_code = "CIS" + self.token + suffix
        self.subject_codes.append(subject_code)

        response = self.client.post(
            "/add_subject",
            json={
                "subject_code": subject_code,
                "subject_name": "CI Schedule Subject " + suffix,
                "department": department,
                "semester": str(semester),
                "faculty_id": faculty_id,
                "weekly_periods": 4,
            },
        )

        self.assertEqual(
            response.status_code,
            200,
            response.get_data(as_text=True),
        )

        subject = self.query_one(
            "SELECT * FROM subject WHERE subject_code = %s",
            (subject_code,),
        )
        self.assertIsNotNone(subject)
        return subject

    def create_academic_setting(self):
        if self.academic_setting_id is not None:
            return self.academic_year

        today = application._local_today()
        self.academic_year = f"{today.year}-{today.year + 1}"

        connection = connect_test_database()
        try:
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    INSERT INTO academic_settings
                        (academic_year, semester_type)
                    VALUES (%s, %s)
                    """,
                    (self.academic_year, "Odd"),
                )
                self.academic_setting_id = cursor.lastrowid
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

        return self.academic_year

    def create_exam_payload(
        self,
        subject,
        faculty_id=None,
        room_id=None,
        suffix="A",
    ):
        academic_year = self.create_academic_setting()
        exam_date = (
            application._local_today() + timedelta(days=10)
        ).isoformat()

        return {
            "academic_year": academic_year,
            "exam_name": "CI Schedule Exam " + self.token + suffix,
            "department": subject["department"],
            "semester": subject["semester"],
            "subject_id": subject["subject_id"],
            "exam_date": exam_date,
            "session": "FN",
            "start_time": "10:00",
            "end_time": "13:00",
            "room_id": room_id,
            "faculty_id": faculty_id,
        }

    def tearDown(self):
        connection = connect_test_database()

        try:
            with connection.cursor() as cursor:

                subject_ids = []

                for subject_code in self.subject_codes:
                    cursor.execute(
                        "SELECT subject_id FROM subject WHERE subject_code = %s",
                        (subject_code,),
                    )
                    subject = cursor.fetchone()
                    if subject:
                        subject_ids.append(subject["subject_id"])

                for subject_id in subject_ids:
                    cursor.execute(
                        "DELETE FROM exam_timetable WHERE subject_id = %s",
                        (subject_id,),
                    )
                    cursor.execute(
                        "DELETE FROM department_timetable WHERE subject_id = %s",
                        (subject_id,),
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
                            "DELETE FROM exam_timetable WHERE faculty_id = %s",
                            (faculty_id,),
                        )
                        cursor.execute(
                            "DELETE FROM department_timetable WHERE faculty_id = %s",
                            (faculty_id,),
                        )

                for room_number in self.room_numbers:
                    cursor.execute(
                        "SELECT room_id FROM classroom WHERE room_number = %s",
                        (room_number,),
                    )
                    room = cursor.fetchone()

                    if room:
                        room_id = room["room_id"]
                        cursor.execute(
                            "DELETE FROM exam_timetable WHERE room_id = %s",
                            (room_id,),
                        )
                        cursor.execute(
                            "DELETE FROM department_timetable WHERE room_id = %s",
                            (room_id,),
                        )

                for subject_code in self.subject_codes:
                    cursor.execute(
                        "DELETE FROM subject WHERE subject_code = %s",
                        (subject_code,),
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

                for room_number in self.room_numbers:
                    cursor.execute(
                        "DELETE FROM classroom WHERE room_number = %s",
                        (room_number,),
                    )

                if self.academic_setting_id:
                    cursor.execute(
                        "DELETE FROM academic_settings WHERE setting_id = %s",
                        (self.academic_setting_id,),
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


    def post_timetable(
        self,
        subject,
        day_order=1,
        period_no=1,
        faculty_id=None,
        room_id=None,
    ):
        return self.client.post(
            "/add_timetable",
            json={
                "department": subject["department"],
                "semester": subject["semester"],
                "day_order": day_order,
                "period_no": period_no,
                "subject_id": subject["subject_id"],
                "faculty_id": faculty_id,
                "room_id": room_id,
            },
        )

    def test_department_timetable_create_update_delete(self):
        faculty = self.create_faculty()
        room = self.create_room()
        subject = self.create_subject(faculty_id=faculty["faculty_id"])

        response = self.post_timetable(
            subject,
            faculty_id=faculty["faculty_id"],
            room_id=room["room_id"],
        )
        self.assertEqual(response.status_code, 200, response.get_data(as_text=True))

        row = self.query_one(
            "SELECT * FROM department_timetable WHERE subject_id = %s",
            (subject["subject_id"],),
        )
        self.assertIsNotNone(row)
        timetable_id = row["timetable_id"]

        update_response = self.client.put(
            f"/update_timetable/{timetable_id}",
            json={
                "department": subject["department"],
                "semester": subject["semester"],
                "day_order": 2,
                "period_no": 2,
                "subject_id": subject["subject_id"],
                "faculty_id": faculty["faculty_id"],
                "room_id": room["room_id"],
            },
        )
        self.assertEqual(
            update_response.status_code,
            200,
            update_response.get_data(as_text=True),
        )

        updated = self.query_one(
            "SELECT * FROM department_timetable WHERE timetable_id = %s",
            (timetable_id,),
        )
        self.assertEqual(updated["day_order"], 2)
        self.assertEqual(updated["period_no"], 2)

        delete_response = self.client.delete(
            f"/delete_timetable/{timetable_id}"
        )
        self.assertEqual(
            delete_response.status_code,
            200,
            delete_response.get_data(as_text=True),
        )
        self.assertIsNone(
            self.query_one(
                "SELECT * FROM department_timetable WHERE timetable_id = %s",
                (timetable_id,),
            )
        )

    def test_duplicate_department_class_slot_is_rejected(self):
        first = self.create_subject(suffix="A")
        second = self.create_subject(suffix="B")

        response = self.post_timetable(first)
        self.assertEqual(response.status_code, 200, response.get_data(as_text=True))

        duplicate = self.post_timetable(second)
        self.assertEqual(duplicate.status_code, 409)
        self.assertIn("department/semester", duplicate.get_json()["message"].lower())

    def test_timetable_faculty_slot_conflict_is_rejected(self):
        faculty = self.create_faculty()
        room_a = self.create_room("A")
        room_b = self.create_room("B")

        first = self.create_subject(
            faculty_id=faculty["faculty_id"],
            suffix="A",
            department="MCA1",
            semester=1,
        )
        second = self.create_subject(
            faculty_id=faculty["faculty_id"],
            suffix="B",
            department="MCA2",
            semester=3,
        )

        response = self.post_timetable(
            first,
            faculty_id=faculty["faculty_id"],
            room_id=room_a["room_id"],
        )
        self.assertEqual(response.status_code, 200, response.get_data(as_text=True))

        conflict = self.post_timetable(
            second,
            faculty_id=faculty["faculty_id"],
            room_id=room_b["room_id"],
        )
        self.assertEqual(conflict.status_code, 409)
        self.assertIn("faculty already assigned", conflict.get_json()["message"].lower())

    def test_timetable_room_slot_conflict_is_rejected(self):
        room = self.create_room()
        first = self.create_subject(suffix="A", department="MCA1", semester=1)
        second = self.create_subject(suffix="B", department="MCA2", semester=3)

        response = self.post_timetable(first, room_id=room["room_id"])
        self.assertEqual(response.status_code, 200, response.get_data(as_text=True))

        conflict = self.post_timetable(second, room_id=room["room_id"])
        self.assertEqual(conflict.status_code, 409)
        self.assertIn("room already occupied", conflict.get_json()["message"].lower())

    def test_timetable_rejects_faculty_from_another_shift(self):
        faculty = self.create_faculty()

        with self.client.session_transaction() as session:
            session["admin_shift"] = "Shift II"

        room = self.create_room()
        subject = self.create_subject(
            suffix="S",
            department="BCA1",
            semester=1,
        )

        response = self.post_timetable(
            subject,
            faculty_id=faculty["faculty_id"],
            room_id=room["room_id"],
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("faculty does not belong", response.get_json()["message"].lower())

    def test_department_timetable_enforces_all_foreign_keys(self):
        faculty = self.create_faculty()
        room = self.create_room()
        subject = self.create_subject(faculty_id=faculty["faculty_id"])

        valid_subject = subject["subject_id"]
        valid_faculty = faculty["faculty_id"]
        valid_room = room["room_id"]

        invalid_cases = [
            (-999999, valid_faculty, valid_room),
            (valid_subject, -999999, valid_room),
            (valid_subject, valid_faculty, -999999),
        ]

        connection = connect_test_database()
        try:
            with connection.cursor() as cursor:
                for index, values in enumerate(invalid_cases, start=1):
                    with self.subTest(foreign_key_case=index):
                        with self.assertRaises(pymysql.IntegrityError):
                            cursor.execute(
                                """
                                INSERT INTO department_timetable
                                    (department, semester, shift, day_order,
                                     period_no, subject_id, faculty_id, room_id)
                                VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                                """,
                                (
                                    "MCA1", 1, "Shift I", index, 5,
                                    values[0], values[1], values[2],
                                ),
                            )
                        connection.rollback()
        finally:
            connection.close()

    def post_exam(self, payload):
        return self.client.post("/add_exam", json=payload)

    def test_exam_create_update_delete(self):
        faculty = self.create_faculty()
        room = self.create_room()
        subject = self.create_subject(faculty_id=faculty["faculty_id"])

        payload = self.create_exam_payload(
            subject,
            faculty_id=faculty["faculty_id"],
            room_id=room["room_id"],
        )

        response = self.post_exam(payload)
        self.assertEqual(
            response.status_code,
            201,
            response.get_data(as_text=True),
        )

        exam = self.query_one(
            "SELECT * FROM exam_timetable WHERE exam_name = %s",
            (payload["exam_name"],),
        )
        self.assertIsNotNone(exam)
        self.assertEqual(exam["subject_id"], subject["subject_id"])
        self.assertEqual(exam["faculty_id"], faculty["faculty_id"])
        self.assertEqual(exam["room_id"], room["room_id"])

        exam_id = exam["exam_id"]
        update_payload = dict(payload)
        update_payload["exam_name"] += " Updated"
        update_payload["start_time"] = "11:00"
        update_payload["end_time"] = "14:00"

        update_response = self.client.put(
            f"/update_exam/{exam_id}",
            json=update_payload,
        )
        self.assertEqual(
            update_response.status_code,
            200,
            update_response.get_data(as_text=True),
        )

        updated = self.query_one(
            "SELECT * FROM exam_timetable WHERE exam_id = %s",
            (exam_id,),
        )
        self.assertIsNotNone(updated)
        self.assertEqual(updated["exam_name"], update_payload["exam_name"])
        self.assertEqual(str(updated["start_time"]), "11:00:00")

        delete_response = self.client.delete(f"/delete_exam/{exam_id}")
        self.assertEqual(
            delete_response.status_code,
            200,
            delete_response.get_data(as_text=True),
        )

        self.assertIsNone(
            self.query_one(
                "SELECT * FROM exam_timetable WHERE exam_id = %s",
                (exam_id,),
            )
        )

    def test_exam_room_conflict_is_rejected(self):
        room = self.create_room()
        first_subject = self.create_subject(
            suffix="A",
            department="MCA1",
            semester=1,
        )
        second_subject = self.create_subject(
            suffix="B",
            department="MCA2",
            semester=3,
        )

        first_payload = self.create_exam_payload(
            first_subject,
            room_id=room["room_id"],
            suffix="A",
        )
        second_payload = self.create_exam_payload(
            second_subject,
            room_id=room["room_id"],
            suffix="B",
        )

        first_response = self.post_exam(first_payload)
        self.assertEqual(
            first_response.status_code,
            201,
            first_response.get_data(as_text=True),
        )

        conflict = self.post_exam(second_payload)
        self.assertEqual(conflict.status_code, 409)
        self.assertIn("room already allotted", conflict.get_json()["message"].lower())

    def test_exam_invigilator_conflict_is_rejected(self):
        faculty = self.create_faculty()
        room_a = self.create_room("A")
        room_b = self.create_room("B")

        first_subject = self.create_subject(
            suffix="A",
            department="MCA1",
            semester=1,
        )
        second_subject = self.create_subject(
            suffix="B",
            department="MCA2",
            semester=3,
        )

        first_payload = self.create_exam_payload(
            first_subject,
            faculty_id=faculty["faculty_id"],
            room_id=room_a["room_id"],
            suffix="A",
        )
        second_payload = self.create_exam_payload(
            second_subject,
            faculty_id=faculty["faculty_id"],
            room_id=room_b["room_id"],
            suffix="B",
        )

        first_response = self.post_exam(first_payload)
        self.assertEqual(
            first_response.status_code,
            201,
            first_response.get_data(as_text=True),
        )

        conflict = self.post_exam(second_payload)
        self.assertEqual(conflict.status_code, 409)
        self.assertIn(
            "invigilator already assigned",
            conflict.get_json()["message"].lower(),
        )

    def test_exam_department_semester_session_conflict_is_rejected(self):
        room_a = self.create_room("A")
        room_b = self.create_room("B")

        first_subject = self.create_subject(
            suffix="A",
            department="MCA1",
            semester=1,
        )
        second_subject = self.create_subject(
            suffix="B",
            department="MCA1",
            semester=1,
        )

        first_payload = self.create_exam_payload(
            first_subject,
            room_id=room_a["room_id"],
            suffix="A",
        )
        second_payload = self.create_exam_payload(
            second_subject,
            room_id=room_b["room_id"],
            suffix="B",
        )

        first_response = self.post_exam(first_payload)
        self.assertEqual(
            first_response.status_code,
            201,
            first_response.get_data(as_text=True),
        )

        conflict = self.post_exam(second_payload)
        self.assertEqual(conflict.status_code, 409)
        self.assertIn(
            "department/semester",
            conflict.get_json()["message"].lower(),
        )

    def test_exam_rejects_faculty_from_another_shift(self):
        faculty = self.create_faculty()

        with self.client.session_transaction() as session:
            session["admin_shift"] = "Shift II"

        room = self.create_room()
        subject = self.create_subject(
            suffix="S",
            department="BCA1",
            semester=1,
        )

        payload = self.create_exam_payload(
            subject,
            faculty_id=faculty["faculty_id"],
            room_id=room["room_id"],
        )

        response = self.post_exam(payload)
        self.assertEqual(response.status_code, 400)
        self.assertIn(
            "faculty is not available",
            response.get_json()["message"].lower(),
        )

    def test_exam_foreign_keys_are_enforced(self):
        faculty = self.create_faculty()
        room = self.create_room()
        subject = self.create_subject(faculty_id=faculty["faculty_id"])

        academic_year = self.create_academic_setting()
        exam_date = (
            application._local_today() + timedelta(days=10)
        ).isoformat()

        valid_subject = subject["subject_id"]
        valid_faculty = faculty["faculty_id"]
        valid_room = room["room_id"]

        invalid_cases = [
            (-999999, valid_faculty, valid_room),
            (valid_subject, -999999, valid_room),
            (valid_subject, valid_faculty, -999999),
        ]

        connection = connect_test_database()
        try:
            with connection.cursor() as cursor:
                for values in invalid_cases:
                    with self.subTest(foreign_key_values=values):
                        with self.assertRaises(pymysql.IntegrityError):
                            cursor.execute(
                                """
                                INSERT INTO exam_timetable
                                    (academic_year, exam_name, department,
                                     semester, shift, subject_id, exam_date,
                                     session, start_time, end_time,
                                     room_id, faculty_id)
                                VALUES
                                    (%s, %s, %s, %s, %s, %s, %s,
                                     %s, %s, %s, %s, %s)
                                """,
                                (
                                    academic_year,
                                    "CI FK Test " + self.token,
                                    "MCA1",
                                    1,
                                    "Shift I",
                                    values[0],
                                    exam_date,
                                    "FN",
                                    "10:00:00",
                                    "13:00:00",
                                    values[2],
                                    values[1],
                                ),
                            )
                        connection.rollback()
        finally:
            connection.close()

    def test_exam_creation_rolls_back_when_commit_fails(self):
        room = self.create_room()
        subject = self.create_subject(suffix="R")
        payload = self.create_exam_payload(
            subject,
            room_id=room["room_id"],
            suffix="Rollback",
        )

        class CommitFailingConnection:
            def __init__(self):
                self.connection = connect_test_database()

            def cursor(self):
                return self.connection.cursor()

            def commit(self):
                raise pymysql.OperationalError(
                    2000,
                    "Simulated commit failure for integration test",
                )

            def rollback(self):
                return self.connection.rollback()

            def close(self):
                return self.connection.close()

        with patch.object(
            application,
            "get_connection",
            side_effect=CommitFailingConnection,
        ):
            response = self.post_exam(payload)

        self.assertEqual(
            response.status_code,
            500,
            response.get_data(as_text=True),
        )

        persisted = self.query_one(
            "SELECT exam_id FROM exam_timetable WHERE exam_name = %s",
            (payload["exam_name"],),
        )
        self.assertIsNone(persisted)

if __name__ == "__main__":
    unittest.main(verbosity=2)
