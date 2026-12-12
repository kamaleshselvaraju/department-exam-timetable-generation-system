from collections import Counter

from timetable_generator import generate_smart_timetable


def print_timetable(timetable):

    print("\n" + "=" * 100)
    print("GENERATED SMART TIMETABLE")
    print("=" * 100)

    current_class = None

    for entry in timetable:

        if entry["class_name"] != current_class:

            current_class = entry["class_name"]

            print("\n" + "-" * 100)
            print(
                f"CLASS: {entry['class_name']} "
                f"(Semester {entry['semester']})"
            )
            print("-" * 100)

        print(
            f"Day {entry['day_order']} | "
            f"Period {entry['period_no']} | "
            f"{entry['subject_name']} | "
            f"Faculty: {entry['faculty_name']} | "
            f"Room: {entry['room_id']}"
        )


def print_subject_counts(timetable):

    print("\n" + "=" * 100)
    print("WEEKLY PERIOD COUNT CHECK")
    print("=" * 100)

    counts = Counter()

    for entry in timetable:

        key = (
            entry["class_name"],
            entry["semester"],
            entry["subject_id"],
            entry["subject_name"],
            entry["weekly_periods"]
        )

        counts[key] += 1


    all_passed = True


    for (
        class_name,
        semester,
        subject_id,
        subject_name,
        expected
    ), actual in sorted(counts.items()):

        status = "PASS" if actual == expected else "FAIL"

        if actual != expected:
            all_passed = False

        print(
            f"{class_name} | "
            f"{subject_name} | "
            f"Expected: {expected} | "
            f"Actual: {actual} | "
            f"{status}"
        )


    return all_passed


def print_class_counts(timetable):

    print("\n" + "=" * 100)
    print("CLASS PERIOD TOTAL CHECK")
    print("=" * 100)

    class_counts = Counter()

    for entry in timetable:
        class_counts[entry["class_name"]] += 1


    expected_totals = {
        "BCA1": 24,
        "BCA2": 28,
        "BCA3": 24,
        "MCA1": 30,
        "MCA2": 30
    }


    all_passed = True


    for class_name in [
        "BCA1",
        "BCA2",
        "BCA3",
        "MCA1",
        "MCA2"
    ]:

        actual = class_counts[class_name]

        expected = expected_totals[class_name]

        status = "PASS" if actual == expected else "FAIL"

        if actual != expected:
            all_passed = False

        print(
            f"{class_name} | "
            f"Expected: {expected} | "
            f"Actual: {actual} | "
            f"{status}"
        )


    return all_passed


def check_faculty_conflicts(timetable):

    print("\n" + "=" * 100)
    print("FACULTY CONFLICT CHECK")
    print("=" * 100)

    seen = set()
    conflicts = []


    for entry in timetable:

        faculty_id = entry.get("faculty_id")

        if faculty_id in (None, ""):
            continue


        key = (
            faculty_id,
            entry["day_order"],
            entry["period_no"]
        )


        if key in seen:

            conflicts.append(entry)

        else:

            seen.add(key)


    if conflicts:

        print("FAIL - Faculty conflicts found.")

        for entry in conflicts:

            print(
                f"{entry['faculty_name']} | "
                f"Day {entry['day_order']} | "
                f"Period {entry['period_no']} | "
                f"{entry['class_name']} | "
                f"{entry['subject_name']}"
            )

        return False


    print("PASS - No faculty conflicts.")

    return True


def check_room_conflicts(timetable):

    print("\n" + "=" * 100)
    print("ROOM CONFLICT CHECK")
    print("=" * 100)

    seen = set()
    conflicts = []


    for entry in timetable:

        room_id = entry.get("room_id")

        if room_id in (None, ""):
            continue


        key = (
            room_id,
            entry["day_order"],
            entry["period_no"]
        )


        if key in seen:

            conflicts.append(entry)

        else:

            seen.add(key)


    if conflicts:

        print("FAIL - Room conflicts found.")

        for entry in conflicts:

            print(
                f"Room {entry['room_id']} | "
                f"Day {entry['day_order']} | "
                f"Period {entry['period_no']} | "
                f"{entry['class_name']} | "
                f"{entry['subject_name']}"
            )

        return False


    print("PASS - No room conflicts.")

    return True


