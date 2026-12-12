from collections import Counter, defaultdict
import random
import time


DAYS = [1, 2, 3, 4, 5, 6]
PERIODS = [1, 2, 3, 4, 5]

# Seeds tested against the current Odd/Even project timetable data.
# A seed is selected from this pool for each generation so the
# result varies while the search remains tightly bounded.
SAFE_SEEDS = [3, 4, 5, 6, 9, 10, 12, 14, 15, 17, 18, 20]


# ============================================================
# Lab Subject Identification
# ============================================================

PRACTICAL_CODES = {
    "23MCA2P9",
    "23MCA2GP2",
    "23MCA4P14",
    "23MCA3P12",
    "23MCA3NP2",
    "23MCA1P5",
    "23MCA1GP1",
    "23CA2CP2",
    "23CA4CP6",
    "23CA5CP11",
    "23CA6CP15",
    "23CA4DP2A",       # TALLY PRIME
}


def is_lab_subject(subject_name, subject_code):

    name = (subject_name or "").strip().upper()
    code = (subject_code or "").strip().upper()

    if "LAB" in name:
        return True

    if code in PRACTICAL_CODES:
        return True

    return False


# ============================================================
# Class -> Classroom Mapping
# ============================================================

CLASSROOM_MAP = {
    "BCA1": "I BCA",
    "BCA2": "II BCA",
    "BCA3": "III BCA",
    "MCA1": "I MCA",
    "MCA2": "II MCA",
}


# ============================================================
# Shift Validation
# ============================================================


def valid_class_for_shift(class_name, shift):

    if isinstance(class_name, dict):
        class_name = class_name.get("class_name")

    if shift == "Shift I":
        return class_name in {
            "BCA1",
            "BCA2",
            "BCA3",
            "MCA1",
            "MCA2"
        }

    if shift == "Shift II":
        return class_name in {
            "BCA1",
            "BCA2"
        }

    return False


# ============================================================
# Slot Creation
# ============================================================


def create_slots():

    return [
        (day, period)
        for day in DAYS
        for period in PERIODS
    ]


# ============================================================
# Room Selection
# ============================================================


def get_room_id(
    class_name,
    subject_name,
    subject_code,
    classroom_ids,
    lab_room_id
):

    if is_lab_subject(subject_name, subject_code):
        return lab_room_id

    class_room_name = CLASSROOM_MAP.get(class_name)

    if not class_room_name:
        return None

    return classroom_ids.get(class_room_name)


# ============================================================
# Occurrence Creation
# ============================================================


def build_occurrences(subjects):

    occurrences = []

    for subject in subjects:

        weekly_periods = int(
            subject.get("weekly_periods", 0)
        )

        if weekly_periods <= 0:
            continue

        for occurrence_no in range(1, weekly_periods + 1):

            occurrences.append({
                "subject_id": subject["subject_id"],
                "subject_code": subject.get("subject_code", ""),
                "subject_name": subject.get("subject_name", ""),
                "class_name": subject["class_name"],
                "semester": subject["semester"],
                "faculty_id": subject.get("faculty_id"),
                "faculty_name": (
                    subject.get("faculty_name")
                    or "Faculty Not Assigned"
                ),
                "room_id": subject.get("room_id"),
                "occurrence_no": occurrence_no,
                "weekly_periods": weekly_periods,
            })

    return occurrences


# ============================================================
# Constraint Helpers
# ============================================================


def subject_daily_limit(weekly_periods):
    """
    Maximum occurrences of one subject on one day.

    This is calculated from the six available day orders instead of
    rejecting subjects with more than six weekly periods.

    Examples:
        4  -> 1/day
        5  -> 1/day
        6  -> 1/day
        7  -> 2/day
        12 -> 2/day
    """

    weekly_periods = int(weekly_periods)

    return max(
        1,
        (weekly_periods + len(DAYS) - 1) // len(DAYS)
    )


def same_subject_adjacent(
    subject_key,
    day,
    period,
    subject_periods
):

    periods = subject_periods.get(
        subject_key,
        {}
    ).get(day, set())

    return (
        (period - 1) in periods
        or (period + 1) in periods
    )


def class_has_slot(
    class_name,
    semester,
    day,
    period,
    class_slots
):

    return (
        class_name,
        semester,
        day,
        period
    ) in class_slots


