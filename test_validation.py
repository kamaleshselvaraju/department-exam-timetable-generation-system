import unittest
from datetime import date
from unittest.mock import patch

import app as application


class InputValidationTests(unittest.TestCase):

    # --------------------------------------------------
    # Login payload validation
    # --------------------------------------------------

    def test_login_rejects_non_dictionary_payload(self):
        result = application._validate_login_payload(
            ["user", "password"], "username"
        )
        self.assertEqual(result, "Invalid login request.")

    def test_login_rejects_missing_identifier(self):
        result = application._validate_login_payload(
            {"password": "TestPassword123"}, "username"
        )
        self.assertEqual(result, "Invalid username or password.")

    def test_login_rejects_missing_password(self):
        result = application._validate_login_payload(
            {"username": "testuser"}, "username"
        )
        self.assertEqual(result, "Invalid username or password.")

    def test_login_rejects_non_string_password(self):
        result = application._validate_login_payload(
            {"username": "testuser", "password": 12345},
            "username",
        )
        self.assertEqual(result, "Invalid username or password.")

    def test_login_accepts_valid_payload(self):
        result = application._validate_login_payload(
            {"username": "testuser", "password": "TestPassword123"},
            "username",
        )
        self.assertIsNone(result)

    # --------------------------------------------------
    # Login identifier hashing
    # --------------------------------------------------

    def test_identifier_hash_normalizes_case_and_whitespace(self):
        first = application._login_identifier_hash(" TestUser ")
        second = application._login_identifier_hash("testuser")

        self.assertEqual(first, second)

    def test_identifier_hash_differs_for_different_identifiers(self):
        first = application._login_identifier_hash("testuser1")
        second = application._login_identifier_hash("testuser2")

        self.assertNotEqual(first, second)

    def test_identifier_hash_is_sha256_hex(self):
        result = application._login_identifier_hash("testuser")

        self.assertEqual(len(result), 64)
        self.assertTrue(
            all(character in "0123456789abcdef" for character in result)
        )

    # --------------------------------------------------
    # Whole-number parsing
    # --------------------------------------------------

    def test_parse_whole_number_accepts_integer_string(self):
        result = application._parse_whole_number("12", "Semester")
        self.assertEqual(result, 12)

    def test_parse_whole_number_accepts_zero(self):
        result = application._parse_whole_number("0", "Value")
        self.assertEqual(result, 0)

    def test_parse_whole_number_accepts_integer(self):
        result = application._parse_whole_number(5, "Value")
        self.assertEqual(result, 5)

    def test_parse_whole_number_rejects_boolean(self):
        with self.assertRaises(ValueError):
            application._parse_whole_number(True, "Value")

    def test_parse_whole_number_rejects_decimal(self):
        with self.assertRaises(ValueError):
            application._parse_whole_number("1.5", "Value")

    def test_parse_whole_number_rejects_negative(self):
        with self.assertRaises(ValueError):
            application._parse_whole_number("-3", "Value")

    def test_parse_whole_number_rejects_none(self):
        with self.assertRaises(ValueError):
            application._parse_whole_number(None, "Value")

    # --------------------------------------------------
    # Exam scheduling validation
    # --------------------------------------------------

    def valid_exam_payload(self):
        return {
            "exam_name": "MCA Internal Assessment",
            "department": "MCA",
            "semester": 1,
            "subject_id": 101,
            "exam_date": "2026-12-27",
            "session": "FN",
            "start_time": "09:00",
            "end_time": "12:00",
            "academic_year": "2026-2027",
        }

    def validate_exam(
        self,
        data,
        active_semester_type="Odd",
        active_academic_year="2026-2027",
    ):
        # Fix today's date so tests remain deterministic.
        with patch.object(
            application,
            "_local_today",
            return_value=date(2026, 12, 26),
        ):
            return application._validate_exam_payload(
                data,
                active_semester_type,
                active_academic_year,
            )

    def test_valid_odd_semester_exam(self):
        result = self.validate_exam(self.valid_exam_payload())
        self.assertIsNone(result)

    def test_valid_even_semester_exam(self):
        data = self.valid_exam_payload()
        data["semester"] = 2

        result = self.validate_exam(
            data,
            active_semester_type="Even",
        )
        self.assertIsNone(result)

    def test_exam_rejects_non_dictionary_payload(self):
        result = self.validate_exam([])

        self.assertEqual(
            result,
            "Please provide valid exam details.",
        )

    def test_exam_rejects_missing_required_field(self):
        data = self.valid_exam_payload()
        del data["subject_id"]

        result = self.validate_exam(data)

        self.assertEqual(
            result,
            "Please complete all required exam details.",
        )

    def test_exam_rejects_blank_exam_name(self):
        data = self.valid_exam_payload()
        data["exam_name"] = "   "

        self.assertEqual(
            self.validate_exam(data),
            "Exam name is required.",
        )

    def test_exam_rejects_exam_name_over_100_characters(self):
        data = self.valid_exam_payload()
        data["exam_name"] = "A" * 101

        self.assertEqual(
            self.validate_exam(data),
            "Exam name must not exceed 100 characters.",
        )

    def test_exam_rejects_blank_department(self):
        data = self.valid_exam_payload()
        data["department"] = "   "

        self.assertEqual(
            self.validate_exam(data),
            "Department is required.",
        )

    def test_exam_rejects_decimal_semester(self):
        data = self.valid_exam_payload()
        data["semester"] = "1.5"

        self.assertEqual(
            self.validate_exam(data),
            "Invalid exam semester.",
        )

    def test_exam_rejects_semester_outside_range(self):
        data = self.valid_exam_payload()
        data["semester"] = 7

        self.assertEqual(
            self.validate_exam(data),
            "Exam semester must be between 1 and 6.",
        )

    def test_exam_rejects_invalid_active_semester_setting(self):
        result = self.validate_exam(
            self.valid_exam_payload(),
            active_semester_type="Invalid",
        )

        self.assertEqual(
            result,
            "The active Odd/Even academic setting is invalid. "
            "Correct it before scheduling exams.",
        )

    def test_exam_rejects_semester_mismatching_odd_setting(self):
        data = self.valid_exam_payload()
        data["semester"] = 2

        result = self.validate_exam(data, active_semester_type="Odd")

        self.assertEqual(
            result,
            "Exam semester must match the active Odd semester setting.",
        )

    def test_exam_rejects_invalid_date_format(self):
        data = self.valid_exam_payload()
        data["exam_date"] = "27-12-2026"

        self.assertEqual(
            self.validate_exam(data),
            "Enter a valid exam date in YYYY-MM-DD format.",
        )

    def test_exam_rejects_past_date(self):
        data = self.valid_exam_payload()
        data["exam_date"] = "2026-12-25"

        self.assertEqual(
            self.validate_exam(data),
            "Past exam dates are not allowed.",
        )

    def test_exam_rejects_invalid_session(self):
        data = self.valid_exam_payload()
        data["session"] = "PM"

        self.assertEqual(
            self.validate_exam(data),
            "Exam session must be FN or AN.",
        )

    def test_exam_rejects_invalid_24_hour_time(self):
        data = self.valid_exam_payload()
        data["start_time"] = "25:00"

        self.assertEqual(
            self.validate_exam(data),
            "Enter valid 24-hour exam times (HH:MM or HH:MM:SS).",
        )

    def test_exam_rejects_end_time_equal_to_start_time(self):
        data = self.valid_exam_payload()
        data["end_time"] = data["start_time"]

        self.assertEqual(
            self.validate_exam(data),
            "Exam end time must be later than the start time.",
        )

    def test_exam_rejects_invalid_academic_year_format(self):
        data = self.valid_exam_payload()
        data["academic_year"] = "2026-2028"

        self.assertEqual(
            self.validate_exam(data),
            "Academic year must use the format YYYY-YYYY "
            "(for example, 2026-2027).",
        )

    def test_exam_rejects_academic_year_mismatch(self):
        data = self.valid_exam_payload()
        data["academic_year"] = "2025-2026"

        self.assertEqual(
            self.validate_exam(data),
            "Exam academic year must match the active "
            "academic year (2026-2027).",
        )

    def test_exam_rejects_missing_active_academic_year(self):
        result = self.validate_exam(
            self.valid_exam_payload(),
            active_academic_year="",
        )

        self.assertEqual(
            result,
            "Active academic year is not configured.",
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)