def check_class_conflicts(timetable):

    print("\n" + "=" * 100)
    print("CLASS CONFLICT CHECK")
    print("=" * 100)

    seen = set()
    conflicts = []


    for entry in timetable:

        key = (
            entry["class_name"],
            entry["semester"],
            entry["day_order"],
            entry["period_no"]
        )


        if key in seen:

            conflicts.append(entry)

        else:

            seen.add(key)


    if conflicts:

        print("FAIL - Class conflicts found.")

        for entry in conflicts:

            print(
                f"{entry['class_name']} | "
                f"Day {entry['day_order']} | "
                f"Period {entry['period_no']} | "
                f"{entry['subject_name']}"
            )

        return False


    print("PASS - No class conflicts.")

    return True



def check_subject_distribution(timetable):

    print("\n" + "=" * 100)
    print("SUBJECT DISTRIBUTION / NON-CONSECUTIVE CHECK")
    print("=" * 100)

    subject_days = {}
    subject_periods = {}
    expected_periods = {}

    for entry in timetable:

        key = (
            entry["class_name"],
            entry["semester"],
            entry["subject_id"]
        )

        day = int(entry["day_order"])
        period = int(entry["period_no"])

        subject_days.setdefault(key, set()).add(day)
        subject_periods.setdefault(key, {}).setdefault(day, []).append(period)
        expected_periods[key] = int(entry["weekly_periods"])

    all_passed = True

    for key, days in sorted(subject_days.items()):

        expected = expected_periods[key]
        daily_limit = max(1, (expected + 5) // 6)

        distribution_ok = True
        consecutive_ok = True

        if expected <= 6:
            distribution_ok = len(days) == expected
        else:
            distribution_ok = len(days) == 6

        for day, periods in subject_periods[key].items():

            periods = sorted(periods)

            if len(periods) > daily_limit:
                distribution_ok = False

            if any(
                second == first + 1
                for first, second in zip(periods, periods[1:])
            ):
                consecutive_ok = False

        passed = distribution_ok and consecutive_ok

        if not passed:
            all_passed = False

        status = "PASS" if passed else "FAIL"

        print(
            f"{key[0]} | Subject {key[2]} | "
            f"Weekly: {expected} | "
            f"Distinct Days: {len(days)} | "
            f"Max/Day: {daily_limit} | "
            f"{status}"
        )

    return all_passed


def check_no_consecutive_subjects(timetable):

    print("\n" + "=" * 100)
    print("SAME SUBJECT CONSECUTIVE PERIOD CHECK")
    print("=" * 100)

    grouped = {}

    for entry in timetable:

        key = (
            entry["class_name"],
            entry["semester"],
            entry["subject_id"],
            int(entry["day_order"])
        )

        grouped.setdefault(key, []).append(
            int(entry["period_no"])
        )

    conflicts = []

    for key, periods in grouped.items():

        periods = sorted(periods)

        for first, second in zip(periods, periods[1:]):

            if second == first + 1:
                conflicts.append((key, periods))
                break

    if conflicts:

        print("FAIL - Same subject occurs in consecutive periods.")

        for key, periods in conflicts:
            print(
                f"{key[0]} | Subject {key[2]} | Day {key[3]} | "
                f"Periods: {periods}"
            )

        return False

    print("PASS - No same-subject consecutive periods.")
    return True


def test_12_period_subject():

    print("\n" + "=" * 100)
    print("12-PERIOD SUBJECT TEST")
    print("=" * 100)

    result = generate_smart_timetable(
        classes=["MCA2"],
        subjects=[
            {
                "subject_id": 999,
                "class_name": "MCA2",
                "semester": 4,
                "subject_code": "23MCA4PW",
                "subject_name": "PROJECT",
                "weekly_periods": 12,
                "faculty_id": None,
                "faculty_name": None
            }
        ],
        classroom_ids={
            "II MCA": "II MCA"
        },
        lab_room_id="LAB",
        shift="Shift I"
    )

    if not result.get("success"):
        print("FAIL -", result.get("message"))
        return False

    timetable = result.get("timetable", [])

    if len(timetable) != 12:
        print(
            "FAIL - Expected 12 entries, got",
            len(timetable)
        )
        return False

    days = Counter(
        entry["day_order"]
        for entry in timetable
    )

    consecutive_found = False

    by_day = {}

    for entry in timetable:
        by_day.setdefault(
            entry["day_order"],
            []
        ).append(entry["period_no"])

    for periods in by_day.values():

        periods = sorted(periods)

        if any(
            second == first + 1
            for first, second
            in zip(periods, periods[1:])
        ):
            consecutive_found = True
            break

    passed = (
        set(days) == {1, 2, 3, 4, 5, 6}
        and all(count == 2 for count in days.values())
        and not consecutive_found
    )

    print(
        "PROJECT | Weekly: 12 | Distribution:",
        dict(sorted(days.items())),
        "|",
        "PASS" if passed else "FAIL"
    )

    return passed


def check_all_days_used(timetable):

    print("\n" + "=" * 100)
    print("DAY ORDER 1-6 COVERAGE CHECK")
    print("=" * 100)

    class_days = {}

    for entry in timetable:

        key = (
            entry["class_name"],
            entry["semester"]
        )

        class_days.setdefault(key, set()).add(
            int(entry["day_order"])
        )

    required_days = {1, 2, 3, 4, 5, 6}
    all_passed = True

    for key, days in sorted(class_days.items()):

        passed = days == required_days
        status = "PASS" if passed else "FAIL"

        if not passed:
            all_passed = False

        print(
            f"{key[0]} | Required: Day 1-6 | "
            f"Actual: {sorted(days)} | {status}"
        )

    return all_passed



def test_cross_shift_overlap_reservations():

    print("\n" + "=" * 100)
    print("CROSS-SHIFT OVERLAP RESERVATION TEST")
    print("=" * 100)

    def run_case(faculty_id, reserved_faculty, reserved_rooms):
        return generate_smart_timetable(
            classes=["BCA1"],
            subjects=[{
                "subject_id": 9901,
                "class_name": "BCA1",
                "semester": 2,
                "subject_code": "TEST-OVERLAP",
                "subject_name": "TEST THEORY SUBJECT",
                "weekly_periods": 6,
                "faculty_id": faculty_id,
                "faculty_name": "Test Faculty"
            }],
            classroom_ids={"I BCA": 8},
            lab_room_id=2,
            shift="Shift I",
            overlap_period=5,
            reserved_overlap_faculty_slots=reserved_faculty,
            reserved_overlap_room_slots=reserved_rooms
        )

    cases = [
        ("faculty", run_case(1, {(1, 1)}, set())),
        ("room", run_case(2, set(), {(8, 1)})),
    ]

    all_passed = True

    for resource_name, result in cases:
        if not result.get("success"):
            print(f"FAIL - {resource_name} reservation: {result.get('message')}")
            all_passed = False
            continue

        forbidden_slot_used = any(
            int(row.get("day_order", 0)) == 1
            and int(row.get("period_no", 0)) == 5
            for row in result.get("timetable", [])
        )

        if forbidden_slot_used:
            print(f"FAIL - Generator ignored the reserved {resource_name} slot.")
            all_passed = False
        else:
            print(f"PASS - Generator avoided the reserved {resource_name} slot.")

    return all_passed


def main():

    import time

    start_time = time.monotonic()

    # =========================================================
    # ALL FIVE CLASSES
    # Shift I supports all five classes
    # =========================================================

    classes = [
        "BCA1",
        "BCA2",
        "BCA3",
        "MCA1",
        "MCA2"
    ]


    # =========================================================
    # ACTUAL ODD-SEMESTER SUBJECT DATA
    # =========================================================

    subjects = [

        # -----------------------------------------------------
        # BCA1 - Semester 1
        # Total = 24
        # -----------------------------------------------------

        {
            "subject_id": 53,
            "class_name": "BCA1",
            "semester": 1,
            "subject_code": "23T1",
            "subject_name": "TAMIL",
            "weekly_periods": 4,
            "faculty_id": 27,
            "faculty_name": "Dr.N.PRIYA"
        },

        {
            "subject_id": 54,
            "class_name": "BCA1",
            "semester": 1,
            "subject_code": "23E1",
            "subject_name": "ENGLISH",
            "weekly_periods": 4,
            "faculty_id": 28,
            "faculty_name": "Dr.VETRISELVI"
        },

        {
            "subject_id": 55,
            "class_name": "BCA1",
            "semester": 1,
            "subject_code": "23CA1C1",
            "subject_name": "PROGRAMMING IN C",
            "weekly_periods": 4,
            "faculty_id": 5,
            "faculty_name": "Dr.M.KARTHIKEYAN"
        },

        {
            "subject_id": 56,
            "class_name": "BCA1",
            "semester": 1,
            "subject_code": "23CA1G1A",
            "subject_name": "MATHEMATICS - I",
            "weekly_periods": 4,
            "faculty_id": 26,
            "faculty_name": "Dr.K.RAJA"
        },

        {
            "subject_id": 57,
            "class_name": "BCA1",
            "semester": 1,
            "subject_code": "23CA1SA",
            "subject_name": "HTML FUNDAMENTALS",
            "weekly_periods": 4,
            "faculty_id": 2,
            "faculty_name": "Dr.S.HARI GANESH"
        },

        {
            "subject_id": 58,
            "class_name": "BCA1",
            "semester": 1,
            "subject_code": "23VE1",
            "subject_name": "VALUE EDUCATION",
            "weekly_periods": 4,
            "faculty_id": None,
            "faculty_name": None
        },


        # -----------------------------------------------------
        # BCA2 - Semester 3
        # Total = 28
        # -----------------------------------------------------

        {
            "subject_id": 59,
            "class_name": "BCA2",
            "semester": 3,
            "subject_code": "23T3",
            "subject_name": "TAMIL",
            "weekly_periods": 4,
            "faculty_id": 31,
            "faculty_name": "Dr.NANDHINI"
        },

        {
            "subject_id": 60,
            "class_name": "BCA2",
            "semester": 3,
            "subject_code": "23E3",
            "subject_name": "ENGLISH",
            "weekly_periods": 4,
            "faculty_id": 32,
            "faculty_name": "Dr.NOBLE JABAKUMAR"
        },

        {
            "subject_id": 61,
            "class_name": "BCA2",
            "semester": 3,
            "subject_code": "23CA3C4",
            "subject_name": "DATABASE MANAGEMENT SYSTEMS",
            "weekly_periods": 4,
            "faculty_id": 5,
            "faculty_name": "Dr.M.KARTHIKEYAN"
        },

        {
            "subject_id": 62,
            "class_name": "BCA2",
            "semester": 3,
            "subject_code": "23CA3C5A",
            "subject_name": "COMPUTER ORGANIZATION AND ARCHITECTURE",
            "weekly_periods": 4,
            "faculty_id": 33,
            "faculty_name": "BANUPRIYA"
        },

        {
            "subject_id": 63,
            "class_name": "BCA2",
            "semester": 3,
            "subject_code": "23CA3G4A",
            "subject_name": "PRINCIPLES OF ACCOUNTING",
            "weekly_periods": 4,
            "faculty_id": 34,
            "faculty_name": "Dr.B.KANNAN"
        },

        {
            "subject_id": 64,
            "class_name": "BCA2",
            "semester": 3,
            "subject_code": "23CA3N1",
            "subject_name": "INDIAN ECONOMY",
            "weekly_periods": 4,
            "faculty_id": 35,
            "faculty_name": "Dr.PALANISAMY"
        },

        {
            "subject_id": 65,
            "class_name": "BCA2",
            "semester": 3,
            "subject_code": "23HW3",
            "subject_name": "HEALTH AND WELLNESS",
            "weekly_periods": 4,
            "faculty_id": None,
            "faculty_name": None
        },


        # -----------------------------------------------------
        # BCA3 - Semester 5
        # Total = 24
        # -----------------------------------------------------

        {
            "subject_id": 66,
            "class_name": "BCA3",
            "semester": 5,
            "subject_code": "23CA5C8",
            "subject_name": "OPERATING SYSTEMS",
            "weekly_periods": 4,
            "faculty_id": 33,
            "faculty_name": "BANUPRIYA"
        },

        {
            "subject_id": 67,
            "class_name": "BCA3",
            "semester": 5,
            "subject_code": "23CA5C9",
            "subject_name": "JAVASCRIPT PROGRAMMING",
            "weekly_periods": 4,
            "faculty_id": 24,
            "faculty_name": "E.FATHIMA NOVSEEN"
        },

        {
            "subject_id": 68,
            "class_name": "BCA3",
            "semester": 5,
            "subject_code": "23CA5C10",
            "subject_name": "COMPUTER NETWORKS",
            "weekly_periods": 4,
            "faculty_id": 3,
            "faculty_name": "Dr.K.FATHIMA BIBI"
        },

        {
            "subject_id": 69,
            "class_name": "BCA3",
            "semester": 5,
            "subject_code": "23CA5CP11",
            "subject_name": "SCRIPTING LANGUAGES LAB",
            "weekly_periods": 4,
            "faculty_id": 24,
            "faculty_name": "E.FATHIMA NOVSEEN"
        },

        {
            "subject_id": 70,
            "class_name": "BCA3",
            "semester": 5,
            "subject_code": "23CA5D3A",
            "subject_name": "PHP PROGRAMMING",
            "weekly_periods": 4,
            "faculty_id": 24,
            "faculty_name": "E.FATHIMA NOVSEEN"
        },

        {
            "subject_id": 71,
            "class_name": "BCA3",
            "semester": 5,
            "subject_code": "23CA5N2",
            "subject_name": "EXPLORATORY DATA ANALYSIS",
            "weekly_periods": 4,
            "faculty_id": 38,
            "faculty_name": "Dr.DEVI"
        },


        # -----------------------------------------------------
        # MCA1 - Semester 1
        # Total = 30
        # -----------------------------------------------------

        {
            "subject_id": 47,
            "class_name": "MCA1",
            "semester": 1,
            "subject_code": "23MCA1C1",
            "subject_name": "OPERATION RESEARCH",
            "weekly_periods": 6,
            "faculty_id": None,
            "faculty_name": None
        },

        {
            "subject_id": 48,
            "class_name": "MCA1",
            "semester": 1,
            "subject_code": "23MCA1C2",
            "subject_name": "PYTHON PROGRAMMING",
            "weekly_periods": 6,
            "faculty_id": 2,
            "faculty_name": "Dr.S.HARI GANESH"
        },

        {
            "subject_id": 49,
            "class_name": "MCA1",
            "semester": 1,
            "subject_code": "23MCA1C3",
            "subject_name": "CYBER SECURITY",
            "weekly_periods": 5,
            "faculty_id": 4,
            "faculty_name": "Dr.K.GOKULRAJ"
        },

        {
            "subject_id": 50,
            "class_name": "MCA1",
            "semester": 1,
            "subject_code": "23MCA1C4",
            "subject_name": "DATA STRUCTURES AND ALGORITHM",
            "weekly_periods": 5,
            "faculty_id": 3,
            "faculty_name": "Dr.K.FATHIMA BIBI"
        },

        {
            "subject_id": 51,
            "class_name": "MCA1",
            "semester": 1,
            "subject_code": "23MCA1P5",
            "subject_name": "PYTHON PROGRAMMING LAB",
            "weekly_periods": 6,
            "faculty_id": 2,
            "faculty_name": "Dr.S.HARI GANESH"
        },

        {
            "subject_id": 52,
            "class_name": "MCA1",
            "semester": 1,
            "subject_code": "23MCA1GP1",
            "subject_name": "DATA STRUCTURES AND ALGORITHM LAB",
            "weekly_periods": 2,
            "faculty_id": 3,
            "faculty_name": "Dr.K.FATHIMA BIBI"
        },


        # -----------------------------------------------------
        # MCA2 - Semester 3
        # Total = 30
        # -----------------------------------------------------

        {
            "subject_id": 12,
            "class_name": "MCA2",
            "semester": 3,
            "subject_code": "23MCA3C10",
            "subject_name": "ADVANCED JAVA PROGRAMMING",
            "weekly_periods": 6,
            "faculty_id": 2,
            "faculty_name": "Dr.S.HARI GANESH"
        },

        {
            "subject_id": 13,
            "class_name": "MCA2",
            "semester": 3,
            "subject_code": "23MCA3C11",
            "subject_name": "WEB TECHNOLOGY",
            "weekly_periods": 5,
            "faculty_id": 1,
            "faculty_name": "Dr.P.S.S.GOPI"
        },

        {
            "subject_id": 14,
            "class_name": "MCA2",
            "semester": 3,
            "subject_code": "23MCA3P12",
            "subject_name": "JAVA & WEB TECHNOLOGY LAB",
            "weekly_periods": 5,
            "faculty_id": 1,
            "faculty_name": "Dr.P.S.S.GOPI"
        },

        {
            "subject_id": 15,
            "class_name": "MCA2",
            "semester": 3,
            "subject_code": "23MCA3D2",
            "subject_name": "MACHINE LEARNING",
            "weekly_periods": 4,
            "faculty_id": 1,
            "faculty_name": "Dr.P.S.S.GOPI"
        },

        {
            "subject_id": 16,
            "class_name": "MCA2",
            "semester": 3,
            "subject_code": "23MCA3D3",
            "subject_name": "CLOUD COMPUTING",
            "weekly_periods": 5,
            "faculty_id": 4,
            "faculty_name": "Dr.K.GOKULRAJ"
        },

        {
            "subject_id": 17,
            "class_name": "MCA2",
            "semester": 3,
            "subject_code": "23MCA3IA3",
            "subject_name": "INTERNSHIP",
            "weekly_periods": 2,
            "faculty_id": 4,
            "faculty_name": "Dr.K.GOKULRAJ"
        },

        {
            "subject_id": 18,
            "class_name": "MCA2",
            "semester": 3,
            "subject_code": "23MCA3NP2",
            "subject_name": "R PROGRAMMING LAB",
            "weekly_periods": 3,
            "faculty_id": 25,
            "faculty_name": "Dr.B.SENTHILKUMAR"
        }
    ]


    # =========================================================
    # CLASSROOM MAPPING
    # =========================================================

    classroom_ids = {
        "I BCA": "I BCA",
        "II BCA": "II BCA",
        "III BCA": "III BCA",
        "I MCA": "I MCA",
        "II MCA": "II MCA"
    }


    lab_room_id = "LAB"


    # =========================================================
    # GENERATE
    # =========================================================

    result = generate_smart_timetable(
        classes=classes,
        subjects=subjects,
        classroom_ids=classroom_ids,
        lab_room_id=lab_room_id,
        shift="Shift I"
    )


    # =========================================================
    # RESULT
    # =========================================================

    if not result.get("success"):

        print("\nGENERATION FAILED")

        print(
            "Message:",
            result.get("message", "Unknown error")
        )

        return


    print("\nSUCCESS:")
    print(result.get("message"))

    print(
        "SHIFT:",
        result.get("shift")
    )


    timetable = result.get("timetable", [])


    if not timetable:

        print("\nNo timetable entries generated.")

        return


    # =========================================================
    # PRINT TIMETABLE
    # =========================================================

    print_timetable(timetable)


    # =========================================================
    # VALIDATION TESTS
    # =========================================================

    period_test = print_subject_counts(timetable)

    class_total_test = print_class_counts(timetable)

    faculty_test = check_faculty_conflicts(timetable)

    room_test = check_room_conflicts(timetable)

    class_test = check_class_conflicts(timetable)

    distribution_test = check_subject_distribution(timetable)

    consecutive_test = check_no_consecutive_subjects(timetable)

    day_coverage_test = check_all_days_used(timetable)

    project_test = test_12_period_subject()
    overlap_test = test_cross_shift_overlap_reservations()


    # =========================================================
    # FINAL TEST RESULT
    # =========================================================

    print("\n" + "=" * 100)
    print("FINAL STEP 15 TEST RESULT")
    print("=" * 100)


    if (
        period_test
        and class_total_test
        and faculty_test
        and room_test
        and class_test
        and distribution_test
        and consecutive_test
        and day_coverage_test
        and project_test
        and overlap_test
    ):

        elapsed = time.monotonic() - start_time
        print(f"ALL TESTS PASSED - Generation/Test Time: {elapsed:.3f} seconds")


    else:

        print("ONE OR MORE TESTS FAILED")


if __name__ == "__main__":
    main()