def faculty_has_slot(
    faculty_id,
    day,
    period,
    faculty_slots
):

    if faculty_id in (None, ""):
        return False

    return (
        faculty_id,
        day,
        period
    ) in faculty_slots


def room_has_slot(
    room_id,
    day,
    period,
    room_slots
):

    if room_id in (None, ""):
        return False

    return (
        room_id,
        day,
        period
    ) in room_slots


# ============================================================
# Global Constraint-Based Solver
# ============================================================


def solve(
    occurrences,
    assignments,
    faculty_slots,
    room_slots,
    class_slots,
    subject_day_counts,
    subject_periods,
    class_days,
    class_day_loads,
    period_loads,
    class_remaining,
    subject_remaining,
    rng,
    max_nodes=100000,
    max_seconds=2.0
):
    """Fast bounded global backtracking solver."""

    slots = [
        (day, period)
        for day in DAYS
        for period in PERIODS
    ]

    search_state = {
        "nodes": 0,
        "start": time.monotonic(),
        "max_nodes": max_nodes,
        "max_seconds": max_seconds,
    }

    def backtrack(index):

        search_state["nodes"] += 1

        if search_state["nodes"] > search_state["max_nodes"]:
            return False

        if (
            time.monotonic()
            - search_state["start"]
            > search_state["max_seconds"]
        ):
            return False

        if index >= len(occurrences):
            return True

        occurrence = occurrences[index]

        class_name = occurrence["class_name"]
        semester = occurrence["semester"]
        subject_id = occurrence["subject_id"]

        class_key_base = (
            class_name,
            semester
        )

        subject_key = (
            class_name,
            semester,
            subject_id
        )

        # ----------------------------------------------------
        # Keep every active class represented on Day I-VI.
        # ----------------------------------------------------

        unused_class_days = (
            set(DAYS)
            - class_days[class_key_base]
        )

        force_new_class_day = (
            bool(unused_class_days)
            and class_remaining[class_name]
            == len(unused_class_days)
        )

        daily_limit = subject_daily_limit(
            occurrence["weekly_periods"]
        )

        candidates = []

        shuffled_slots = list(slots)
        rng.shuffle(shuffled_slots)

        for day, period in shuffled_slots:

            if (
                force_new_class_day
                and day not in unused_class_days
            ):
                continue

            day_count = subject_day_counts[
                subject_key
            ].get(day, 0)

            if day_count >= daily_limit:
                continue

            periods_for_subject = subject_periods[
                subject_key
            ][day]

            # Never place the same subject in adjacent periods.
            if (
                (period - 1) in periods_for_subject
                or (period + 1) in periods_for_subject
            ):
                continue

            if class_has_slot(
                class_name,
                semester,
                day,
                period,
                class_slots
            ):
                continue

            faculty_id = occurrence.get("faculty_id")

            if faculty_has_slot(
                faculty_id,
                day,
                period,
                faculty_slots
            ):
                continue

            room_id = occurrence.get("room_id")

            if room_has_slot(
                room_id,
                day,
                period,
                room_slots
            ):
                continue

            faculty_day_load = 0

            if faculty_id not in (None, ""):
                faculty_day_load = sum(
                    1
                    for item in faculty_slots
                    if item[0] == faculty_id
                    and item[1] == day
                )

            class_day_key = (
                class_name,
                semester,
                day
            )

            score = (
                day_count,
                class_day_loads[class_day_key],
                faculty_day_load,
                class_day_loads[class_day_key]
                if day in class_days[class_key_base]
                else -1,
                period % 2,
                rng.random(),
            )

            candidates.append((
                score,
                day,
                period
            ))

        candidates.sort(key=lambda item: item[0])

        for _, day, period in candidates:

            class_key = (
                class_name,
                semester,
                day,
                period
            )

            faculty_id = occurrence.get(
                "faculty_id"
            )

            faculty_key = None

            if faculty_id not in (None, ""):
                faculty_key = (
                    faculty_id,
                    day,
                    period
                )

            room_id = occurrence.get(
                "room_id"
            )

            room_key = None

            if room_id not in (None, ""):
                room_key = (
                    room_id,
                    day,
                    period
                )

            class_day_key = (
                class_name,
                semester,
                day
            )

            subject_periods[
                subject_key
            ][day].add(period)

            subject_day_counts[
                subject_key
            ][day] = (
                subject_day_counts[
                    subject_key
                ].get(day, 0)
                + 1
            )

            class_days[class_key_base].add(day)
            class_day_loads[class_day_key] += 1
            period_loads[period] += 1

            class_remaining[class_name] -= 1
            subject_remaining[subject_key] -= 1

            class_slots.add(class_key)

            if faculty_key:
                faculty_slots.add(faculty_key)

            if room_key:
                room_slots.add(room_key)

            assignments.append({
                **occurrence,
                "day_order": day,
                "period_no": period,
            })

            if backtrack(index + 1):
                return True

            assignments.pop()

            if room_key:
                room_slots.remove(room_key)

            if faculty_key:
                faculty_slots.remove(faculty_key)

            class_slots.remove(class_key)

            class_remaining[class_name] += 1
            subject_remaining[subject_key] += 1

            period_loads[period] -= 1
            class_day_loads[class_day_key] -= 1

            if class_day_loads[class_day_key] <= 0:
                class_days[class_key_base].discard(day)

            subject_day_counts[
                subject_key
            ][day] -= 1

            if subject_day_counts[
                subject_key
            ][day] <= 0:
                del subject_day_counts[
                    subject_key
                ][day]

            subject_periods[
                subject_key
            ][day].remove(period)

            if not subject_periods[
                subject_key
            ][day]:
                del subject_periods[
                    subject_key
                ][day]

        return False

    return backtrack(0), search_state


# ============================================================
# Final Validation
# ============================================================


def validate_timetable(assignments):

    class_slots = set()
    faculty_slots = set()
    room_slots = set()
    subject_counts = Counter()
    subject_periods = defaultdict(
        lambda: defaultdict(set)
    )
    class_days = defaultdict(set)

    for row in assignments:

        class_key = (
            row["class_name"],
            row["semester"],
            row["day_order"],
            row["period_no"]
        )

        if class_key in class_slots:
            return False, "Class timetable conflict."

        class_slots.add(class_key)

        faculty_id = row.get("faculty_id")

        if faculty_id not in (None, ""):

            faculty_key = (
                faculty_id,
                row["day_order"],
                row["period_no"]
            )

            if faculty_key in faculty_slots:
                return False, "Faculty timetable conflict."

            faculty_slots.add(faculty_key)

        room_id = row.get("room_id")

        if room_id not in (None, ""):

            room_key = (
                room_id,
                row["day_order"],
                row["period_no"]
            )

            if room_key in room_slots:
                return False, "Classroom timetable conflict."

            room_slots.add(room_key)

        subject_key = (
            row["class_name"],
            row["semester"],
            row["subject_id"]
        )

        subject_counts[subject_key] += 1

        subject_periods[
            subject_key
        ][row["day_order"]].add(
            int(row["period_no"])
        )

        class_days[
            (row["class_name"], row["semester"])
        ].add(row["day_order"])

    # --------------------------------------------------------
    # Weekly period, spread and non-consecutive validation
    # --------------------------------------------------------

    checked_subjects = set()

    for row in assignments:

        subject_key = (
            row["class_name"],
            row["semester"],
            row["subject_id"]
        )

        if subject_key in checked_subjects:
            continue

        checked_subjects.add(subject_key)

        expected = int(row["weekly_periods"])
        actual = subject_counts[subject_key]

        if actual != expected:
            return False, (
                f"Weekly period mismatch for "
                f"{row['subject_name']}."
            )

        daily_limit = subject_daily_limit(expected)
        subject_days = subject_periods[subject_key]

        # Each subject is spread over as many day orders as possible.
        expected_distinct_days = min(
            expected,
            len(DAYS)
        )

        if len(subject_days) != expected_distinct_days:
            return False, (
                f"Subject '{row['subject_name']}' is not distributed "
                f"across the required day orders."
            )

        for day, periods in subject_days.items():

            if len(periods) > daily_limit:
                return False, (
                    f"Subject '{row['subject_name']}' exceeds the "
                    f"maximum {daily_limit} periods on Day {day}."
                )

            sorted_periods = sorted(periods)

            for first, second in zip(
                sorted_periods,
                sorted_periods[1:]
            ):
                if second == first + 1:
                    return False, (
                        f"Subject '{row['subject_name']}' is assigned "
                        f"to consecutive periods on Day {day}."
                    )

    # --------------------------------------------------------
    # All six day orders for active classes
    # --------------------------------------------------------

    class_totals = Counter()

    for row in assignments:
        class_totals[
            (row["class_name"], row["semester"])
        ] += 1

    for class_key, total in class_totals.items():

        if total >= len(DAYS):

            if class_days[class_key] != set(DAYS):
                return False, (
                    f"{class_key[0]} does not contain entries "
                    f"across all Day I to Day VI."
                )

    return True, "Timetable is valid."


# ============================================================
# Main Generator
# ============================================================



def generate_smart_timetable(
    classes,
    subjects,
    classroom_ids,
    lab_room_id,
    shift,
    overlap_period=None,
    reserved_overlap_faculty_slots=None,
    reserved_overlap_room_slots=None
):
    """Generate a randomized, constraint-safe timetable quickly.

    The timetable is built one class at a time. Within each class a
    bounded backtracking search assigns the exact weekly-period totals while
    respecting subject spread, non-consecutive periods, and global faculty/LAB
    occupancy from already-scheduled classes.
    """

    # Existing entries in the opposite shift reserve faculty and room
    # resources during the time overlap (Shift I P5 vs Shift II P1).
    # Each reservation is a (resource_id, day_order) pair. Only the matching
    # overlap_period is blocked in the generated shift.
    overlap_period = (
        int(overlap_period) if overlap_period not in (None, "") else None
    )
    reserved_overlap_faculty_slots = {
        (str(resource_id).strip(), int(day_order))
        for resource_id, day_order in (reserved_overlap_faculty_slots or set())
        if resource_id not in (None, "")
    }
    reserved_overlap_room_slots = {
        (str(resource_id).strip(), int(day_order))
        for resource_id, day_order in (reserved_overlap_room_slots or set())
        if resource_id not in (None, "")
    }

    invalid_classes = [
        class_name
        for class_name in classes
        if not valid_class_for_shift(class_name, shift)
    ]

    if invalid_classes:
        return {
            "success": False,
            "message": "Invalid class for selected shift.",
            "timetable": []
        }

    prepared_subjects = []

    for subject in subjects:
        class_name = subject.get("class_name")

        if class_name not in classes:
            continue

        weekly_periods = int(subject.get("weekly_periods", 0))

        if weekly_periods <= 0:
            continue

        room_id = get_room_id(
            class_name,
            subject.get("subject_name"),
            subject.get("subject_code"),
            classroom_ids,
            lab_room_id
        )

        if room_id is None:
            return {
                "success": False,
                "message": (
                    f"Room not available for "
                    f"{subject.get('subject_name', 'subject')} "
                    f"in {class_name}."
                ),
                "timetable": []
            }

        subject_copy = dict(subject)
        subject_copy["room_id"] = room_id
        subject_copy["weekly_periods"] = weekly_periods
        prepared_subjects.append(subject_copy)

    if not prepared_subjects:
        return {
            "success": False,
            "message": "No subjects available.",
            "timetable": []
        }

    slots_per_class = len(DAYS) * len(PERIODS)

    class_subjects = defaultdict(list)
    class_totals = Counter()

    for subject in prepared_subjects:
        class_name = subject["class_name"]
        class_subjects[class_name].append(subject)
        class_totals[class_name] += int(subject["weekly_periods"])

    for class_name in classes:
        total = class_totals.get(class_name, 0)

        if total > slots_per_class:
            return {
                "success": False,
                "message": (
                    f"{class_name} requires {total} periods, "
                    f"but only {slots_per_class} slots are available."
                ),
                "timetable": []
            }

        if total < len(DAYS):
            return {
                "success": False,
                "message": (
                    f"{class_name} has only {total} periods, so all six "
                    "day orders cannot be represented with the current "
                    "distribution rule."
                ),
                "timetable": []
            }

    # ------------------------------------------------------------
    # Schedule the most constrained classes first.
    # ------------------------------------------------------------
    faculty_class_load = Counter()
    for subject in prepared_subjects:
        faculty_id = subject.get("faculty_id")
        if faculty_id not in (None, ""):
            faculty_class_load[faculty_id] += int(
                subject.get("weekly_periods", 0)
            )

    def class_priority(class_name):
        rows = class_subjects.get(class_name, [])
        faculty_load = sum(
            faculty_class_load.get(row.get("faculty_id"), 0)
            for row in rows
            if row.get("faculty_id") not in (None, "")
        )
        lab_count = sum(
            int(row.get("weekly_periods", 0))
            for row in rows
            if is_lab_subject(
                row.get("subject_name"),
                row.get("subject_code")
            )
        )
        return (
            -faculty_load,
            -lab_count,
            -class_totals.get(class_name, 0),
            classes.index(class_name)
        )

    class_order = sorted(classes, key=class_priority)

    global_faculty_slots = set()
    global_lab_slots = set()
    all_assignments = []

    def build_class_schedule(class_name, seed, max_nodes=60000, max_seconds=1.2):
        rows = list(class_subjects.get(class_name, []))

        rng = random.Random(seed)
        start_time = time.monotonic()
        nodes = 0

        class_slots = set()
        subject_counts = Counter()
        subject_days = defaultdict(set)
        subject_periods = defaultdict(lambda: defaultdict(set))

        remaining = {
            row["subject_id"]: int(row["weekly_periods"])
            for row in rows
        }

        by_id = {
            row["subject_id"]: row
            for row in rows
        }

        def available_slots(subject_id):
            row = by_id[subject_id]
            weekly = int(row["weekly_periods"])
            daily_limit = subject_daily_limit(weekly)
            faculty_id = row.get("faculty_id")
            practical = is_lab_subject(
                row.get("subject_name"),
                row.get("subject_code")
            )

            candidates = []

            for day in DAYS:
                day_count = len(subject_periods[subject_id][day])

                if day_count >= daily_limit:
                    continue

                for period in PERIODS:
                    if (day, period) in class_slots:
                        continue

                    placed = subject_periods[subject_id][day]
                    if (period - 1) in placed or (period + 1) in placed:
                        continue

                    if faculty_id not in (None, "") and (
                        faculty_id,
                        day,
                        period
                    ) in global_faculty_slots:
                        continue

                    if overlap_period is not None and period == overlap_period:
                        if faculty_id not in (None, "") and (
                            str(faculty_id).strip(), day
                        ) in reserved_overlap_faculty_slots:
                            continue

                        room_id = row.get("room_id")
                        if room_id not in (None, "") and (
                            str(room_id).strip(), day
                        ) in reserved_overlap_room_slots:
                            continue

                    if practical and (
                        day,
                        period
                    ) in global_lab_slots:
                        continue

                    candidates.append((day, period))

            return candidates

        def remaining_subject_days(subject_id):
            return max(
                0,
                min(
                    remaining[subject_id],
                    len(DAYS) - len(subject_days[subject_id])
                )
            )

        def pick_subject():
            active = [
                subject_id
                for subject_id, count in remaining.items()
                if count > 0
            ]

            if not active:
                return None, []

            best_id = None
            best_candidates = None
            best_key = None

            for subject_id in active:
                candidates = available_slots(subject_id)

                # Most constrained first. Prefer subjects with more
                # remaining periods and more heavily used faculty.
                faculty_id = by_id[subject_id].get("faculty_id")
                key = (
                    len(candidates),
                    -remaining[subject_id],
                    -faculty_class_load.get(faculty_id, 0),
                    rng.random()
                )

                if best_key is None or key < best_key:
                    best_key = key
                    best_id = subject_id
                    best_candidates = candidates

            return best_id, best_candidates or []

        def backtrack():
            nonlocal nodes
            nodes += 1

            if nodes > max_nodes:
                return False

            if time.monotonic() - start_time > max_seconds:
                return False

            subject_id, candidates = pick_subject()

            if subject_id is None:
                return True

            if not candidates:
                return False

            # Prefer less-used days/periods, but keep enough randomness
            # that repeated generation can produce different timetables.
            rng.shuffle(candidates)

            def candidate_score(slot):
                day, period = slot
                return (
                    len(subject_periods[subject_id][day]),
                    len(subject_days[subject_id]),
                    sum(1 for d, _ in class_slots if d == day),
                    sum(1 for _, p in class_slots if p == period),
                    period % 2,
                    rng.random()
                )

            candidates.sort(key=candidate_score)

            row = by_id[subject_id]
            faculty_id = row.get("faculty_id")
            practical = is_lab_subject(
                row.get("subject_name"),
                row.get("subject_code")
            )

            for day, period in candidates:
                class_slots.add((day, period))
                subject_counts[subject_id] += 1
                subject_days[subject_id].add(day)
                subject_periods[subject_id][day].add(period)
                remaining[subject_id] -= 1

                assignment = {
                    **row,
                    "day_order": day,
                    "period_no": period
                }
                current_index = len(class_result)
                class_result.append(assignment)

                faculty_key = None
                lab_key = None

                if faculty_id not in (None, ""):
                    faculty_key = (faculty_id, day, period)
                    global_faculty_slots.add(faculty_key)

                if practical:
                    lab_key = (day, period)
                    global_lab_slots.add(lab_key)

                # Forward check: every still-active subject must retain
                # at least one legal position.
                feasible = True
                for sid, count in remaining.items():
                    if count <= 0:
                        continue
                    if not available_slots(sid):
                        feasible = False
                        break

                if feasible and backtrack():
                    return True

                class_result.pop(current_index)

                if faculty_key:
                    global_faculty_slots.remove(faculty_key)

                if lab_key:
                    global_lab_slots.remove(lab_key)

                remaining[subject_id] += 1
                subject_periods[subject_id][day].remove(period)
                if not subject_periods[subject_id][day]:
                    del subject_periods[subject_id][day]
                subject_days[subject_id].discard(day)
                subject_counts[subject_id] -= 1
                class_slots.remove((day, period))

            return False

        class_result = []

        solved = backtrack()

        if not solved:
            return None, nodes

        # Validate exact weekly counts and local distribution.
        counts = Counter(
            row["subject_id"]
            for row in class_result
        )

        for row in rows:
            expected = int(row["weekly_periods"])
            if counts[row["subject_id"]] != expected:
                return None, nodes

            periods_by_day = defaultdict(list)
            for item in class_result:
                if item["subject_id"] == row["subject_id"]:
                    periods_by_day[item["day_order"]].append(
                        item["period_no"]
                    )

            daily_limit = subject_daily_limit(expected)
            if any(
                len(periods) > daily_limit
                for periods in periods_by_day.values()
            ):
                return None, nodes

            for periods in periods_by_day.values():
                periods.sort()
                for first, second in zip(periods, periods[1:]):
                    if second == first + 1:
                        return None, nodes

        return class_result, nodes

    # ------------------------------------------------------------
    # Bounded randomized attempts for the whole schedule.
    # ------------------------------------------------------------
    schedule_start = time.monotonic()
    max_total_seconds = 8.0
    best_message = (
        "Unable to generate a conflict-free timetable quickly. "
        "Please check faculty, laboratory, classroom, or "
        "weekly-period constraints."
    )

    for attempt in range(10):
        if time.monotonic() - schedule_start > max_total_seconds:
            break

        # Reset global occupancy for every complete attempt.
        global_faculty_slots.clear()
        global_lab_slots.clear()
        all_assignments = []

        seed = time.time_ns() + attempt * 1009
        complete = True

        attempt_rng = random.Random(seed)
        attempt_classes = list(class_order)
        if attempt > 0:
            attempt_rng.shuffle(attempt_classes)

        for index, class_name in enumerate(attempt_classes):
            class_result, _nodes = build_class_schedule(
                class_name,
                seed + index * 100003,
                max_nodes=60000,
                max_seconds=1.0
            )

            if class_result is None:
                complete = False
                break

            all_assignments.extend(class_result)

        if not complete:
            continue

        valid, message = validate_timetable(all_assignments)

        if not valid:
            best_message = message
            continue

        # Final class Day I-VI coverage check.
        class_days = defaultdict(set)
        for row in all_assignments:
            class_days[row["class_name"]].add(row["day_order"])

        coverage_ok = True
        for class_name in classes:
            if class_totals[class_name] >= len(DAYS):
                if class_days[class_name] != set(DAYS):
                    coverage_ok = False
                    break

        if not coverage_ok:
            best_message = "Generated timetable does not cover all six day orders."
            continue

        class_rank = {
            "BCA1": 1,
            "BCA2": 2,
            "BCA3": 3,
            "MCA1": 4,
            "MCA2": 5
        }

        all_assignments.sort(
            key=lambda x: (
                x["day_order"],
                class_rank.get(x["class_name"], 99),
                x["semester"],
                x["period_no"]
            )
        )

        return {
            "success": True,
            "message": "Smart timetable generated successfully.",
            "shift": shift,
            "timetable": all_assignments
        }

    return {
        "success": False,
        "message": best_message,
        "timetable": []
    }
