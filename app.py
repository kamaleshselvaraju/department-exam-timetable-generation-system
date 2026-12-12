import os
import secrets
import hashlib
import re
from datetime import date, datetime, timedelta, timezone

from flask import Flask, render_template, request, jsonify, redirect, session
from werkzeug.security import generate_password_hash, check_password_hash
import pymysql

from timetable_generator import (
    generate_smart_timetable,
    is_lab_subject,
    CLASSROOM_MAP,
    valid_class_for_shift,
)

# Load simple KEY=VALUE entries from the local .env file without requiring
# an additional package. Existing operating-system environment variables take
# precedence over values in .env. Never commit the real .env file.
def load_local_env():
    env_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env")
    if not os.path.isfile(env_path):
        return

    try:
        with open(env_path, "r", encoding="utf-8") as env_file:
            for raw_line in env_file:
                line = raw_line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue

                key, value = line.split("=", 1)
                key = key.strip()
                value = value.strip()

                if not key:
                    continue

                if len(value) >= 2 and value[0] == value[-1] and value[0] in ("\"", "'"):
                    value = value[1:-1]

                os.environ.setdefault(key, value)
    except OSError as exc:
        raise RuntimeError("Unable to read the local .env configuration file.") from exc


load_local_env()


def _configured_initial_password(role):
    """Return the configured shared initial password for a new account only."""
    env_name = {
        "faculty": "FACULTY_INITIAL_PASSWORD",
        "student": "STUDENT_INITIAL_PASSWORD",
    }.get(role)
    if not env_name:
        raise ValueError("Unsupported account role.")
    value = os.getenv(env_name, "")
    if not value or len(value) < 8:
        raise RuntimeError(
            f"{env_name} must be configured with at least 8 characters before creating new {role} accounts."
        )
    return value


app = Flask(__name__)

# Prefer a stable secret configured by the operator. The temporary fallback keeps a
# fresh local checkout runnable, but invalidates sessions after each restart.
_secret_key = os.getenv("FLASK_SECRET_KEY", "").strip()
if not _secret_key:
    _secret_key = secrets.token_hex(32)
    app.logger.warning(
        "FLASK_SECRET_KEY is not configured; using a temporary key. "
        "Set FLASK_SECRET_KEY in .env before regular use or deployment."
    )

_cookie_secure = os.getenv("SESSION_COOKIE_SECURE", "false").strip().lower() in {
    "1", "true", "yes", "on"
}

app.config.update(
    SECRET_KEY=_secret_key,
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    SESSION_COOKIE_SECURE=_cookie_secure,
    PERMANENT_SESSION_LIFETIME=timedelta(hours=8),
)

# =========================================================================================================================
#                                               Database Configuration
# =========================================================================================================================

# Defaults are intended for a local WAMP installation. Configure DB_* environment
# variables for other environments; do not use a root account in a deployed system.
HOST = os.getenv("DB_HOST", "localhost").strip() or "localhost"
USER = os.getenv("DB_USER", "root").strip() or "root"
PASSWORD = os.getenv("DB_PASSWORD", "")
DATABASE = os.getenv("DB_NAME", "department_demo").strip() or "department_demo"
try:
    PORT = int(os.getenv("DB_PORT", "3306"))
except ValueError as exc:
    raise RuntimeError("DB_PORT must be a valid integer.") from exc

if not 1 <= PORT <= 65535:
    raise RuntimeError("DB_PORT must be between 1 and 65535.")


def get_connection():

    return pymysql.connect(
        host=HOST,
        user=USER,
        password=PASSWORD,
        database=DATABASE,
        port=PORT,
        charset="utf8mb4",
        connect_timeout=5,
        cursorclass=pymysql.cursors.DictCursor,
        client_flag=pymysql.constants.CLIENT.FOUND_ROWS
    )

#=======================================
#  admin guard helper function
#=======================================

def admin_required():

    return "admin" in session


def admin_shift_required():
    """Return True only when an authenticated admin has selected a valid shift."""
    return admin_required() and session.get("admin_shift") in ("Shift I", "Shift II")


def active_shift_reference_exists(cursor, entity, record_id, shift):
    """Validate a faculty or classroom against the selected shift.

    Faculty login/list membership is faculty_shift. Teaching eligibility is
    faculty_teaching_shift, allowing cross-shift teaching without listing the
    faculty member as belonging to that other shift. The legacy faculty.shift
    column is retained for backward compatibility only.
    """
    queries = {
        "faculty": """
            SELECT faculty_id
            FROM faculty_teaching_shift
            WHERE faculty_id=%s AND shift=%s
        """,
        "classroom": """
            SELECT room_id
            FROM classroom
            WHERE room_id=%s AND shift=%s
        """,
    }
    sql = queries.get(entity)
    if not sql:
        raise ValueError("Unsupported shift-scoped reference type.")
    cursor.execute(sql, (record_id, shift))
    return cursor.fetchone() is not None


def cross_shift_faculty_overlap_exists(cursor, faculty_id, shift, day_order, period_no, exclude_timetable_id=None):
    """Check the only cross-shift timetable overlap: Shift I P5 / Shift II P1."""
    if shift == "Shift I" and int(period_no) == 5:
        other_shift, other_period = "Shift II", 1
    elif shift == "Shift II" and int(period_no) == 1:
        other_shift, other_period = "Shift I", 5
    else:
        return False

    sql = """
        SELECT timetable_id
        FROM department_timetable
        WHERE faculty_id=%s
          AND shift=%s
          AND day_order=%s
          AND period_no=%s
    """
    params = [faculty_id, other_shift, day_order, other_period]
    if exclude_timetable_id is not None:
        sql += " AND timetable_id!=%s"
        params.append(exclude_timetable_id)
    cursor.execute(sql, tuple(params))
    return cursor.fetchone() is not None

# faculty_shift is the canonical shift membership table; faculty.shift is legacy metadata.
#=======================================
#  faculty guard helper function
#=======================================

def faculty_required():

    return "faculty_id" in session

#=======================================
#  student guard helper function
#=======================================

def student_required():

    return "student_id" in session

#=======================================
#  database-error response helper
#=======================================

def database_error_response():

    return jsonify({
        "message": "Database error. Please try again."
    }), 500


def resolve_subject_faculty(cursor, shift, data):
    """Resolve a subject's faculty by immutable ID; support legacy name form fields."""
    requested_id = data.get("faculty_id")
    requested_name = str(data.get("faculty_name") or "").strip()
    if requested_id not in (None, ""):
        try:
            requested_id = int(requested_id)
        except (TypeError, ValueError):
            return None, None, "Invalid faculty selection."
        cursor.execute("""
            SELECT f.faculty_id, f.faculty_name
            FROM faculty f
            INNER JOIN faculty_teaching_shift fts ON fts.faculty_id=f.faculty_id
            WHERE f.faculty_id=%s AND fts.shift=%s
        """, (requested_id, shift))
        faculty = cursor.fetchone()
        if not faculty:
            return None, None, "Selected faculty is not available for teaching in the active shift."
        return faculty["faculty_id"], faculty["faculty_name"], None
    if not requested_name:
        return None, None, None
    cursor.execute("""
        SELECT DISTINCT f.faculty_id, f.faculty_name
        FROM faculty f
        INNER JOIN faculty_teaching_shift fts ON fts.faculty_id=f.faculty_id
        WHERE TRIM(UPPER(f.faculty_name))=TRIM(UPPER(%s)) AND fts.shift=%s
        ORDER BY f.faculty_id
    """, (requested_name, shift))
    matches = cursor.fetchall()
    if not matches:
        return None, None, "Selected faculty is not available for teaching in the active shift."
    if len(matches) != 1:
        return None, None, "This faculty name matches multiple records. Resolve the duplicate names before assigning it."
    return matches[0]["faculty_id"], matches[0]["faculty_name"], None


def check_subject_weekly_limit(cursor, subject_id, shift, exclude_timetable_id=None):
    cursor.execute("SELECT weekly_periods FROM subject WHERE subject_id=%s AND shift=%s", (subject_id, shift))
    subject = cursor.fetchone()
    if not subject:
        return {"error": "Selected subject does not belong to the active shift."}
    sql = "SELECT COUNT(*) AS used_periods FROM department_timetable WHERE subject_id=%s AND shift=%s"
    params = [subject_id, shift]
    if exclude_timetable_id is not None:
        sql += " AND timetable_id<>%s"
        params.append(exclude_timetable_id)
    cursor.execute(sql, tuple(params))
    used = int(cursor.fetchone()["used_periods"] or 0)
    allowed = int(subject["weekly_periods"] or 0)
    return {"used": used, "allowed": allowed, "remaining": max(0, allowed - used)}


# =========================================================================================================================
# Phase 2 authentication, validation, and response hardening
# Requires PHASE2_MIGRATION.sql to be applied to the target database first.
# =========================================================================================================================

LOGIN_MAX_FAILURES = 5
LOGIN_LOCK_MINUTES = 15
DUMMY_PASSWORD_HASH = generate_password_hash("phase2-dummy-password-not-a-real-account")


def _login_identifier_hash(identifier):
    normalized = str(identifier or "").strip().casefold()
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


def _login_lock_state(cursor, role, identifier_hash):
    cursor.execute("""
        INSERT IGNORE INTO login_attempts
            (account_role, identifier_hash, failed_attempts, locked_until)
        VALUES (%s, %s, 0, NULL)
    """, (role, identifier_hash))
    cursor.execute("""
        SELECT failed_attempts, locked_until,
               CASE WHEN locked_until IS NOT NULL AND locked_until > NOW() THEN 1 ELSE 0 END AS is_locked,
               GREATEST(0, TIMESTAMPDIFF(SECOND, NOW(), locked_until)) AS remaining_seconds
        FROM login_attempts
        WHERE account_role=%s AND identifier_hash=%s
        FOR UPDATE
    """, (role, identifier_hash))
    return cursor.fetchone()


def _record_login_failure(cursor, role, identifier_hash):
    state = _login_lock_state(cursor, role, identifier_hash)
    if state["is_locked"]:
        return int(state["remaining_seconds"] or 0)
    expired_lock = state.get("locked_until") is not None and not state["is_locked"]
    count = 1 if expired_lock else int(state["failed_attempts"] or 0) + 1
    cursor.execute("""
        UPDATE login_attempts
        SET failed_attempts=%s,
            locked_until=CASE WHEN %s >= %s THEN DATE_ADD(NOW(), INTERVAL 15 MINUTE) ELSE NULL END,
            updated_at=NOW()
        WHERE account_role=%s AND identifier_hash=%s
    """, (count, count, LOGIN_MAX_FAILURES, role, identifier_hash))
    return LOGIN_LOCK_MINUTES * 60 if count >= LOGIN_MAX_FAILURES else 0


def _clear_login_failures(cursor, role, identifier_hash):
    cursor.execute("""
        DELETE FROM login_attempts
        WHERE account_role=%s AND identifier_hash=%s
    """, (role, identifier_hash))


def _validate_login_payload(data, identifier_key):
    if not isinstance(data, dict):
        return "Invalid login request."
    identifier = str(data.get(identifier_key) or "").strip()
    password = data.get("password")
    if not identifier or not isinstance(password, str) or not password:
        return "Invalid username or password."
    return None


def _parse_whole_number(value, field_name):
    """Parse a positive or non-negative whole number without truncating decimals."""
    if isinstance(value, bool):
        raise ValueError(f"{field_name} must be a whole number.")
    text = str(value).strip()
    if not re.fullmatch(r"\d+", text):
        raise ValueError(f"{field_name} must be a whole number.")
    return int(text)


def _local_today():
    return datetime.now(timezone(timedelta(hours=5, minutes=30))).date()


def _validate_exam_payload(data, active_semester_type, active_academic_year):

    if not isinstance(data, dict):
        return "Please provide valid exam details."

    required = (
        "exam_name", "department", "semester", "subject_id",
        "exam_date", "session", "start_time", "end_time",
        "academic_year"
    )

    if any(data.get(key) in (None, "") for key in required):
        return "Please complete all required exam details."

    exam_name = str(data.get("exam_name") or "").strip()
    department = str(data.get("department") or "").strip().upper()

    if not exam_name:
        return "Exam name is required."

    if len(exam_name) > 100:
        return "Exam name must not exceed 100 characters."

    if not department:
        return "Department is required."

    try:
        semester = _parse_whole_number(data.get("semester"), "Exam semester")
    except (TypeError, ValueError):
        return "Invalid exam semester."

    if semester not in range(1, 7):
        return "Exam semester must be between 1 and 6."

    if active_semester_type not in ("Odd", "Even"):
        return "The active Odd/Even academic setting is invalid. Correct it before scheduling exams."

    if (
        active_semester_type == "Odd" and semester not in (1, 3, 5)
    ) or (
        active_semester_type == "Even" and semester not in (2, 4, 6)
    ):
        return f"Exam semester must match the active {active_semester_type} semester setting."

    try:
        exam_date = date.fromisoformat(str(data.get("exam_date")))
    except (TypeError, ValueError):
        return "Enter a valid exam date in YYYY-MM-DD format."

    if exam_date < _local_today():
        return "Past exam dates are not allowed."

    session_value = str(data.get("session") or "").strip().upper()

    if session_value not in ("FN", "AN"):
        return "Exam session must be FN or AN."

    time_pattern = re.compile(
        r"^(?:[01]\d|2[0-3]):[0-5]\d(?::[0-5]\d)?$"
    )

    start = str(data.get("start_time") or "").strip()
    end = str(data.get("end_time") or "").strip()

    if not time_pattern.fullmatch(start) or not time_pattern.fullmatch(end):
        return "Enter valid 24-hour exam times (HH:MM or HH:MM:SS)."

    try:
        start_time = datetime.strptime(
            start, "%H:%M:%S" if len(start) == 8 else "%H:%M"
        ).time()

        end_time = datetime.strptime(
            end, "%H:%M:%S" if len(end) == 8 else "%H:%M"
        ).time()

    except ValueError:
        return "Enter valid 24-hour exam times."

    if end_time <= start_time:
        return "Exam end time must be later than the start time."

    academic_year = str(data.get("academic_year") or "").strip()

    match = re.fullmatch(r"(\d{4})-(\d{4})", academic_year)

    if not match or int(match.group(2)) != int(match.group(1)) + 1:
        return "Academic year must use the format YYYY-YYYY (for example, 2026-2027)."

    # Verify against the currently active academic year.
    active_year = str(active_academic_year or "").strip()

    if not active_year:
        return "Active academic year is not configured."

    if academic_year != active_year:
        return (
            f"Exam academic year must match the active "
            f"academic year ({active_year})."
        )

    return None


def _session_account_version(role, account_id):
    table_map = {"admin": ("users", "user_id"), "faculty": ("faculty", "faculty_id"), "student": ("student", "student_id")}
    table, key = table_map[role]
    conn = get_connection()
    try:
        with conn.cursor() as cursor:
            cursor.execute(f"SELECT session_version FROM {table} WHERE {key}=%s", (account_id,))
            row = cursor.fetchone()
            return None if not row else int(row.get("session_version") or 0)
    finally:
        conn.close()


@app.after_request
def add_phase2_security_headers(response):
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
    # unsafe-inline is retained temporarily because this legacy application has inline handlers/scripts.
    # The policy still blocks plugins, foreign resources, framing and base-URL injection.
    response.headers.setdefault(
        "Content-Security-Policy",
        "default-src 'self'; base-uri 'self'; object-src 'none'; frame-ancestors 'none'; "
        "form-action 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; "
        "script-src 'self' 'unsafe-inline'; connect-src 'self'"
    )
    if _cookie_secure:
        response.headers.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
    return response


@app.before_request
def validate_authenticated_session():
    if request.endpoint == "static":
        return None

    if request.method in ("POST", "PUT", "PATCH", "DELETE"):
        origin = request.headers.get("Origin")
        fetch_site = request.headers.get("Sec-Fetch-Site", "").lower()
        if fetch_site == "cross-site":
            return jsonify({"success": False, "message": "Cross-site request rejected."}), 403
        if origin:
            from urllib.parse import urlparse
            if urlparse(origin).netloc.lower() != request.host.lower():
                return jsonify({"success": False, "message": "Cross-origin request rejected."}), 403

    if session.get("admin") and session.get("admin_user_id") is None:
        session.clear()
        return redirect("/admin_login")

    account_type = None
    account_id = None
    version_key = None
    if session.get("admin_user_id") is not None:
        account_type, account_id, version_key = "admin", session["admin_user_id"], "admin_session_version"
    elif session.get("faculty_id") is not None:
        account_type, account_id, version_key = "faculty", session["faculty_id"], "faculty_session_version"
    elif session.get("student_id") is not None:
        account_type, account_id, version_key = "student", session["student_id"], "student_session_version"
    else:
        return None

    try:
        conn = get_connection()
        try:
            with conn.cursor() as cursor:
                if account_type == "admin":
                    cursor.execute("SELECT user_id, session_version FROM users WHERE user_id=%s AND role='Admin'", (account_id,))
                    account = cursor.fetchone()
                elif account_type == "faculty":
                    cursor.execute("SELECT faculty_id, faculty_name, department, must_change_password, session_version FROM faculty WHERE faculty_id=%s", (account_id,))
                    account = cursor.fetchone()
                else:
                    cursor.execute("SELECT student_id, student_name, register_number, department, semester, shift, must_change_password, session_version FROM student WHERE student_id=%s", (account_id,))
                    account = cursor.fetchone()

                if not account or int(account.get("session_version") or 0) != int(session.get(version_key, -1)):
                    session.clear()
                    if request.path.startswith("/api") or request.is_json or request.path.startswith(("/get_", "/add_", "/update_", "/delete_", "/save_", "/generate_", "/replace_")):
                        return jsonify({"success": False, "message": "Your session has expired. Please log in again."}), 401
                    return redirect("/admin_login" if account_type == "admin" else ("/faculty_login" if account_type == "faculty" else "/student_login"))

                if account_type == "faculty":
                    session["faculty_name"] = account.get("faculty_name")
                    session["department"] = account.get("department")
                elif account_type == "student":
                    session["student_name"] = account.get("student_name")
                    session["student_register_number"] = account.get("register_number")
                    session["student_department"] = account.get("department")
                    session["student_semester"] = account.get("semester")
                    session["student_shift"] = account.get("shift")

                must_change = bool(account.get("must_change_password", 0))
                session["must_change_password"] = must_change
                if must_change and request.endpoint not in ("change_password", "logout", "student_logout"):
                    return redirect("/change_password")
        finally:
            conn.close()
    except pymysql.MySQLError:
        app.logger.exception("Unable to validate authenticated session")
        return jsonify({"success": False, "message": "Authentication service is temporarily unavailable. Please retry."}), 503

    return None


# =========================================================================================================================
#                                               Index
# =========================================================================================================================
@app.route("/")
def home():
    return render_template("index.html")


# =========================================================================================================================
#                                               Admin Login
# =========================================================================================================================

@app.route("/admin_login")
def admin_login():
    return render_template("admin/admin_login.html")


@app.route("/admin_login_check", methods=["POST"])
def admin_login_check():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        data = {}
    error = _validate_login_payload(data, "username")
    username = str(data.get("username") or "").strip()
    password = data.get("password") if isinstance(data, dict) else None
    role = "admin"
    identifier_hash = _login_identifier_hash(username)
    conn = None
    try:
        conn = get_connection()
        with conn.cursor() as cursor:
            state = _login_lock_state(cursor, role, identifier_hash)
            if state["is_locked"]:
                conn.commit()
                remaining = max(1, int(state["remaining_seconds"] or 0))
                return jsonify({"success": False, "message": f"Too many failed attempts. Try again in about {max(1, (remaining + 59)//60)} minute(s)."}), 429
            cursor.execute("SELECT user_id, username, password, session_version FROM users WHERE username=%s AND role='Admin' LIMIT 1", (username,))
            admin = cursor.fetchone()
            stored_hash = admin["password"] if admin and admin.get("password") else DUMMY_PASSWORD_HASH
            valid = bool(not error and check_password_hash(stored_hash, password))
            if not valid:
                lock_seconds = _record_login_failure(cursor, role, identifier_hash)
                conn.commit()
                if lock_seconds:
                    return jsonify({"success": False, "message": "Too many failed attempts. Account temporarily locked for 15 minutes."}), 429
                return jsonify({"success": False, "message": "Invalid Username or Password"}), 401
            _clear_login_failures(cursor, role, identifier_hash)
            conn.commit()
            session.clear()
            session.permanent = True
            session["admin"] = admin["username"]
            session["admin_user_id"] = admin["user_id"]
            session["admin_session_version"] = int(admin.get("session_version") or 0)
            return jsonify({"success": True, "redirect": "/select_shift"})
    except pymysql.MySQLError:
        if conn:
            conn.rollback()
        app.logger.exception("Admin login failed due to a database error")
        return jsonify({"success": False, "message": "Unable to complete login. Please try again."}), 503
    finally:
        if conn:
            conn.close()


@app.route("/select_shift")
def select_shift():

    if "admin" not in session:

        return redirect("/admin_login")

    return render_template(
        "admin/shift_selection.html"
    )

#=========================================================================================================================
#                                               shift-saving route
#=========================================================================================================================

@app.route("/set_admin_shift", methods=["POST"])
def set_admin_shift():

    if "admin" not in session:

        return jsonify({
            "success": False,
            "message": "Admin login required."
        })

    data = request.get_json()

    shift = data.get("shift")

    if shift not in ("Shift I", "Shift II"):

        return jsonify({
            "success": False,
            "message": "Invalid shift."
        })

    session["admin_shift"] = shift

    return jsonify({

        "success": True,

        "shift": shift

    })

#=========================================================================================================================
#                                               get admin shift
#=========================================================================================================================

@app.route("/get_admin_shift")
def get_admin_shift():

    if "admin" not in session:
        return jsonify({
            "success": False,
            "message": "Admin login required."
        })

    shift = session.get("admin_shift")

    if not shift:
        return jsonify({
            "success": False,
            "message": "Shift not selected."
        })

    return jsonify({
        "success": True,
        "shift": shift
    })

# =========================================================================================================================
#                                               Dashboard
# =========================================================================================================================

@app.route("/dashboard")
def dashboard():

    if not admin_required():
        return redirect("/admin_login")

    if "admin_shift" not in session:

        return redirect("/select_shift")

    return render_template("admin/dashboard.html",admin_shift=session["admin_shift"])

@app.route("/dashboard_count")
def dashboard_count():

    if not admin_required():

        return jsonify({
            "message": "Admin login required."
        }), 401

    if not admin_shift_required():
        return jsonify({"message": "Select an academic shift first."}), 403

    active_shift = session["admin_shift"]
    conn = get_connection()
    cursor=conn.cursor()
    cursor.execute("SELECT COUNT(*) total FROM faculty_shift WHERE shift=%s", (active_shift,))
    faculty=cursor.fetchone()["total"]

    cursor.execute("SELECT COUNT(*) total FROM subject WHERE shift=%s", (active_shift,))
    subject=cursor.fetchone()["total"]

    cursor.execute("SELECT COUNT(*) total FROM classroom WHERE shift=%s", (active_shift,))
    room=cursor.fetchone()["total"]

    cursor.execute("SELECT COUNT(*) total FROM student WHERE shift=%s", (active_shift,))
    student=cursor.fetchone()["total"]

    cursor.execute("SELECT COUNT(*) total FROM department_timetable WHERE shift=%s", (active_shift,))
    timetable=cursor.fetchone()["total"]

    cursor.execute("SELECT COUNT(*) total FROM exam_timetable WHERE shift=%s", (active_shift,))
    exam=cursor.fetchone()["total"]

    cursor.close()
    conn.close()

    return jsonify({

        "faculty":faculty,
        "subject":subject,
        "room":room,
        "student":student,
        "timetable":timetable,
        "exam":exam

    })

# =========================================================================================================================
#                                               Login out
# =========================================================================================================================
@app.route("/logout", methods=["POST"])
def logout():
    account_id = session.get("admin_user_id") or session.get("faculty_id") or session.get("student_id")
    account_type = "admin" if session.get("admin_user_id") else ("faculty" if session.get("faculty_id") else ("student" if session.get("student_id") else None))
    if account_type and account_id:
        table, key = {"admin": ("users", "user_id"), "faculty": ("faculty", "faculty_id"), "student": ("student", "student_id")}[account_type]
        conn = None
        try:
            conn = get_connection()
            with conn.cursor() as cursor:
                cursor.execute(f"UPDATE {table} SET session_version=session_version+1 WHERE {key}=%s", (account_id,))
            conn.commit()
        except pymysql.MySQLError:
            if conn:
                conn.rollback()
            app.logger.exception("Could not invalidate account session during logout")
        finally:
            if conn:
                conn.close()
    session.clear()
    return redirect("/")


@app.route("/change_password", methods=["GET", "POST"])
def change_password():
    role = "admin" if session.get("admin_user_id") else ("faculty" if session.get("faculty_id") else ("student" if session.get("student_id") else None))
    if not role:
        return redirect("/")
    if request.method == "GET":
        return render_template("change_password.html", must_change=bool(session.get("must_change_password")))

    current_password = request.form.get("current_password", "")
    new_password = request.form.get("new_password", "")
    confirm_password = request.form.get("confirm_password", "")
    if not current_password or len(new_password) < 8:
        return render_template("change_password.html", error="Enter your current password and a new password of at least 8 characters.", must_change=bool(session.get("must_change_password"))), 400
    if new_password != confirm_password:
        return render_template("change_password.html", error="The new password and confirmation do not match.", must_change=bool(session.get("must_change_password"))), 400

    table_info = {
        "admin": ("users", "user_id", session.get("admin_user_id"), "admin_session_version"),
        "faculty": ("faculty", "faculty_id", session.get("faculty_id"), "faculty_session_version"),
        "student": ("student", "student_id", session.get("student_id"), "student_session_version"),
    }
    table, key, account_id, version_key = table_info[role]
    conn = None
    try:
        conn = get_connection()
        with conn.cursor() as cursor:
            cursor.execute(f"SELECT password, session_version FROM {table} WHERE {key}=%s", (account_id,))
            row = cursor.fetchone()
            if not row or not row.get("password") or not check_password_hash(row["password"], current_password):
                return render_template("change_password.html", error="Current password is incorrect.", must_change=bool(session.get("must_change_password"))), 400
            cursor.execute(f"UPDATE {table} SET password=%s, must_change_password=0, session_version=session_version+1 WHERE {key}=%s" if role != "admin" else f"UPDATE {table} SET password=%s, session_version=session_version+1 WHERE {key}=%s", (generate_password_hash(new_password), account_id))
            new_version = int(row.get("session_version") or 0) + 1
        conn.commit()
        session[version_key] = new_version
        session["must_change_password"] = False
        return redirect("/select_shift" if role == "admin" else ("/faculty_dashboard" if role == "faculty" else "/student_dashboard"))
    except pymysql.MySQLError:
        if conn:
            conn.rollback()
        app.logger.exception("Password change failed")
        return render_template("change_password.html", error="Unable to change password. Please try again.", must_change=bool(session.get("must_change_password"))), 503
    finally:
        if conn:
            conn.close()


# =========================================================================================================================
#                                               Faculty Module
# =========================================================================================================================

@app.route("/faculty")
def faculty():

    if not admin_required():
        return redirect("/admin_login")

    if not admin_shift_required():
        return redirect("/select_shift")

    return render_template("admin/faculty.html", admin_shift=session["admin_shift"])


# Get Faculty

@app.route("/get_faculty")
def get_faculty():

    if not admin_shift_required():
        return jsonify({"message": "Admin login and shift selection required."}), 401

    conn = get_connection()
    cursor = conn.cursor()

    cursor.execute("""
        SELECT
            f.faculty_id,
            f.faculty_name,
            f.department,
            f.designation,
            f.email
        FROM faculty f
        INNER JOIN faculty_shift fs
            ON fs.faculty_id = f.faculty_id
        WHERE fs.shift=%s
        ORDER BY f.faculty_id
    """, (session["admin_shift"],))

    data = cursor.fetchall()
    cursor.close()
    conn.close()
    return jsonify(data)


@app.route("/get_teaching_faculty")
def get_teaching_faculty():
    """Return faculty authorized to teach in the selected shift."""
    if not admin_shift_required():
        return jsonify({"message": "Admin login and shift selection required."}), 401

    conn = get_connection()
    try:
        with conn.cursor() as cursor:
            cursor.execute("""
                SELECT DISTINCT f.faculty_id, f.faculty_name, f.department,
                                f.designation, f.email
                FROM faculty f
                INNER JOIN faculty_teaching_shift fts
                    ON fts.faculty_id=f.faculty_id
                WHERE fts.shift=%s
                ORDER BY f.faculty_id
            """, (session["admin_shift"],))
            data = cursor.fetchall()
    finally:
        conn.close()
    return jsonify(data)


@app.route("/add_faculty", methods=["POST"])
def add_faculty():

    if not admin_shift_required():
        return jsonify({"message": "Admin login and shift selection required."}), 401

    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({"message": "Invalid faculty data."}), 400
    faculty_name = str(data.get("faculty_name") or "").strip()
    department = str(data.get("department") or "").strip()
    designation = str(data.get("designation") or "").strip()
    email = str(data.get("email", "")).strip().lower()
    if not faculty_name or len(faculty_name) > 100 or not department or len(department) > 50 or len(designation) > 50:
        return jsonify({"message": "Enter a valid faculty name, department and designation within the allowed lengths."}), 400
    if not email or len(email) > 255:
        return jsonify({"message": "Email ID is required."}), 400
    if "@" not in email or "." not in email.split("@")[-1]:
        return jsonify({"message": "Enter a valid Email ID."}), 400

    conn = None
    cursor = None
    try:
        conn = get_connection()
        cursor = conn.cursor()

        # One faculty identity/email can belong to more than one shift.
        cursor.execute("""
            SELECT faculty_id, faculty_name
            FROM faculty
            WHERE LOWER(email)=%s
            LIMIT 1
        """, (email,))
        existing_faculty = cursor.fetchone()
        if existing_faculty:
            if str(existing_faculty["faculty_name"] or "").strip().casefold() != str(data.get("faculty_name") or "").strip().casefold():
                return jsonify({
                    "message": "This email already belongs to a different faculty identity. Check the faculty name and email."
                }), 400
            cursor.execute("""
                SELECT faculty_id
                FROM faculty_shift
                WHERE faculty_id=%s AND shift=%s
            """, (existing_faculty["faculty_id"], session["admin_shift"]))
            if cursor.fetchone():
                return jsonify({"message": "This faculty is already available in the active shift."}), 400
            cursor.execute("""
                INSERT INTO faculty_shift (faculty_id, shift)
                VALUES (%s, %s)
            """, (existing_faculty["faculty_id"], session["admin_shift"]))
            cursor.execute("""
                INSERT IGNORE INTO faculty_teaching_shift (faculty_id, shift)
                VALUES (%s, %s)
            """, (existing_faculty["faculty_id"], session["admin_shift"]))
            conn.commit()
            return jsonify({"message": "Existing faculty added to the active shift. Login credentials remain unchanged."})

        try:
            initial_password = _configured_initial_password("faculty")
        except RuntimeError as exc:
            return jsonify({"message": str(exc)}), 503

        password_hash = generate_password_hash(initial_password)
        cursor.execute("""
            INSERT INTO faculty
                (faculty_name, department, designation, email, password, shift, must_change_password)
            VALUES (%s, %s, %s, %s, %s, %s, 1)
        """, (
            faculty_name,
            department,
            designation,
            email,
            password_hash,
            session["admin_shift"]
        ))
        faculty_id = cursor.lastrowid
        cursor.execute("""
            INSERT INTO faculty_shift (faculty_id, shift)
            VALUES (%s, %s)
        """, (faculty_id, session["admin_shift"]))
        cursor.execute("""
            INSERT INTO faculty_teaching_shift (faculty_id, shift)
            VALUES (%s, %s)
        """, (faculty_id, session["admin_shift"]))
        conn.commit()

    except pymysql.IntegrityError as e:
        if conn:
            conn.rollback()
        print("Faculty Integrity Error:", e)
        return jsonify({"message": "Faculty could not be saved."}), 400
    except pymysql.MySQLError as e:
        if conn:
            conn.rollback()
        print("Faculty MySQL Error:", e)
        return jsonify({"message": "Database error while saving faculty."}), 500
    except Exception as e:
        if conn:
            conn.rollback()
        print("Unexpected Error:", e)
        return jsonify({"message": "Unexpected error while saving faculty."}), 500
    finally:
        if cursor:
            cursor.close()
        if conn:
            conn.close()

    return jsonify({
        "message": "Faculty account created successfully. Use the configured faculty initial password; the faculty member must change it at first login."
    })


@app.route("/update_faculty/<int:id>", methods=["PUT"])
def update_faculty(id):

    if not admin_shift_required():
        return jsonify({"message": "Admin login and shift selection required."}), 401

    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({"message": "Invalid faculty data."}), 400
    faculty_name = str(data.get("faculty_name") or "").strip()
    department = str(data.get("department") or "").strip()
    designation = str(data.get("designation") or "").strip()
    email = str(data.get("email", "")).strip().lower()
    if not faculty_name or len(faculty_name) > 100 or not department or len(department) > 50 or len(designation) > 50:
        return jsonify({"message": "Enter a valid faculty name, department and designation within the allowed lengths."}), 400
    if not email or len(email) > 255:
        return jsonify({"message": "Email ID is required."}), 400
    if "@" not in email or "." not in email.split("@")[-1]:
        return jsonify({"message": "Enter a valid Email ID."}), 400

    conn = None
    cursor = None
    try:
        conn = get_connection()
        cursor = conn.cursor()

        cursor.execute("""
            SELECT faculty_id
            FROM faculty_shift
            WHERE faculty_id=%s AND shift=%s
        """, (id, session["admin_shift"]))
        if not cursor.fetchone():
            return jsonify({"message": "Faculty is not available in the active shift."}), 404

        cursor.execute("""
            SELECT faculty_id
            FROM faculty
            WHERE LOWER(email)=%s AND faculty_id!=%s
            LIMIT 1
        """, (email, id))
        if cursor.fetchone():
            return jsonify({"message": "Email ID already belongs to another faculty."}), 400

        cursor.execute("""
            UPDATE faculty
            SET faculty_name=%s,
                department=%s,
                designation=%s,
                email=%s
            WHERE faculty_id=%s
        """, (
            faculty_name,
            department,
            designation,
            email,
            id
        ))
        cursor.execute("UPDATE subject SET faculty_name=%s WHERE faculty_id=%s", (faculty_name, id))
        conn.commit()

    except pymysql.IntegrityError as e:
        if conn:
            conn.rollback()
        print("Faculty Integrity Error:", e)
        return jsonify({"message": "Faculty could not be updated."}), 400
    except pymysql.MySQLError as e:
        if conn:
            conn.rollback()
        print("Faculty MySQL Error:", e)
        return jsonify({"message": "Database error while updating faculty."}), 500
    except Exception as e:
        if conn:
            conn.rollback()
        print("Unexpected Error:", e)
        return jsonify({"message": "Unexpected error while updating faculty."}), 500
    finally:
        if cursor:
            cursor.close()
        if conn:
            conn.close()

    return jsonify({"message": "Faculty Updated Successfully"})


@app.route("/delete_faculty/<int:id>", methods=["DELETE"])
def delete_faculty(id):

    if not admin_shift_required():
        return jsonify({"message": "Admin login and shift selection required."}), 401

    active_shift = session["admin_shift"]
    conn = None
    cursor = None
    try:
        conn = get_connection()
        cursor = conn.cursor()

        cursor.execute("""
            SELECT f.faculty_id, f.faculty_name, f.shift AS legacy_shift
            FROM faculty f
            INNER JOIN faculty_shift fs ON fs.faculty_id=f.faculty_id
            WHERE f.faculty_id=%s AND fs.shift=%s
            FOR UPDATE
        """, (id, active_shift))
        faculty = cursor.fetchone()
        if not faculty:
            return jsonify({"message": "Faculty not found in the active shift."}), 404

        faculty_name = faculty["faculty_name"]
        cursor.execute("""
            SELECT COUNT(*) AS count
            FROM subject
            WHERE shift=%s
              AND faculty_id=%s
        """, (active_shift, id))
        subject_usage = cursor.fetchone()["count"]

        cursor.execute("""
            SELECT COUNT(*) AS count
            FROM department_timetable
            WHERE faculty_id=%s AND shift=%s
        """, (id, active_shift))
        timetable_usage = cursor.fetchone()["count"]

        cursor.execute("""
            SELECT COUNT(*) AS count
            FROM exam_timetable
            WHERE faculty_id=%s AND shift=%s
        """, (id, active_shift))
        exam_usage = cursor.fetchone()["count"]

        if subject_usage or timetable_usage or exam_usage:
            return jsonify({
                "message": "Cannot remove this faculty from the active shift because the faculty is assigned to a subject, timetable, or exam."
            }), 409

        cursor.execute(
            "DELETE FROM faculty_shift WHERE faculty_id=%s AND shift=%s",
            (id, active_shift)
        )
        cursor.execute(
            "DELETE FROM faculty_teaching_shift WHERE faculty_id=%s AND shift=%s",
            (id, active_shift)
        )

        # Keep the faculty identity if it still has another shift membership
        # OR an explicit teaching assignment in another shift.
        cursor.execute("""
            SELECT shift
            FROM faculty_shift
            WHERE faculty_id=%s
            ORDER BY shift
            LIMIT 1
        """, (id,))
        remaining_membership = cursor.fetchone()
        cursor.execute("""
            SELECT shift
            FROM faculty_teaching_shift
            WHERE faculty_id=%s
            ORDER BY shift
            LIMIT 1
        """, (id,))
        remaining_teaching_shift = cursor.fetchone()

        if remaining_membership:
            cursor.execute("UPDATE faculty SET shift=%s WHERE faculty_id=%s", (remaining_membership["shift"], id))
        elif remaining_teaching_shift:
            cursor.execute("UPDATE faculty SET shift=%s WHERE faculty_id=%s", (remaining_teaching_shift["shift"], id))
        else:
            cursor.execute("DELETE FROM faculty WHERE faculty_id=%s", (id,))

        conn.commit()

    except pymysql.IntegrityError as e:
        if conn:
            conn.rollback()
        print("Faculty Integrity Error:", e)
        return jsonify({"message": "Faculty could not be removed."}), 400
    except pymysql.MySQLError as e:
        if conn:
            conn.rollback()
        print("Faculty MySQL Error:", e)
        return jsonify({"message": "Database error while removing faculty."}), 500
    except Exception as e:
        if conn:
            conn.rollback()
        print("Unexpected Error:", e)
        return jsonify({"message": "Unexpected error while removing faculty."}), 500
    finally:
        if cursor:
            cursor.close()
        if conn:
            conn.close()

    return jsonify({"message": "Faculty removed from the active shift successfully."})


# ===========================================================================================================================
#                                                   Subject Module
# ===========================================================================================================================

@app.route("/subject")
def subject():

    if not admin_required():
        return redirect("/admin_login")

    if not admin_shift_required():
        return redirect("/select_shift")

    return render_template("admin/subject.html", admin_shift=session["admin_shift"])


# Get All Subjects

@app.route("/get_subject")
def get_subject():

    if not admin_shift_required():
        return jsonify({"message": "Admin login and shift selection required."}), 401

    if not admin_required():

        return jsonify({
            "message": "Admin login required."
        }), 401

    conn = get_connection()
    cursor = conn.cursor()

    cursor.execute("SELECT * FROM subject WHERE shift=%s ORDER BY subject_id", (session["admin_shift"],))

    data = cursor.fetchall()

    cursor.close()
    conn.close()

    return jsonify(data)


# Add Subject

@app.route("/add_subject", methods=["POST"])
def add_subject():

    if not admin_shift_required():
        return jsonify({"message": "Admin login and shift selection required."}), 401

    if not admin_required():

        return jsonify({
            "message": "Admin login required."
        }), 401

    data = request.get_json(silent=True) or {}
    if not isinstance(data, dict):
        return jsonify({"message": "Invalid subject data."}), 400

    valid_semesters = {
        "BCA1": ("1", "2"),
        "BCA2": ("3", "4"),
        "BCA3": ("5", "6"),
        "MCA1": ("1", "2"),
        "MCA2": ("3", "4")
    }

    department = str(data.get("department", "")).strip().upper()
    semester = str(data.get("semester", "")).strip()

    if department not in valid_semesters or semester not in valid_semesters[department]:

        return jsonify({
            "message": "Invalid department and semester combination."
        }), 400

    subject_code = str(data.get("subject_code") or "").strip()
    subject_name = str(data.get("subject_name") or "").strip()
    if not subject_code or len(subject_code) > 20 or not subject_name or len(subject_name) > 100:
        return jsonify({"message": "Subject code and subject name are required and must be within their allowed lengths."}), 400
    data["subject_code"] = subject_code
    data["subject_name"] = subject_name

    try:
        weekly_periods = _parse_whole_number(data.get("weekly_periods", 4), "Weekly periods")
        if not 1 <= weekly_periods <= 30:
            raise ValueError
    except (TypeError, ValueError):
        return jsonify({
            "message": "Weekly periods must be a whole number from 1 to 30."
        }), 400

    conn = None
    cursor = None

    try:

        conn = get_connection()
        cursor = conn.cursor()

        faculty_id, faculty_name, faculty_error = resolve_subject_faculty(cursor, session["admin_shift"], data)
        if faculty_error:
            return jsonify({"message": faculty_error}), 400

    # duplicate check subject_id

        cursor.execute("""
            SELECT subject_id
            FROM subject
            WHERE subject_code=%s AND shift=%s
        """, (data["subject_code"], session["admin_shift"]))

        if cursor.fetchone():

            return jsonify({
                "message": "Subject code already exists."
            }), 409

        sql = """
        INSERT INTO subject
        (subject_code, subject_name, department, semester, faculty_name, faculty_id, weekly_periods, shift)
        VALUES (%s,%s,%s,%s,%s,%s,%s,%s)
        """

        cursor.execute(sql, (

            data["subject_code"],
            data["subject_name"],
            data["department"],
            data["semester"],
            faculty_name,
            faculty_id,
            weekly_periods,
            session["admin_shift"]

        ))

        conn.commit()

    except pymysql.IntegrityError as e:

        if conn:
            conn.rollback()

        print("subject Integrity Error:", e)

        return jsonify({
            "message": "subject could not be saved."
        }), 400

    except pymysql.MySQLError as e:

        if conn:
            conn.rollback()

        print("subject MySQL Error:", e)

        return database_error_response()

    except Exception as e:
        if conn:
            conn.rollback()
        print("Unexpected Error:", e)
        return database_error_response()

    finally:

        if cursor:
            cursor.close()

        if conn:
            conn.close()

    return jsonify({"message":"Subject Added Successfully"})


# Update Subject

@app.route("/update_subject/<int:id>", methods=["PUT"])
def update_subject(id):

    if not admin_shift_required():
        return jsonify({"message": "Admin login and shift selection required."}), 401

    if not admin_required():

        return jsonify({
            "message": "Admin login required."
        }), 401

    data = request.get_json(silent=True) or {}
    if not isinstance(data, dict):
        return jsonify({"message": "Invalid subject data."}), 400

    valid_semesters = {
        "BCA1": ("1", "2"),
        "BCA2": ("3", "4"),
        "BCA3": ("5", "6"),
        "MCA1": ("1", "2"),
        "MCA2": ("3", "4")
    }

    department = str(data.get("department", "")).strip().upper()
    semester = str(data.get("semester", "")).strip()

    if department not in valid_semesters or semester not in valid_semesters[department]:

        return jsonify({
            "message": "Invalid department and semester combination."
        }), 400

    subject_code = str(data.get("subject_code") or "").strip()
    subject_name = str(data.get("subject_name") or "").strip()
    if not subject_code or len(subject_code) > 20 or not subject_name or len(subject_name) > 100:
        return jsonify({"message": "Subject code and subject name are required and must be within their allowed lengths."}), 400
    data["subject_code"] = subject_code
    data["subject_name"] = subject_name

    try:
        weekly_periods = _parse_whole_number(data.get("weekly_periods", 4), "Weekly periods")
        if not 1 <= weekly_periods <= 30:
            raise ValueError
    except (TypeError, ValueError):
        return jsonify({
            "message": "Weekly periods must be a whole number from 1 to 30."
        }), 400

    conn = None
    cursor = None

    try:

        conn = get_connection()
        cursor = conn.cursor()

        faculty_id, faculty_name, faculty_error = resolve_subject_faculty(cursor, session["admin_shift"], data)
        if faculty_error:
            return jsonify({"message": faculty_error}), 400

# duplicate check subject_id

        cursor.execute("""
            SELECT subject_id
            FROM subject
            WHERE subject_code=%s
            AND shift=%s
            AND subject_id!=%s
        """, (data["subject_code"], session["admin_shift"], id))

        if cursor.fetchone():

            return jsonify({
                "message": "Subject code already exists."
            }), 409

        sql = """
        UPDATE subject
        SET
            subject_code=%s,
            subject_name=%s,
            department=%s,
            semester=%s,
            faculty_name=%s,
            faculty_id=%s,
            weekly_periods=%s
        WHERE subject_id=%s AND shift=%s
        """

        cursor.execute(sql, (

            data["subject_code"],
            data["subject_name"],
            data["department"],
            data["semester"],
            faculty_name,
            faculty_id,
            weekly_periods,
            id,
            session["admin_shift"]

        ))

        if cursor.rowcount == 0:
            conn.rollback()
            return jsonify({"message": "Subject not found in the active shift."}), 404

        conn.commit()

    except pymysql.IntegrityError as e:

        if conn:
            conn.rollback()

        print("Subject Integrity Error:", e)

        return jsonify({
            "message": "Subject could not be updated."
        }), 400

    except pymysql.MySQLError as e:

        if conn:
            conn.rollback()

        print("Subject MySQL Error:", e)

        return database_error_response()

    except Exception as e:
        if conn:
            conn.rollback()
        print("Unexpected Error:", e)
        return database_error_response()

    finally:

        if cursor:
            cursor.close()

        if conn:
            conn.close()

    return jsonify({"message":"Subject Updated Successfully"})


# Delete Subject

@app.route("/delete_subject/<int:id>", methods=["DELETE"])
def delete_subject(id):

    if not admin_shift_required():
        return jsonify({"message": "Admin login and shift selection required."}), 401

    if not admin_required():

        return jsonify({
            "message": "Admin login required."
        }), 401

    conn = None
    cursor = None

    try:

        conn = get_connection()
        cursor = conn.cursor()

        cursor.execute("""
            SELECT COUNT(*) AS count
            FROM department_timetable
            WHERE subject_id=%s
        """, (id,))

        timetable_usage = cursor.fetchone()["count"]

        cursor.execute("""
            SELECT COUNT(*) AS count
            FROM exam_timetable
            WHERE subject_id=%s
        """, (id,))

        exam_usage = cursor.fetchone()["count"]

        if timetable_usage > 0 or exam_usage > 0:

            return jsonify({
                "message":
                    "Cannot delete subject. Subject is currently used in a timetable or exam."
            }), 409

        cursor.execute(
            "DELETE FROM subject WHERE subject_id=%s AND shift=%s",
            (id, session["admin_shift"])
        )

        if cursor.rowcount == 0:
            conn.rollback()
            return jsonify({"message": "Subject not found in the active shift."}), 404

        conn.commit()

    except pymysql.IntegrityError as e:

        if conn:
            conn.rollback()

        print("Subject Integrity Error:", e)

        return jsonify({
            "message": "Subject could not be deleted."
        }), 400

    except pymysql.MySQLError as e:

        if conn:
            conn.rollback()

        print("Subject MySQL Error:", e)

        return database_error_response()

    except Exception as e:
        if conn:
            conn.rollback()
        print("Unexpected Error:", e)
        return database_error_response()

    finally:

        if cursor:
            cursor.close()

        if conn:
            conn.close()

    return jsonify({"message":"Subject Deleted Successfully"})


# ==========================================================================================================================
#                                                       Classroom Module
# ==========================================================================================================================

@app.route("/classroom")
def classroom():

    if not admin_required():
        return redirect("/admin_login")

    if not admin_shift_required():
        return redirect("/select_shift")

    return render_template("admin/classroom.html", admin_shift=session["admin_shift"])


# Get All Classrooms

@app.route("/get_room")
def get_room():

    if not admin_shift_required():
        return jsonify({"message": "Admin login and shift selection required."}), 401

    if not admin_required():

        return jsonify({
            "message": "Admin login required."
        }), 401

    conn = get_connection()
    cursor = conn.cursor()

    cursor.execute("SELECT * FROM classroom WHERE shift=%s ORDER BY room_id", (session["admin_shift"],))

    data = cursor.fetchall()

    cursor.close()
    conn.close()

    return jsonify(data)


# Add Classroom

@app.route("/add_room", methods=["POST"])
def add_room():

    if not admin_shift_required():
        return jsonify({"message": "Admin login and shift selection required."}), 401

    if not admin_required():

        return jsonify({
            "message": "Admin login required."
        }), 401

    data = request.get_json(silent=True) or {}
    if not isinstance(data, dict):
        return jsonify({"message": "Invalid classroom data."}), 400
    try:
        capacity = _parse_whole_number(data.get("capacity"), "Classroom capacity")
    except (TypeError, ValueError):
        return jsonify({"message": "Classroom capacity must be a positive whole number."}), 400
    if capacity <= 0 or capacity > 500:
        return jsonify({"message": "Classroom capacity must be between 1 and 500."}), 400
    if data.get("room_type") not in ("Classroom", "Lab"):
        return jsonify({"message": "Room type must be Classroom or Lab."}), 400
    room_number = str(data.get("room_number") or "").strip()
    room_name = str(data.get("room_name") or "").strip()
    if not room_number or len(room_number) > 20 or not room_name or len(room_name) > 100:
        return jsonify({"message": "Room number and room name are required (maximum 20 and 100 characters)."}), 400
    data["room_number"] = room_number
    data["room_name"] = room_name

    conn = None
    cursor = None

    try:

        conn = get_connection()
        cursor = conn.cursor()

        sql = """
        INSERT INTO classroom
        (room_number, room_name, room_type, capacity, shift)
        VALUES(%s,%s,%s,%s,%s)
        """

        cursor.execute(sql, (

            data["room_number"],
            data["room_name"],
            data["room_type"],
            capacity,
            session["admin_shift"]

        ))

        conn.commit()

    except pymysql.IntegrityError as e:

        if conn:
            conn.rollback()

        print("room Integrity Error:", e)

        return jsonify({
            "message": "room could not be saved."
        }), 400

    except pymysql.MySQLError as e:

        if conn:
            conn.rollback()

        print("room MySQL Error:", e)

        return database_error_response()

    except Exception as e:
        if conn:
            conn.rollback()
        print("Unexpected Error:", e)
        return database_error_response()

    finally:

        if cursor:
            cursor.close()

        if conn:
            conn.close()

    return jsonify({"message":"Room Added Successfully"})


# Update Classroom

@app.route("/update_room/<int:id>", methods=["PUT"])
def update_room(id):

    if not admin_shift_required():
        return jsonify({"message": "Admin login and shift selection required."}), 401

    if not admin_required():

        return jsonify({
            "message": "Admin login required."
        }), 401

    data = request.get_json(silent=True) or {}
    if not isinstance(data, dict):
        return jsonify({"message": "Invalid classroom data."}), 400
    try:
        capacity = _parse_whole_number(data.get("capacity"), "Classroom capacity")
    except (TypeError, ValueError):
        return jsonify({"message": "Classroom capacity must be a positive whole number."}), 400
    if capacity <= 0 or capacity > 500:
        return jsonify({"message": "Classroom capacity must be between 1 and 500."}), 400
    if data.get("room_type") not in ("Classroom", "Lab"):
        return jsonify({"message": "Room type must be Classroom or Lab."}), 400
    room_number = str(data.get("room_number") or "").strip()
    room_name = str(data.get("room_name") or "").strip()
    if not room_number or len(room_number) > 20 or not room_name or len(room_name) > 100:
        return jsonify({"message": "Room number and room name are required (maximum 20 and 100 characters)."}), 400
    data["room_number"] = room_number
    data["room_name"] = room_name

    conn = None
    cursor = None

    try:

        conn = get_connection()
        cursor = conn.cursor()

        sql = """
        UPDATE classroom
        SET
            room_number=%s,
            room_name=%s,
            room_type=%s,
            capacity=%s
        WHERE room_id=%s AND shift=%s
        """

        cursor.execute(sql, (

            data["room_number"],
            data["room_name"],
            data["room_type"],
            capacity,
            id,
            session["admin_shift"]

        ))

        if cursor.rowcount == 0:
            conn.rollback()
            return jsonify({"message": "Classroom not found in the active shift."}), 404

        conn.commit()

    except pymysql.IntegrityError as e:

        if conn:
            conn.rollback()

        print("room Integrity Error:", e)

        return jsonify({
            "message": "room could not be updated."
        }), 400

    except pymysql.MySQLError as e:

        if conn:
            conn.rollback()

        print("room MySQL Error:", e)

        return database_error_response()

    except Exception as e:
        if conn:
            conn.rollback()
        print("Unexpected Error:", e)
        return database_error_response()

    finally:

        if cursor:
            cursor.close()

        if conn:
            conn.close()

    return jsonify({"message":"Room Updated Successfully"})


# Delete Classroom

@app.route("/delete_room/<int:id>", methods=["DELETE"])
def delete_room(id):

    if not admin_shift_required():
        return jsonify({"message": "Admin login and shift selection required."}), 401

    if not admin_required():

        return jsonify({
            "message": "Admin login required."
        }), 401

    conn = None
    cursor = None

    try:

        conn = get_connection()
        cursor = conn.cursor()

        cursor.execute("""
            SELECT COUNT(*) AS count
            FROM department_timetable
            WHERE room_id=%s
        """, (id,))

        timetable_usage = cursor.fetchone()["count"]

        cursor.execute("""
            SELECT COUNT(*) AS count
            FROM exam_timetable
            WHERE room_id=%s
        """, (id,))

        exam_usage = cursor.fetchone()["count"]

        if timetable_usage > 0 or exam_usage > 0:

            return jsonify({
                "message":
                    "Cannot delete classroom. Classroom is currently assigned to a timetable or exam."
            }), 409

        cursor.execute(
            "DELETE FROM classroom WHERE room_id=%s AND shift=%s",
            (id, session["admin_shift"])
        )

        if cursor.rowcount == 0:
            conn.rollback()
            return jsonify({"message": "Classroom not found in the active shift."}), 404

        conn.commit()

    except pymysql.IntegrityError as e:

        if conn:
            conn.rollback()

        print("room Integrity Error:", e)

        return jsonify({
            "message": "room could not be deleted."
        }), 400

    except pymysql.MySQLError as e:

        if conn:
            conn.rollback()

        print("room MySQL Error:", e)

        return database_error_response()

    except Exception as e:
        if conn:
            conn.rollback()
        print("Unexpected Error:", e)
        return database_error_response()

    finally:

        if cursor:
            cursor.close()

        if conn:
            conn.close()

    return jsonify({"message":"Room Deleted Successfully"})

# ==========================================================================================================================
#                                                Department Timetable
# ==========================================================================================================================

@app.route("/department_timetable")
def department_timetable():

    if not admin_required():

        return redirect("/admin_login")

    if not admin_shift_required():
        return redirect("/select_shift")

    return render_template("admin/department_timetable.html")

#Get Timetable


# =========================================================================================================================
#                                               Smart Timetable
# =========================================================================================================================

@app.route("/smart_timetable")
def smart_timetable():

    if not admin_required():

        return redirect("/admin_login")

    if not admin_shift_required():
        return redirect("/select_shift")

    if session.get("admin_shift") not in ("Shift I", "Shift II"):

        return redirect("/select_shift")

    return render_template("admin/smart_timetable.html")


@app.route("/generate_smart_timetable", methods=["POST"])
def generate_smart_timetable_api():

    if not admin_required():

        return jsonify({
            "success": False,
            "message": "Admin login required.",
            "timetable": []
        }), 401


    shift = session.get("admin_shift")

    if shift not in ("Shift I", "Shift II"):

        return jsonify({
            "success": False,
            "message": "Please select a valid shift first.",
            "timetable": []
        }), 400


    if shift == "Shift I":

        classes = [
            "BCA1",
            "BCA2",
            "BCA3",
            "MCA1",
            "MCA2"
        ]

    else:

        classes = [
            "BCA1",
            "BCA2"
        ]


    conn = None
    cursor = None


    try:

        conn = get_connection()
        cursor = conn.cursor()


        # -----------------------------------------------------
        # Active academic settings
        # -----------------------------------------------------

        cursor.execute("""
            SELECT
                academic_year,
                semester_type
            FROM academic_settings
            ORDER BY setting_id DESC
            LIMIT 1
        """)

        settings = cursor.fetchone()


        if not settings:

            return jsonify({
                "success": False,
                "message": "Academic settings are not configured.",
                "timetable": []
            }), 400


        academic_year = settings.get("academic_year") or ""
        semester_type = settings.get("semester_type") or ""


        if semester_type == "Odd":

            class_semesters = {
                "BCA1": 1,
                "BCA2": 3,
                "BCA3": 5,
                "MCA1": 1,
                "MCA2": 3
            }

        elif semester_type == "Even":

            class_semesters = {
                "BCA1": 2,
                "BCA2": 4,
                "BCA3": 6,
                "MCA1": 2,
                "MCA2": 4
            }

        else:

            return jsonify({
                "success": False,
                "message": "Invalid semester type in academic settings.",
                "timetable": []
            }), 400


        # -----------------------------------------------------
        # Subjects + faculty
        # -----------------------------------------------------

        subjects = []


        for class_name in classes:

            semester = class_semesters[class_name]


            cursor.execute("""
                SELECT
                    s.subject_id,
                    s.subject_code,
                    s.subject_name,
                    s.semester,
                    s.department,
                    s.faculty_name AS subject_faculty_name,
                    s.weekly_periods,
                    f.faculty_id AS faculty_id,
                    f.faculty_name AS matched_faculty_name
                FROM subject s
                LEFT JOIN faculty f
                    ON f.faculty_id = s.faculty_id
                   AND EXISTS (
                       SELECT 1
                       FROM faculty_teaching_shift fts
                       WHERE fts.faculty_id = f.faculty_id
                         AND fts.shift = s.shift
                   )
                WHERE s.department = %s
                  AND s.semester = %s
                  AND s.shift = %s
                ORDER BY s.subject_id
            """, (
                class_name,
                semester,
                shift
            ))


            rows = cursor.fetchall()


            for row in rows:

                faculty_name = (
                    row.get("matched_faculty_name")
                    or row.get("subject_faculty_name")
                    or None
                )


                subjects.append({
                    "subject_id": row["subject_id"],
                    "subject_code": row["subject_code"] or "",
                    "subject_name": row["subject_name"] or "",
                    "semester": row["semester"],
                    "class_name": row["department"],
                    "faculty_name": faculty_name,
                    "weekly_periods": int(
                        row.get("weekly_periods") or 0
                    ),
                    "faculty_id": row.get("faculty_id")
                })


        if not subjects:

            return jsonify({
                "success": False,
                "message": "No subjects found for the active semester.",
                "timetable": []
            }), 400


        # -----------------------------------------------------
        # Classrooms
        # -----------------------------------------------------

        cursor.execute("""
            SELECT
                room_id,
                room_number,
                room_name,
                room_type
            FROM classroom
            WHERE shift=%s
            ORDER BY room_id
        """, (shift,))


        classroom_rows = cursor.fetchall()

        classroom_ids = {}
        room_names = {}
        lab_room_id = None


        for row in classroom_rows:

            room_id = row["room_id"]
            room_number = row.get("room_number") or ""
            room_name = row.get("room_name") or ""
            room_type = row.get("room_type") or ""

            if room_name:
                classroom_ids[room_name] = room_id

            room_names[room_id] = room_number or room_name

            if (
                room_type.strip().upper() == "LAB"
                or room_name.strip().upper() == "LAB"
                or room_number.strip().upper() == "LAB"
            ):
                lab_room_id = room_id


        required_class_rooms = {
            "BCA1": "I BCA",
            "BCA2": "II BCA",
            "BCA3": "III BCA",
            "MCA1": "I MCA",
            "MCA2": "II MCA"
        }


        for class_name in classes:

            room_name = required_class_rooms[class_name]

            if room_name not in classroom_ids:

                return jsonify({
                    "success": False,
                    "message": (
                        f"Classroom '{room_name}' "
                        f"not found for {class_name}."
                    ),
                    "timetable": []
                }), 400


        if lab_room_id is None:

            return jsonify({
                "success": False,
                "message": "LAB classroom not found.",
                "timetable": []
            }), 400


        # -----------------------------------------------------
        # Reserve resources used by the opposite shift during the
        # real-time overlap: Shift I P5 (13:10-14:05) overlaps
        # Shift II P1 (13:10-14:00).
        # -----------------------------------------------------

        other_shift = "Shift II" if shift == "Shift I" else "Shift I"
        generated_overlap_period = 5 if shift == "Shift I" else 1
        existing_overlap_period = 1 if shift == "Shift I" else 5
        other_classes = (
            ["BCA1", "BCA2"]
            if shift == "Shift I"
            else ["BCA1", "BCA2", "BCA3", "MCA1", "MCA2"]
        )
        other_pairs = [
            (class_name, class_semesters[class_name])
            for class_name in other_classes
        ]
        other_pair_condition = " OR ".join(
            "(t.department = %s AND t.semester = %s)"
            for _ in other_pairs
        )
        other_pair_params = [
            value
            for pair in other_pairs
            for value in pair
        ]

        cursor.execute(
            """
            SELECT
                t.day_order,
                t.faculty_id,
                t.room_id,
                f.faculty_id AS matched_faculty_id
            FROM department_timetable t
            LEFT JOIN subject s
                ON s.subject_id = t.subject_id
            LEFT JOIN faculty f
                ON f.faculty_id=s.faculty_id
               AND EXISTS (
                   SELECT 1
                   FROM faculty_teaching_shift fts
                   WHERE fts.faculty_id=f.faculty_id
                     AND fts.shift=s.shift
               )
            WHERE t.shift = %s
              AND t.period_no = %s
              AND ("""
            + other_pair_condition
            + ")",
            [other_shift, existing_overlap_period] + other_pair_params
        )
        opposite_shift_rows = cursor.fetchall()
        reserved_overlap_faculty_slots = set()
        reserved_overlap_room_slots = set()

        for opposite_row in opposite_shift_rows:
            day_order = int(opposite_row["day_order"])
            faculty_id = opposite_row.get("faculty_id")
            if faculty_id in (None, ""):
                faculty_id = opposite_row.get("matched_faculty_id")

            room_id = opposite_row.get("room_id")
            if faculty_id not in (None, ""):
                reserved_overlap_faculty_slots.add((faculty_id, day_order))
            if room_id not in (None, ""):
                reserved_overlap_room_slots.add((room_id, day_order))

        # -----------------------------------------------------
        # Generate with opposite-shift overlap reservations already
        # enforced by the solver, rather than blocking only at Replace.
        # -----------------------------------------------------

        result = generate_smart_timetable(
            classes=classes,
            subjects=subjects,
            classroom_ids=classroom_ids,
            lab_room_id=lab_room_id,
            shift=shift,
            overlap_period=generated_overlap_period,
            reserved_overlap_faculty_slots=reserved_overlap_faculty_slots,
            reserved_overlap_room_slots=reserved_overlap_room_slots
        )


        if result.get("success"):

            for row in result.get("timetable", []):

                row["shift"] = shift
                row["academic_year"] = academic_year
                row["semester_type"] = semester_type
                row["room_name"] = room_names.get(
                    row.get("room_id"),
                    ""
                )


        result["shift"] = shift
        result["academic_year"] = academic_year
        result["semester_type"] = semester_type

        return jsonify(result)


    except Exception as e:

        print(
            "Smart timetable generation error:",
            repr(e)
        )

        return jsonify({
            "success": False,
            "message": "Unable to generate Smart Timetable.",
            "timetable": []
        }), 500


    finally:

        if cursor:
            cursor.close()

        if conn:
            conn.close()



# =========================================================================================================================
#                                      Smart -> Manual Timetable Replacement
# =========================================================================================================================

@app.route("/replace_smart_timetable", methods=["POST"])
def replace_smart_timetable_api():

    if not admin_required():

        return jsonify({
            "success": False,
            "message": "Admin login required.",
            "replaced_count": 0
        }), 401

    shift = session.get("admin_shift")

    if shift not in ("Shift I", "Shift II"):

        return jsonify({
            "success": False,
            "message": "Please select a valid shift first.",
            "replaced_count": 0
        }), 400

    payload = request.get_json(silent=True) or {}
    timetable = payload.get("timetable")

    if not isinstance(timetable, list) or not timetable:

        return jsonify({
            "success": False,
            "message": "No generated Smart Timetable data was provided.",
            "replaced_count": 0
        }), 400

    conn = None
    cursor = None

    try:

        conn = get_connection()
        cursor = conn.cursor()

        # -----------------------------------------------------
        # Active academic settings
        # -----------------------------------------------------

        cursor.execute("""
            SELECT
                academic_year,
                semester_type
            FROM academic_settings
            ORDER BY setting_id DESC
            LIMIT 1
        """)

        settings = cursor.fetchone()

        if not settings:

            return jsonify({
                "success": False,
                "message": "Academic settings are not configured.",
                "replaced_count": 0
            }), 400

        academic_year = str(
            settings.get("academic_year") or ""
        ).strip()

        semester_type = str(
            settings.get("semester_type") or ""
        ).strip()

        requested_academic_year = str(
            payload.get("academic_year") or ""
        ).strip()

        requested_semester_type = str(
            payload.get("semester_type") or ""
        ).strip()

        requested_shift = str(
            payload.get("shift") or ""
        ).strip()

        if requested_shift and requested_shift != shift:

            return jsonify({
                "success": False,
                "message": "The generated timetable shift does not match the current admin shift.",
                "replaced_count": 0
            }), 400

        if requested_academic_year and requested_academic_year != academic_year:

            return jsonify({
                "success": False,
                "message": "The generated timetable academic year is no longer active. Generate a new timetable.",
                "replaced_count": 0
            }), 400

        if requested_semester_type and requested_semester_type != semester_type:

            return jsonify({
                "success": False,
                "message": "The generated timetable semester type is no longer active. Generate a new timetable.",
                "replaced_count": 0
            }), 400

        if semester_type == "Odd":

            class_semesters = {
                "BCA1": 1,
                "BCA2": 3,
                "BCA3": 5,
                "MCA1": 1,
                "MCA2": 3
            }

        elif semester_type == "Even":

            class_semesters = {
                "BCA1": 2,
                "BCA2": 4,
                "BCA3": 6,
                "MCA1": 2,
                "MCA2": 4
            }

        else:

            return jsonify({
                "success": False,
                "message": "Invalid semester type in academic settings.",
                "replaced_count": 0
            }), 400

        classes = (
            ["BCA1", "BCA2"]
            if shift == "Shift II"
            else ["BCA1", "BCA2", "BCA3", "MCA1", "MCA2"]
        )

        active_pairs = [
            (class_name, class_semesters[class_name])
            for class_name in classes
        ]

        # -----------------------------------------------------
        # Load authoritative subject + faculty data
        # -----------------------------------------------------

        subject_map = {}
        expected_counts = {}

        for class_name, semester in active_pairs:

            cursor.execute("""
                SELECT
                    s.subject_id,
                    s.subject_code,
                    s.subject_name,
                    s.semester,
                    s.department,
                    s.faculty_name AS subject_faculty_name,
                    s.weekly_periods,
                    f.faculty_id AS faculty_id,
                    f.faculty_name AS matched_faculty_name
                FROM subject s
                LEFT JOIN faculty f
                    ON f.faculty_id = s.faculty_id
                   AND EXISTS (
                       SELECT 1
                       FROM faculty_teaching_shift fts
                       WHERE fts.faculty_id = f.faculty_id
                         AND fts.shift = s.shift
                   )
                WHERE s.department = %s
                  AND s.semester = %s
                  AND s.shift = %s
                ORDER BY s.subject_id
            """, (class_name, semester, shift))

            rows = cursor.fetchall()

            for row in rows:

                subject_id = row["subject_id"]
                faculty_id = row.get("faculty_id")
                faculty_name = (
                    row.get("matched_faculty_name")
                    or row.get("subject_faculty_name")
                    or None
                )
                weekly_periods = int(
                    row.get("weekly_periods") or 0
                )

                subject_map[subject_id] = {
                    "subject_id": subject_id,
                    "subject_code": str(row.get("subject_code") or ""),
                    "subject_name": str(row.get("subject_name") or ""),
                    "semester": int(row["semester"]),
                    "department": str(row.get("department") or ""),
                    "faculty_id": faculty_id,
                    "faculty_name": faculty_name,
                    "weekly_periods": weekly_periods,
                }

                expected_counts[(class_name, semester, subject_id)] = weekly_periods

        # -----------------------------------------------------
        # Load authoritative classroom mapping
        # -----------------------------------------------------

        cursor.execute("""
            SELECT
                room_id,
                room_number,
                room_name,
                room_type
            FROM classroom
            WHERE shift=%s
            ORDER BY room_id
        """, (shift,))

        classroom_rows = cursor.fetchall()

        classroom_ids = {}
        lab_room_id = None

        for row in classroom_rows:

            room_id = row["room_id"]
            room_name = str(row.get("room_name") or "").strip()
            room_number = str(row.get("room_number") or "").strip()
            room_type = str(row.get("room_type") or "").strip()

            if room_name:
                classroom_ids[room_name] = room_id

            if (
                room_type.upper() == "LAB"
                or room_name.upper() == "LAB"
                or room_number.upper() == "LAB"
            ):
                lab_room_id = room_id

        required_rooms = {}

        for class_name in classes:

            required_room_name = CLASSROOM_MAP.get(class_name)

            if not required_room_name:

                return jsonify({
                    "success": False,
                    "message": f"No classroom mapping exists for {class_name}.",
                    "replaced_count": 0
                }), 400

            room_id = classroom_ids.get(required_room_name)

            if room_id is None:

                return jsonify({
                    "success": False,
                    "message": f"Classroom '{required_room_name}' not found for {class_name}.",
                    "replaced_count": 0
                }), 400

            required_rooms[class_name] = room_id

        if lab_room_id is None:

            return jsonify({
                "success": False,
                "message": "LAB classroom not found.",
                "replaced_count": 0
            }), 400

        # -----------------------------------------------------
        # Validate the generated timetable before modifying data
        # -----------------------------------------------------

        class_slots = set()
        faculty_slots = set()
        room_slots = set()
        subject_counts = {}
        subject_days = {}
        subject_periods_by_day = {}
        class_days = {class_name: set() for class_name in classes}
        validated_rows = []

        for entry in timetable:

            try:
                class_name = str(entry.get("class_name") or "").strip()
                semester = int(entry.get("semester"))
                day_order = int(entry.get("day_order"))
                period_no = int(entry.get("period_no"))
                subject_id = int(entry.get("subject_id"))
            except (TypeError, ValueError):

                return jsonify({
                    "success": False,
                    "message": "Generated timetable contains an invalid entry.",
                    "replaced_count": 0
                }), 400

            if class_name not in classes:

                return jsonify({
                    "success": False,
                    "message": f"Invalid class '{class_name}' for the selected shift.",
                    "replaced_count": 0
                }), 400

            if not valid_class_for_shift(class_name, shift):

                return jsonify({
                    "success": False,
                    "message": f"{class_name} is not allowed in {shift}.",
                    "replaced_count": 0
                }), 400

            expected_semester = class_semesters[class_name]

            if semester != expected_semester:

                return jsonify({
                    "success": False,
                    "message": f"Invalid semester for {class_name}. Expected semester {expected_semester}.",
                    "replaced_count": 0
                }), 400

            if day_order not in (1, 2, 3, 4, 5, 6):

                return jsonify({
                    "success": False,
                    "message": "Day order must be between 1 and 6.",
                    "replaced_count": 0
                }), 400

            if period_no not in (1, 2, 3, 4, 5):

                return jsonify({
                    "success": False,
                    "message": "Period number must be between 1 and 5.",
                    "replaced_count": 0
                }), 400

            subject = subject_map.get(subject_id)

            if not subject:

                return jsonify({
                    "success": False,
                    "message": f"Subject ID {subject_id} is not valid for the active semester.",
                    "replaced_count": 0
                }), 400

            if (
                subject["department"] != class_name
                or subject["semester"] != semester
            ):

                return jsonify({
                    "success": False,
                    "message": f"Subject '{subject['subject_name']}' does not belong to {class_name}, semester {semester}.",
                    "replaced_count": 0
                }), 400

            faculty_value = entry.get("faculty_id")

            if faculty_value in (None, "", "null"):
                faculty_id = None
            else:
                try:
                    faculty_id = int(faculty_value)
                except (TypeError, ValueError):

                    return jsonify({
                        "success": False,
                        "message": "Generated timetable contains an invalid faculty assignment.",
                        "replaced_count": 0
                    }), 400

            expected_faculty_id = subject.get("faculty_id")

            if expected_faculty_id in (None, ""):
                canonical_faculty_id = None
            else:
                canonical_faculty_id = int(expected_faculty_id)

            if faculty_id != canonical_faculty_id:

                return jsonify({
                    "success": False,
                    "message": f"Faculty assignment mismatch for {subject['subject_name']}. Generate a new timetable.",
                    "replaced_count": 0
                }), 400

            room_value = entry.get("room_id")

            if room_value in (None, "", "null"):

                return jsonify({
                    "success": False,
                    "message": f"Room assignment missing for {subject['subject_name']}.",
                    "replaced_count": 0
                }), 400

            try:
                room_id = int(room_value)
            except (TypeError, ValueError):

                return jsonify({
                    "success": False,
                    "message": "Generated timetable contains an invalid classroom assignment.",
                    "replaced_count": 0
                }), 400

            if is_lab_subject(
                subject["subject_name"],
                subject["subject_code"]
            ):
                expected_room_id = lab_room_id
            else:
                expected_room_id = required_rooms[class_name]

            if room_id != int(expected_room_id):

                return jsonify({
                    "success": False,
                    "message": f"Incorrect classroom assignment for {subject['subject_name']}. Generate a new timetable.",
                    "replaced_count": 0
                }), 400

            class_key = (
                class_name,
                semester,
                day_order,
                period_no
            )

            if class_key in class_slots:

                return jsonify({
                    "success": False,
                    "message": f"Class timetable conflict for {class_name} on Day {day_order}, Period {period_no}.",
                    "replaced_count": 0
                }), 400

            class_slots.add(class_key)
            class_days[class_name].add(day_order)

            if faculty_id is not None:

                faculty_key = (
                    faculty_id,
                    day_order,
                    period_no
                )

                if faculty_key in faculty_slots:

                    return jsonify({
                        "success": False,
                        "message": f"Faculty conflict detected on Day {day_order}, Period {period_no}.",
                        "replaced_count": 0
                    }), 400

                faculty_slots.add(faculty_key)

            room_key = (
                room_id,
                day_order,
                period_no
            )

            if room_key in room_slots:

                return jsonify({
                    "success": False,
                    "message": f"Classroom conflict detected on Day {day_order}, Period {period_no}.",
                    "replaced_count": 0
                }), 400

            room_slots.add(room_key)

            subject_key = (
                class_name,
                semester,
                subject_id
            )

            subject_counts[subject_key] = (
                subject_counts.get(subject_key, 0) + 1
            )

            subject_days.setdefault(subject_key, set()).add(day_order)
            subject_periods_by_day.setdefault(
                subject_key,
                {}
            ).setdefault(day_order, set()).add(period_no)

            validated_rows.append({
                "department": class_name,
                "semester": semester,
                "shift": shift,
                "day_order": day_order,
                "period_no": period_no,
                "subject_id": subject_id,
                "faculty_id": faculty_id,
                "room_id": room_id,
            })

        # Every active subject with weekly periods > 0 must occur exactly
        # as required. No active subject may be silently omitted.
        expected_total = 0

        for subject_key, expected in expected_counts.items():

            if expected <= 0:
                continue

            expected_total += expected
            actual = subject_counts.get(subject_key, 0)

            if actual != expected:

                subject = subject_map[subject_key[2]]

                return jsonify({
                    "success": False,
                    "message": (
                        f"Weekly period mismatch for {subject['subject_name']}. "
                        f"Expected {expected}, received {actual}."
                    ),
                    "replaced_count": 0
                }), 400

        if len(validated_rows) != expected_total:

            return jsonify({
                "success": False,
                "message": "The generated timetable total does not match the active subject requirements.",
                "replaced_count": 0
            }), 400

        # Every generated class should cover all six day orders when it has
        # a normal weekly timetable. This matches the Smart Generator rule.
        for class_name in classes:

            if class_days[class_name] != {1, 2, 3, 4, 5, 6}:

                return jsonify({
                    "success": False,
                    "message": f"{class_name} does not contain all six day orders.",
                    "replaced_count": 0
                }), 400

        # Do not allow the same subject to occupy adjacent periods on the
        # same day during controlled replacement.
        for subject_key, by_day in subject_periods_by_day.items():

            for periods in by_day.values():

                ordered = sorted(periods)

                if any(
                    second == first + 1
                    for first, second in zip(ordered, ordered[1:])
                ):

                    subject = subject_map[subject_key[2]]

                    return jsonify({
                        "success": False,
                        "message": f"Consecutive periods detected for {subject['subject_name']}. Generate a new timetable.",
                        "replaced_count": 0
                    }), 400

        # -----------------------------------------------------
        # Check overlapping time between shifts before replacing.
        # Shift I Period 5 (13:10-14:05) overlaps Shift II Period 1
        # (13:10-14:00). Validate generated entries against existing
        # active-semester rows in the opposite shift before any deletion.
        # -----------------------------------------------------

        other_shift = "Shift II" if shift == "Shift I" else "Shift I"
        generated_overlap_period = 5 if shift == "Shift I" else 1
        existing_overlap_period = 1 if shift == "Shift I" else 5

        other_classes = (
            ["BCA1", "BCA2"]
            if shift == "Shift I"
            else ["BCA1", "BCA2", "BCA3", "MCA1", "MCA2"]
        )
        other_pairs = [
            (class_name, class_semesters[class_name])
            for class_name in other_classes
        ]
        other_pair_condition = " OR ".join(
            "(t.department = %s AND t.semester = %s)"
            for _ in other_pairs
        )
        other_pair_params = [
            value
            for pair in other_pairs
            for value in pair
        ]

        cursor.execute(
            """
            SELECT
                t.timetable_id,
                t.department,
                t.semester,
                t.day_order,
                t.period_no,
                t.subject_id,
                t.faculty_id,
                t.room_id,
                f.faculty_id AS matched_faculty_id,
                s.subject_name
            FROM department_timetable t
            LEFT JOIN subject s
                ON s.subject_id = t.subject_id
            LEFT JOIN faculty f
                ON f.faculty_id=s.faculty_id
               AND EXISTS (
                   SELECT 1
                   FROM faculty_teaching_shift fts
                   WHERE fts.faculty_id=f.faculty_id
                     AND fts.shift=s.shift
               )
            WHERE t.shift = %s
              AND t.period_no = %s
              AND ("""
            + other_pair_condition
            + ")",
            [other_shift, existing_overlap_period] + other_pair_params
        )
        opposite_shift_rows = cursor.fetchall()
        opposite_rows_by_day = {}

        for opposite_row in opposite_shift_rows:
            opposite_rows_by_day.setdefault(
                int(opposite_row["day_order"]), []
            ).append(opposite_row)

        for generated_row in validated_rows:
            if int(generated_row["period_no"]) != generated_overlap_period:
                continue

            day_order = int(generated_row["day_order"])
            generated_faculty_id = generated_row.get("faculty_id")
            generated_room_id = generated_row.get("room_id")

            for opposite_row in opposite_rows_by_day.get(day_order, []):
                opposite_room_id = opposite_row.get("room_id")
                opposite_faculty_id = opposite_row.get("faculty_id")

                if opposite_faculty_id in (None, ""):
                    opposite_faculty_id = opposite_row.get("matched_faculty_id")

                if (
                    generated_room_id not in (None, "")
                    and opposite_room_id not in (None, "")
                    and int(generated_room_id) == int(opposite_room_id)
                ):
                    return jsonify({
                        "success": False,
                        "message": (
                            f"Replacement blocked: {shift} Period "
                            f"{generated_overlap_period} overlaps {other_shift} "
                            f"Period {existing_overlap_period} on Day {day_order}. "
                            f"Room ID {generated_room_id} is already assigned to "
                            f"{opposite_row['department']} in the other shift. "
                            "No manual timetable rows were changed."
                        ),
                        "replaced_count": 0
                    }), 400

                if (
                    generated_faculty_id not in (None, "")
                    and opposite_faculty_id not in (None, "")
                    and int(generated_faculty_id) == int(opposite_faculty_id)
                ):
                    return jsonify({
                        "success": False,
                        "message": (
                            f"Replacement blocked: faculty ID "
                            f"{generated_faculty_id} is assigned in both shifts "
                            f"during the overlapping period on Day {day_order}. "
                            "No manual timetable rows were changed."
                        ),
                        "replaced_count": 0
                    }), 400

        # -----------------------------------------------------
        # Atomic replacement transaction.
        # All affected tables now use InnoDB, so the original
        # timetable is restored automatically if any delete or insert
        # fails before the transaction commits.
        # -----------------------------------------------------

        conn.begin()

        try:
            # Lock the current active rows before replacing them. This
            # reduces the chance of concurrent changes during replacement.
            for class_name, semester in active_pairs:
                cursor.execute("""
                    SELECT timetable_id
                    FROM department_timetable
                    WHERE department = %s
                      AND semester = %s
                      AND shift = %s
                    FOR UPDATE
                """, (class_name, semester, shift))
                cursor.fetchall()

            # Delete only the active classes/semester for the selected shift.
            for class_name, semester in active_pairs:
                cursor.execute("""
                    DELETE FROM department_timetable
                    WHERE department = %s
                      AND semester = %s
                      AND shift = %s
                """, (class_name, semester, shift))

            # Insert the fully validated generated timetable.
            cursor.executemany("""
                INSERT INTO department_timetable
                (
                    department,
                    semester,
                    shift,
                    day_order,
                    period_no,
                    subject_id,
                    faculty_id,
                    room_id
                )
                VALUES
                (%s,%s,%s,%s,%s,%s,%s,%s)
            """, [
                (
                    row["department"],
                    row["semester"],
                    row["shift"],
                    row["day_order"],
                    row["period_no"],
                    row["subject_id"],
                    row["faculty_id"],
                    row["room_id"],
                )
                for row in validated_rows
            ])

            conn.commit()

        except Exception:
            # Restore the original rows by rolling back all changes in this
            # transaction. Do not attempt a manual compensating INSERT.
            conn.rollback()
            raise

        return jsonify({
            "success": True,
            "message": (
                "Smart Timetable replaced the Manual Department Timetable "
                f"for {shift}, {semester_type} Semester ({academic_year})."
            ),
            "replaced_count": len(validated_rows),
            "shift": shift,
            "academic_year": academic_year,
            "semester_type": semester_type
        })

    except pymysql.IntegrityError as e:

        if conn:
            conn.rollback()

        print(
            "Smart timetable replacement integrity error:",
            repr(e)
        )

        return jsonify({
            "success": False,
            "message": "Manual timetable replacement could not be completed.",
            "replaced_count": 0
        }), 400

    except pymysql.MySQLError as e:

        if conn:
            conn.rollback()

        print(
            "Smart timetable replacement MySQL error:",
            repr(e)
        )

        return jsonify({
            "success": False,
            "message": "Database error during Smart Timetable replacement.",
            "replaced_count": 0
        }), 500

    except Exception as e:

        if conn:
            conn.rollback()

        print(
            "Smart timetable replacement error:",
            repr(e)
        )

        return jsonify({
            "success": False,
            "message": "Unable to replace the Manual Department Timetable.",
            "replaced_count": 0
        }), 500

    finally:

        if cursor:
            cursor.close()

        if conn:
            conn.close()


# =========================================================================================================================
#                                               Department Timetable
# =========================================================================================================================

@app.route("/get_timetable")
def get_timetable():

    if not admin_shift_required():
        return jsonify({"message": "Admin login and shift selection required."}), 401

    if not admin_required():

        return jsonify({
            "message": "Admin login required."
        }), 401

    if "admin" not in session:
        return jsonify([])

    shift = session.get("admin_shift")

    if not shift:
        return jsonify([])

    conn = get_connection()
    cursor = conn.cursor()

    sql = """
    SELECT

        t.timetable_id,
        t.department,
        t.semester,
        t.shift,
        t.day_order,
        t.period_no,
        t.subject_id,
        s.subject_code,
        s.subject_name,
        t.faculty_id,
        f.faculty_name,
        t.room_id,
        c.room_number

    FROM department_timetable t

    INNER JOIN subject s
        ON t.subject_id = s.subject_id

    LEFT JOIN faculty f
        ON t.faculty_id = f.faculty_id

    LEFT JOIN classroom c
        ON t.room_id = c.room_id

    WHERE t.shift = %s

    # ORDER BY
    #     t.timetable_id,
    #     t.day_order,
    #     t.period_no,
    #     t.department,
    #     t.semester
    ORDER BY
    t.department,
    t.semester,
    t.day_order + 0,
    t.period_no
    """

    cursor.execute(sql, (shift,))

    data = cursor.fetchall()

    cursor.close()
    conn.close()

    return jsonify(data)


#Add Timetable (Duplicate Check)

@app.route("/add_timetable", methods=["POST"])
def add_timetable():

    if not admin_shift_required():
        return jsonify({"message": "Admin login and shift selection required."}), 401

    if not admin_required():

        return jsonify({
            "message": "Admin login required."
        }), 401

    data = request.get_json(silent=True) or {}

    if not isinstance(data, dict):
        return jsonify({"message": "Invalid timetable data."}), 400

    required_fields = ("department", "semester", "day_order", "period_no", "subject_id")
    if any(data.get(field) in (None, "") for field in required_fields):
        return jsonify({"message": "Please provide department, semester, day, period and subject."}), 400
    raw_day = data.get("day_order")
    raw_period = data.get("period_no")
    raw_semester = data.get("semester")
    if any(isinstance(value, bool) or not re.fullmatch(r"\d+", str(value or "")) for value in (raw_day, raw_period, raw_semester)):
        return jsonify({"message": "Day, period and semester must be whole numbers."}), 400
    day_value, period_value, semester_value = int(raw_day), int(raw_period), int(raw_semester)
    if not (1 <= day_value <= 6 and 1 <= period_value <= 5):
        return jsonify({"message": "Day must be 1-6 and period must be 1-5."}), 400

    if "admin" not in session:
        return jsonify({
            "message": "Admin login required."
        })

    shift = session.get("admin_shift")

    if not shift:
        return jsonify({
            "message": "Please select a shift first."
    })

    if shift == "Shift II" and data["department"] not in ("BCA1", "BCA2"):

        return jsonify({
            "message": "Shift II is available only for BCA I Year and BCA II Year."
        }), 400

    conn = None
    cursor = None

    try:

        conn = get_connection()
        cursor = conn.cursor()


    #subject conflict

        cursor.execute("""
            SELECT subject_id
            FROM subject
            WHERE subject_id=%s
            AND department=%s
            AND semester=%s
            AND shift=%s
        """, (
            data["subject_id"],
            data["department"],
            data["semester"],
            session["admin_shift"]
        ))

        if not cursor.fetchone():

            return jsonify({
                "message":
                    "Selected subject does not belong to this department and semester."
            }), 400

        limit_state = check_subject_weekly_limit(cursor, data["subject_id"], shift)
        if limit_state.get("error"):
            return jsonify({"message": limit_state["error"]}), 400
        if limit_state["remaining"] <= 0:
            return jsonify({
                "message": f"Weekly period limit reached for {data['department']} Semester {semester_value} ({shift}): {limit_state['used']} of {limit_state['allowed']} periods are already scheduled; 0 remaining.",
                "weekly_periods": limit_state["allowed"],
                "scheduled_periods": limit_state["used"],
                "remaining_periods": 0,
                "shift": shift,
                "semester": semester_value
            }), 409

    # Ensure selected faculty and classroom belong to the active shift.
        if data.get("faculty_id") not in (None, "") and not active_shift_reference_exists(
            cursor, "faculty", data["faculty_id"], shift
        ):
            return jsonify({"message": "Selected faculty does not belong to the active shift."}), 400

        if data.get("room_id") not in (None, "") and not active_shift_reference_exists(
            cursor, "classroom", data["room_id"], shift
        ):
            return jsonify({"message": "Selected classroom does not belong to the active shift."}), 400

    # Faculty Conflict

        if data.get("faculty_id") not in (None, ""):

            sql = """
            SELECT timetable_id
            FROM department_timetable

            WHERE faculty_id=%s
            AND shift=%s
            AND day_order=%s
            AND period_no=%s
            AND (
                semester IN (1,3,5)
                AND %s IN (1,3,5)
                OR
                semester IN (2,4,6)
                AND %s IN (2,4,6)
            )
            """

            cursor.execute(sql, (

                data["faculty_id"],
                shift,
                data["day_order"],
                data["period_no"],
                data["semester"],
                data["semester"]

            ))

            if cursor.fetchone():

                return jsonify({
                    "message": "Faculty already assigned."
                }), 409

            if cross_shift_faculty_overlap_exists(
                cursor,
                data["faculty_id"],
                shift,
                data["day_order"],
                data["period_no"]
            ):
                return jsonify({
                    "message": "Faculty is already assigned during the overlapping period in the other shift."
                }), 409

    # Room Conflict

        if data.get("room_id") not in (None, ""):

            sql = """
            SELECT timetable_id
            FROM department_timetable

            WHERE room_id=%s
            AND shift=%s
            AND day_order=%s
            AND period_no=%s
            AND (
                semester IN (1,3,5)
                AND %s IN (1,3,5)
                OR
                semester IN (2,4,6)
                AND %s IN (2,4,6)
            )
            """

            cursor.execute(sql, (

                data["room_id"],
                shift,
                data["day_order"],
                data["period_no"],
                data["semester"],
                data["semester"]

            ))

            if cursor.fetchone():

                return jsonify({
                    "message": "Room already occupied."
                }), 409

        # Department / Semester Slot Conflict

        sql = """
        SELECT timetable_id
        FROM department_timetable
        WHERE department=%s
        AND shift=%s
        AND day_order=%s
        AND period_no=%s
        AND (
            semester IN (1,3,5)
            AND %s IN (1,3,5)
            OR
            semester IN (2,4,6)
            AND %s IN (2,4,6)
        )
        """

        cursor.execute(sql, (
            data["department"],
            shift,
            data["day_order"],
            data["period_no"],
            data["semester"],
            data["semester"]
        ))

        if cursor.fetchone():

            return jsonify({
                "message":
                    "This department/semester already has a class scheduled in this slot."
            }), 409

    #insert timetable

        sql = """
        INSERT INTO department_timetable
        (
            department,
            semester,
            shift,
            day_order,
            period_no,
            subject_id,
            faculty_id,
            room_id
        )

        VALUES
        (%s,%s,%s,%s,%s,%s,%s,%s)
        """

        cursor.execute(sql, (

            data["department"],
            data["semester"],
            shift,
            data["day_order"],
            data["period_no"],
            data["subject_id"],

            data.get("faculty_id"),
            data.get("room_id")

        ))

        conn.commit()

    except pymysql.IntegrityError as e:

        if conn:
            conn.rollback()

        print("timetable Integrity Error:", e)

        return jsonify({
            "message": "timetable could not be saved."
        }), 400

    except pymysql.MySQLError as e:

        if conn:
            conn.rollback()

        print("timetable MySQL Error:", e)

        return database_error_response()

    except Exception as e:
        if conn:
            conn.rollback()
        print("Unexpected Error:", e)
        return database_error_response()

    finally:

        if cursor:
            cursor.close()

        if conn:
            conn.close()

    return jsonify({
        "message": "Timetable Saved Successfully"
    })



# Update Timetable

@app.route("/update_timetable/<int:id>", methods=["PUT"])
def update_timetable(id):

    if not admin_shift_required():
        return jsonify({"message": "Admin login and shift selection required."}), 401

    if not admin_required():

        return jsonify({
            "message": "Admin login required."
        }), 401

    data = request.get_json(silent=True) or {}
    if not isinstance(data, dict):
        return jsonify({"message": "Invalid timetable data."}), 400

    required_fields = ("department", "semester", "day_order", "period_no", "subject_id")
    if any(data.get(field) in (None, "") for field in required_fields):
        return jsonify({"message": "Please provide department, semester, day, period and subject."}), 400
    raw_day = data.get("day_order")
    raw_period = data.get("period_no")
    raw_semester = data.get("semester")
    if any(isinstance(value, bool) or not re.fullmatch(r"\d+", str(value or "")) for value in (raw_day, raw_period, raw_semester)):
        return jsonify({"message": "Day, period and semester must be whole numbers."}), 400
    day_value, period_value, semester_value = int(raw_day), int(raw_period), int(raw_semester)
    if not (1 <= day_value <= 6 and 1 <= period_value <= 5):
        return jsonify({"message": "Day must be 1-6 and period must be 1-5."}), 400

    shift = session.get("admin_shift")

    if not shift:
        return jsonify({
            "message": "Please select a shift first."
        })

    if shift == "Shift II" and data["department"] not in ("BCA1", "BCA2"):

        return jsonify({
            "message": "Shift II is available only for BCA I Year and BCA II Year."
        }), 400

    conn = None
    cursor = None

    try:

        conn = get_connection()
        cursor = conn.cursor()


    #subject conflict

        cursor.execute("""
            SELECT subject_id
            FROM subject
            WHERE subject_id=%s
            AND department=%s
            AND semester=%s
            AND shift=%s
        """, (
            data["subject_id"],
            data["department"],
            data["semester"],
            session["admin_shift"]
        ))

        if not cursor.fetchone():

            return jsonify({
                "message":
                    "Selected subject does not belong to this department and semester."
            }), 400

        limit_state = check_subject_weekly_limit(cursor, data["subject_id"], shift, exclude_timetable_id=id)
        if limit_state.get("error"):
            return jsonify({"message": limit_state["error"]}), 400
        if limit_state["remaining"] <= 0:
            return jsonify({
                "message": f"Weekly period limit reached for {data['department']} Semester {semester_value} ({shift}): {limit_state['used']} of {limit_state['allowed']} periods are already scheduled; 0 remaining.",
                "weekly_periods": limit_state["allowed"],
                "scheduled_periods": limit_state["used"],
                "remaining_periods": 0,
                "shift": shift,
                "semester": semester_value
            }), 409

    # Ensure selected faculty and classroom belong to the active shift.
        if data.get("faculty_id") not in (None, "") and not active_shift_reference_exists(
            cursor, "faculty", data["faculty_id"], shift
        ):
            return jsonify({"message": "Selected faculty does not belong to the active shift."}), 400

        if data.get("room_id") not in (None, "") and not active_shift_reference_exists(
            cursor, "classroom", data["room_id"], shift
        ):
            return jsonify({"message": "Selected classroom does not belong to the active shift."}), 400

    # Faculty Conflict

        if data.get("faculty_id") not in (None, ""):

            sql = """
            SELECT timetable_id
            FROM department_timetable
            WHERE faculty_id=%s
            AND shift=%s
            AND day_order=%s
            AND period_no=%s
            AND timetable_id!=%s
            AND (
                semester IN (1,3,5)
                AND %s IN (1,3,5)
                OR
                semester IN (2,4,6)
                AND %s IN (2,4,6)
            )
            """

            cursor.execute(sql, (
                data["faculty_id"],
                shift,
                data["day_order"],
                data["period_no"],
                id,
                data["semester"],
                data["semester"]
            ))

            if cursor.fetchone():

                return jsonify({
                    "message": "Faculty already assigned."
                }), 409

            if cross_shift_faculty_overlap_exists(
                cursor,
                data["faculty_id"],
                shift,
                data["day_order"],
                data["period_no"],
                exclude_timetable_id=id
            ):
                return jsonify({
                    "message": "Faculty is already assigned during the overlapping period in the other shift."
                }), 409

    # Room Conflict

        if data.get("room_id") not in (None, ""):

            sql = """
            SELECT timetable_id
            FROM department_timetable
            WHERE room_id=%s
            AND shift=%s
            AND day_order=%s
            AND period_no=%s
            AND (
                semester IN (1,3,5)
                AND %s IN (1,3,5)
                OR
                semester IN (2,4,6)
                AND %s IN (2,4,6)
            )
            AND timetable_id!=%s
            """

            cursor.execute(sql, (

                data["room_id"],
                shift,
                data["day_order"],
                data["period_no"],
                data["semester"],
                data["semester"],
                id

            ))

            if cursor.fetchone():

                return jsonify({
                    "message": "Room already occupied."
                }), 409

        # Department / Semester Slot Conflict

        sql = """
        SELECT timetable_id
        FROM department_timetable
        WHERE department=%s
        AND shift=%s
        AND day_order=%s
        AND period_no=%s
        AND timetable_id!=%s
        AND (
            semester IN (1,3,5)
            AND %s IN (1,3,5)
            OR
            semester IN (2,4,6)
            AND %s IN (2,4,6)
        )
        """

        cursor.execute(sql, (
            data["department"],
            shift,
            data["day_order"],
            data["period_no"],
            id,
            data["semester"],
            data["semester"]
        ))

        if cursor.fetchone():
            return jsonify({
                "message":
                    "This department/semester already has a class scheduled in this slot."
            }), 409


        # Update Timetable

        sql = """
        UPDATE department_timetable
        SET
            department=%s,
            semester=%s,
            shift=%s,
            day_order=%s,
            period_no=%s,
            subject_id=%s,
            faculty_id=%s,
            room_id=%s
        WHERE timetable_id=%s AND shift=%s
        """

        cursor.execute(sql, (

            data["department"],
            data["semester"],
            shift,
            data["day_order"],
            data["period_no"],
            data["subject_id"],
            data.get("faculty_id"),
            data.get("room_id"),
            id,
            shift

        ))

        if cursor.rowcount == 0:
            conn.rollback()
            return jsonify({"message": "Timetable entry not found in the active shift."}), 404

        conn.commit()

    except pymysql.IntegrityError as e:

        if conn:
            conn.rollback()

        print("timetable Integrity Error:", e)

        return jsonify({
            "message": "timetable could not be updated."
        }), 400

    except pymysql.MySQLError as e:

        if conn:
            conn.rollback()

        print("timetable MySQL Error:", e)

        return database_error_response()

    except Exception as e:
        if conn:
            conn.rollback()
        print("Unexpected Error:", e)
        return database_error_response()

    finally:

        if cursor:
            cursor.close()

        if conn:
            conn.close()


    return jsonify({
        "message": "Timetable Updated Successfully"
    })

# Delete Timetable

@app.route("/delete_timetable/<int:id>", methods=["DELETE"])
def delete_timetable(id):

    if not admin_shift_required():
        return jsonify({"message": "Admin login and shift selection required."}), 401

    if not admin_required():

        return jsonify({
            "message": "Admin login required."
        }), 401

    conn = None
    cursor = None

    try:

        conn = get_connection()

        cursor = conn.cursor()

        cursor.execute(

            "DELETE FROM department_timetable WHERE timetable_id=%s AND shift=%s",

            (id, session.get("admin_shift"))

        )

        if cursor.rowcount == 0:
            conn.rollback()
            return jsonify({"message": "Timetable entry not found in the active shift."}), 404

        conn.commit()

    except pymysql.IntegrityError as e:

        if conn:
            conn.rollback()

        print("timetable Integrity Error:", e)

        return jsonify({
            "message": "timetable could not be deleted."
        }), 400

    except pymysql.MySQLError as e:

        if conn:
            conn.rollback()

        print("timetable MySQL Error:", e)

        return database_error_response()

    except Exception as e:
        if conn:
            conn.rollback()
        print("Unexpected Error:", e)
        return database_error_response()

    finally:

        if cursor:
            cursor.close()

        if conn:
            conn.close()

    return jsonify({
        "message":"Timetable Deleted Successfully"
    })


# ==========================================================================================================================
#                                                   Exam Timetable
# ==========================================================================================================================

@app.route("/exam_timetable")
def exam_timetable():

    if not admin_required():

        return redirect("/admin_login")

    if not admin_shift_required():
        return redirect("/select_shift")

    return render_template("admin/exam_timetable.html")

#Get Exam

@app.route("/get_exam")
def get_exam():

    if not admin_shift_required():
        return jsonify({"message": "Admin login and shift selection required."}), 401

    if not admin_required():

        return jsonify({
            "message": "Admin login required."
        }), 401

    if "admin" not in session:
        return jsonify([])

    shift = session.get("admin_shift")

    if not shift:
        return jsonify([])

    conn = get_connection()
    cursor = conn.cursor()

    sql = """
    SELECT
        e.exam_id,
        e.academic_year,
        e.exam_name,
        e.department,
        e.semester,
        e.shift,
        e.subject_id,
        e.exam_date,
        e.session,
        e.start_time,
        e.end_time,
        e.room_id,
        e.faculty_id,
        s.subject_code,
        s.subject_name,
        f.faculty_name,
        c.room_number

    FROM exam_timetable e

    INNER JOIN subject s
        ON e.subject_id = s.subject_id

    INNER JOIN faculty f
        ON e.faculty_id = f.faculty_id

    INNER JOIN classroom c
        ON e.room_id = c.room_id

    WHERE e.shift = %s

    ORDER BY
        e.exam_date,
        e.department,
        e.semester
    """

    cursor.execute(sql, (shift,))
    data = cursor.fetchall()

    for row in data:

        # Date -> YYYY-MM-DD
        if row["exam_date"] is not None:
            row["exam_date"] = str(row["exam_date"])

        # Start Time
        if isinstance(row["start_time"], timedelta):
            seconds = int(row["start_time"].total_seconds())
            h = seconds // 3600
            m = (seconds % 3600) // 60
            row["start_time"] = f"{h:02d}:{m:02d}"
        else:
            row["start_time"] = str(row["start_time"])[:5]

        # End Time
        if isinstance(row["end_time"], timedelta):
            seconds = int(row["end_time"].total_seconds())
            h = seconds // 3600
            m = (seconds % 3600) // 60
            row["end_time"] = f"{h:02d}:{m:02d}"
        else:
            row["end_time"] = str(row["end_time"])[:5]

    cursor.close()
    conn.close()

    return jsonify(data)


# Get Exam Subjects by Department + Semester

@app.route("/get_exam_subjects")
def get_exam_subjects():

    if not admin_shift_required():
        return jsonify({"message": "Admin login and shift selection required."}), 401

    if not admin_required():

        return jsonify({
            "message": "Admin login required."
        }), 401

    department = request.args.get("department")
    semester = request.args.get("semester")

    if not department or not semester:

        return jsonify([])

    conn = get_connection()
    cursor = conn.cursor()

    sql = """
        SELECT
            subject_id,
            subject_code,
            subject_name
        FROM subject
        WHERE department=%s
        AND semester=%s
        AND shift=%s
        ORDER BY subject_id
    """

    cursor.execute(sql, (
        department,
        semester,
        session["admin_shift"]
    ))

    data = cursor.fetchall()

    cursor.close()
    conn.close()

    return jsonify(data)

#Add Exam

@app.route("/add_exam",methods=["POST"])
def add_exam():
    if not admin_shift_required():
        return jsonify({"message": "Admin login and shift selection required."}), 401
    data = request.get_json(silent=True) or {}
    if not isinstance(data, dict):
        return jsonify({"message": "Please provide valid exam details."}), 400

    shift = session["admin_shift"]
    if shift == "Shift II" and data.get("department") not in ("BCA1", "BCA2"):
        return jsonify({"message": "Shift II is available only for BCA I Year and BCA II Year."}), 400

    conn = None
    try:
        conn = get_connection()
        with conn.cursor() as cursor:
            cursor.execute("SELECT academic_year, semester_type FROM academic_settings ORDER BY setting_id DESC LIMIT 1")
            settings = cursor.fetchone() or {}
            validation_error = _validate_exam_payload(data, settings.get("semester_type"),settings.get("academic_year"))
            if validation_error:
                return jsonify({"message": validation_error}), 400

            department = str(data.get("department") or "").strip().upper()
            semester = int(data.get("semester"))
            valid_department_semesters = {"BCA1": (1, 2), "BCA2": (3, 4), "BCA3": (5, 6), "MCA1": (1, 2), "MCA2": (3, 4)}
            if department not in valid_department_semesters or semester not in valid_department_semesters[department]:
                return jsonify({"message": "Invalid department and semester combination."}), 400

            try:
                subject_id = _parse_whole_number(data.get("subject_id"), "Subject ID")
                room_id = _parse_whole_number(data.get("room_id"), "Room ID") if data.get("room_id") not in (None, "") else None
                faculty_id = _parse_whole_number(data.get("faculty_id"), "Faculty ID") if data.get("faculty_id") not in (None, "") else None
            except (TypeError, ValueError):
                return jsonify({"message": "Subject, classroom and faculty selections must be valid IDs."}), 400

            cursor.execute("""SELECT subject_id FROM subject WHERE subject_id=%s AND department=%s AND semester=%s AND shift=%s""", (subject_id, department, semester, shift))
            if not cursor.fetchone():
                return jsonify({"message": "Selected subject does not belong to this department, semester and shift."}), 400
            if faculty_id is not None and not active_shift_reference_exists(cursor, "faculty", faculty_id, shift):
                return jsonify({"message": "Selected faculty is not available for teaching in the active shift."}), 400
            if room_id is not None and not active_shift_reference_exists(cursor, "classroom", room_id, shift):
                return jsonify({"message": "Selected classroom does not belong to the active shift."}), 400

            if room_id is not None:
                cursor.execute("SELECT exam_id FROM exam_timetable WHERE exam_date=%s AND session=%s AND room_id=%s LIMIT 1", (data["exam_date"], data["session"].upper(), room_id))
                if cursor.fetchone():
                    return jsonify({"message": "Room already allotted for this date and session."}), 409
            if faculty_id is not None:
                cursor.execute("SELECT exam_id FROM exam_timetable WHERE exam_date=%s AND session=%s AND faculty_id=%s LIMIT 1", (data["exam_date"], data["session"].upper(), faculty_id))
                if cursor.fetchone():
                    return jsonify({"message": "Invigilator already assigned for this date and session."}), 409
            cursor.execute("""SELECT exam_id FROM exam_timetable WHERE department=%s AND semester=%s AND shift=%s AND exam_date=%s AND session=%s LIMIT 1""", (department, semester, shift, data["exam_date"], data["session"].upper()))
            if cursor.fetchone():
                return jsonify({"message": "This department/semester already has an exam scheduled in this session."}), 409

            cursor.execute("""INSERT INTO exam_timetable
                (academic_year, exam_name, department, semester, shift, subject_id, exam_date, session, start_time, end_time, room_id, faculty_id)
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""", (
                data["academic_year"].strip(), data["exam_name"].strip(), department, semester, shift, subject_id,
                data["exam_date"], data["session"].upper(), data["start_time"], data["end_time"], room_id, faculty_id
            ))
        conn.commit()
        return jsonify({"message": "Exam Saved Successfully"}), 201
    except pymysql.MySQLError:
        if conn: conn.rollback()
        app.logger.exception("Exam creation failed")
        return jsonify({"message": "Database error while saving exam."}), 500
    finally:
        if conn: conn.close()


@app.route("/update_exam/<int:id>",methods=["PUT"])
def update_exam(id):
    if not admin_shift_required():
        return jsonify({"message": "Admin login and shift selection required."}), 401
    data = request.get_json(silent=True) or {}
    if not isinstance(data, dict):
        return jsonify({"message": "Please provide valid exam details."}), 400
    shift = session["admin_shift"]
    if shift == "Shift II" and data.get("department") not in ("BCA1", "BCA2"):
        return jsonify({"message": "Shift II is available only for BCA I Year and BCA II Year."}), 400

    conn = None
    try:
        conn = get_connection()
        with conn.cursor() as cursor:
            cursor.execute("SELECT exam_id FROM exam_timetable WHERE exam_id=%s AND shift=%s", (id, shift))
            if not cursor.fetchone():
                return jsonify({"message": "Exam entry not found in the active shift."}), 404
            cursor.execute("SELECT academic_year, semester_type FROM academic_settings ORDER BY setting_id DESC LIMIT 1")
            settings = cursor.fetchone() or {}
            validation_error = _validate_exam_payload(data, settings.get("semester_type"),settings.get("academic_year"))
            if validation_error:
                return jsonify({"message": validation_error}), 400

            department = str(data.get("department") or "").strip().upper()
            semester = int(data.get("semester"))
            valid_department_semesters = {"BCA1": (1, 2), "BCA2": (3, 4), "BCA3": (5, 6), "MCA1": (1, 2), "MCA2": (3, 4)}
            if department not in valid_department_semesters or semester not in valid_department_semesters[department]:
                return jsonify({"message": "Invalid department and semester combination."}), 400
            try:
                subject_id = _parse_whole_number(data.get("subject_id"), "Subject ID")
                room_id = _parse_whole_number(data.get("room_id"), "Room ID") if data.get("room_id") not in (None, "") else None
                faculty_id = _parse_whole_number(data.get("faculty_id"), "Faculty ID") if data.get("faculty_id") not in (None, "") else None
            except (TypeError, ValueError):
                return jsonify({"message": "Subject, classroom and faculty selections must be valid IDs."}), 400

            cursor.execute("SELECT subject_id FROM subject WHERE subject_id=%s AND department=%s AND semester=%s AND shift=%s", (subject_id, department, semester, shift))
            if not cursor.fetchone():
                return jsonify({"message": "Selected subject does not belong to this department, semester and shift."}), 400
            if faculty_id is not None and not active_shift_reference_exists(cursor, "faculty", faculty_id, shift):
                return jsonify({"message": "Selected faculty is not available for teaching in the active shift."}), 400
            if room_id is not None and not active_shift_reference_exists(cursor, "classroom", room_id, shift):
                return jsonify({"message": "Selected classroom does not belong to the active shift."}), 400

            if room_id is not None:
                cursor.execute("SELECT exam_id FROM exam_timetable WHERE exam_date=%s AND session=%s AND room_id=%s AND exam_id<>%s LIMIT 1", (data["exam_date"], data["session"].upper(), room_id, id))
                if cursor.fetchone():
                    return jsonify({"message": "Room already allotted for this date and session."}), 409
            if faculty_id is not None:
                cursor.execute("SELECT exam_id FROM exam_timetable WHERE exam_date=%s AND session=%s AND faculty_id=%s AND exam_id<>%s LIMIT 1", (data["exam_date"], data["session"].upper(), faculty_id, id))
                if cursor.fetchone():
                    return jsonify({"message": "Invigilator already assigned for this date and session."}), 409
            cursor.execute("SELECT exam_id FROM exam_timetable WHERE department=%s AND semester=%s AND shift=%s AND exam_date=%s AND session=%s AND exam_id<>%s LIMIT 1", (department, semester, shift, data["exam_date"], data["session"].upper(), id))
            if cursor.fetchone():
                return jsonify({"message": "This department/semester already has an exam scheduled in this session."}), 409

            cursor.execute("""UPDATE exam_timetable SET academic_year=%s, exam_name=%s, department=%s, semester=%s,
                shift=%s, subject_id=%s, exam_date=%s, session=%s, start_time=%s, end_time=%s, room_id=%s, faculty_id=%s
                WHERE exam_id=%s AND shift=%s""", (
                data["academic_year"].strip(), data["exam_name"].strip(), department, semester, shift, subject_id,
                data["exam_date"], data["session"].upper(), data["start_time"], data["end_time"], room_id, faculty_id, id, shift
            ))
            if cursor.rowcount == 0:
                conn.rollback()
                return jsonify({"message": "Exam entry not found in the active shift."}), 404
        conn.commit()
        return jsonify({"message": "Exam Updated Successfully"})
    except pymysql.MySQLError:
        if conn: conn.rollback()
        app.logger.exception("Exam update failed")
        return jsonify({"message": "Database error while updating exam."}), 500
    finally:
        if conn: conn.close()


@app.route("/delete_exam/<int:id>",methods=["DELETE"])
def delete_exam(id):

    if not admin_shift_required():
        return jsonify({"message": "Admin login and shift selection required."}), 401

    if not admin_required():

        return jsonify({
            "message": "Admin login required."
        }), 401

    conn = None
    cursor = None

    try:

        conn = get_connection()
        cursor=conn.cursor()

        cursor.execute(
            "DELETE FROM exam_timetable WHERE exam_id=%s AND shift=%s",
            (id, session.get("admin_shift"))
        )

        if cursor.rowcount == 0:
            conn.rollback()
            return jsonify({"message": "Exam entry not found in the active shift."}), 404

        conn.commit()

    except pymysql.IntegrityError as e:

        if conn:
            conn.rollback()

        print("exam Integrity Error:", e)

        return jsonify({
            "message": "exam could not be deleted."
        }), 400

    except pymysql.MySQLError as e:

        if conn:
            conn.rollback()

        print("exam MySQL Error:", e)

        return database_error_response()

    except Exception as e:
        if conn:
            conn.rollback()
        print("Unexpected Error:", e)
        return database_error_response()

    finally:

        if cursor:
            cursor.close()

        if conn:
            conn.close()

    return jsonify({"message":"Deleted Successfully"})


#==========================================================================================================================
#                                                   Student Module
#==========================================================================================================================

@app.route("/student")
def student():

    if not admin_required():
        return redirect("/admin_login")

    if not admin_shift_required():
        return redirect("/select_shift")

    return render_template("admin/student.html", admin_shift=session["admin_shift"])


# Get All Students

@app.route("/get_student")
def get_student():

    if not admin_shift_required():
        return jsonify({"message": "Admin login and shift selection required."}), 401

    if not admin_required():

        return jsonify({
            "message": "Admin login required."
        }), 401

    conn = get_connection()
    cursor = conn.cursor()

    cursor.execute("""
        SELECT
            student_id,
            register_number,
            student_name,
            department,
            semester,
            shift
        FROM student
        WHERE shift=%s
        ORDER BY student_id
    """, (session["admin_shift"],))

    data = cursor.fetchall()

    cursor.close()
    conn.close()

    return jsonify(data)


# Add Student

@app.route("/add_student", methods=["POST"])
def add_student():

    if not admin_shift_required():
        return jsonify({"message": "Admin login and shift selection required."}), 401

    if not admin_required():

        return jsonify({
            "message": "Admin login required."
        }), 401

    data = request.get_json(silent=True) or {}
    if not isinstance(data, dict):
        return jsonify({"message": "Invalid student data."}), 400

    register_number = str(data.get("register_number") or "").strip()
    student_name = str(data.get("student_name") or "").strip()
    department = str(data.get("department") or "").strip().upper()
    semester = data.get("semester")
    shift = session["admin_shift"]

    try:
        semester_num = _parse_whole_number(semester, "Semester")
    except (TypeError, ValueError):
        return jsonify({
            "message": "Invalid semester."
        }), 400


    # Validate the complete student record before writing it.
    if department not in ("BCA", "MCA"):
        return jsonify({"message": "Department must be BCA or MCA."}), 400
    max_semester = 6 if department == "BCA" else 4
    if not 1 <= semester_num <= max_semester:
        return jsonify({"message": f"{department} semester must be between 1 and {max_semester}."}), 400
    if not str(register_number or "").strip() or len(str(register_number).strip()) > 30:
        return jsonify({"message": "Register number is required and must not exceed 30 characters."}), 400
    if not str(student_name or "").strip() or len(str(student_name).strip()) > 100:
        return jsonify({"message": "Student name is required and must not exceed 100 characters."}), 400

    # Validation

    if not register_number:
        return jsonify({
            "message": "Register Number is required."
        })

    if not student_name:
        return jsonify({
            "message": "Student Name is required."
        })

    if not department:
        return jsonify({
            "message": "Department is required."
        })

    if not semester:
        return jsonify({
            "message": "Semester is required."
        })


    # Validate Shift

    if shift not in ("Shift I", "Shift II"):

        return jsonify({
            "message": "Invalid shift."
        }), 400


    # Shift II is allowed only for BCA I Year and BCA II Year
    # BCA Semester 1,2 = I Year
    # BCA Semester 3,4 = II Year

    if (
        shift == "Shift II"
        and not (
            department == "BCA"
            and semester_num in (1, 2, 3, 4)
        )
    ):

        return jsonify({
            "message":
                "Shift II is available only for BCA I Year and BCA II Year."
        }), 400

    conn = None
    cursor = None

    try:


        conn = get_connection()
        cursor = conn.cursor()


        # Check duplicate register number

        cursor.execute("""
            SELECT student_id
            FROM student
            WHERE register_number=%s
        """, (register_number,))


        if cursor.fetchone():

            return jsonify({
                "message": "Register Number already exists."
            }), 409


        # A shared initial password is applied only to newly created student accounts.
        try:
            initial_password = _configured_initial_password("student")
        except RuntimeError as exc:
            return jsonify({"message": str(exc)}), 503

        password_hash = generate_password_hash(initial_password)

        # Insert student

        cursor.execute("""
            INSERT INTO student
            (
                register_number,
                student_name,
                department,
                semester,
                shift,
                password,
                must_change_password
            )
            VALUES (%s,%s,%s,%s,%s,%s,1)
        """, (
            register_number,
            student_name,
            department,
            semester,
            shift,
            password_hash
        ))


        conn.commit()

    except pymysql.IntegrityError as e:

        if conn:
            conn.rollback()

        print("student Integrity Error:", e)

        return jsonify({
            "message": "student could not be saved."
        }), 400

    except pymysql.MySQLError as e:

        if conn:
            conn.rollback()

        print("student MySQL Error:", e)

        return database_error_response()

    except Exception as e:
        if conn:
            conn.rollback()
        print("Unexpected Error:", e)
        return database_error_response()

    finally:

        if cursor:
            cursor.close()

        if conn:
            conn.close()


    return jsonify({
        "message": "Student account created successfully. Use the configured student initial password; the student must change it at first login."
    })

# Update Student

@app.route("/update_student/<int:id>", methods=["PUT"])
def update_student(id):

    if not admin_shift_required():
        return jsonify({"message": "Admin login and shift selection required."}), 401

    if not admin_required():

        return jsonify({
            "message": "Admin login required."
        }), 401

    data = request.get_json(silent=True) or {}
    if not isinstance(data, dict):
        return jsonify({"message": "Invalid student data."}), 400

    register_number = str(data.get("register_number") or "").strip()
    student_name = str(data.get("student_name") or "").strip()
    department = str(data.get("department") or "").strip().upper()
    semester = data.get("semester")
    shift = session["admin_shift"]

    try:
        semester_num = _parse_whole_number(semester, "Semester")
    except (TypeError, ValueError):
        return jsonify({
            "message": "Invalid semester."
        }), 400


    # Validate the complete student record before writing it.
    if department not in ("BCA", "MCA"):
        return jsonify({"message": "Department must be BCA or MCA."}), 400
    max_semester = 6 if department == "BCA" else 4
    if not 1 <= semester_num <= max_semester:
        return jsonify({"message": f"{department} semester must be between 1 and {max_semester}."}), 400
    if not str(register_number or "").strip() or len(str(register_number).strip()) > 30:
        return jsonify({"message": "Register number is required and must not exceed 30 characters."}), 400
    if not str(student_name or "").strip() or len(str(student_name).strip()) > 100:
        return jsonify({"message": "Student name is required and must not exceed 100 characters."}), 400

    # Validation

    if not register_number:
        return jsonify({
            "message": "Register Number is required."
        })

    if not student_name:
        return jsonify({
            "message": "Student Name is required."
        })

    if not department:
        return jsonify({
            "message": "Department is required."
        })

    if not semester:
        return jsonify({
            "message": "Semester is required."
        })


    # Validate Shift

    if shift not in ("Shift I", "Shift II"):

        return jsonify({
            "message": "Invalid shift."
        }), 400


    # Shift II only for BCA I and II Year

    if (
        shift == "Shift II"
        and not (
            department == "BCA"
            and semester_num in (1, 2, 3, 4)
        )
    ):

        return jsonify({
            "message":
                "Shift II is available only for BCA I Year and BCA II Year."
        }), 400

    conn = None
    cursor = None

    try:

        conn = get_connection()
        cursor = conn.cursor()


        # Check duplicate register number
        # Exclude current student

        cursor.execute("""
            SELECT student_id
            FROM student
            WHERE register_number=%s
            AND student_id!=%s
        """, (
            register_number,
            id
        ))


        if cursor.fetchone():

            return jsonify({
                "message": "Register Number already exists."
            }), 409


        # Update student

        cursor.execute("""
            UPDATE student
            SET
                register_number=%s,
                student_name=%s,
                department=%s,
                semester=%s,
                shift=%s
            WHERE student_id=%s AND shift=%s
        """, (
            register_number,
            student_name,
            department,
            semester,
            shift,
            id,
            session["admin_shift"]
        ))


        if cursor.rowcount == 0:
            conn.rollback()
            return jsonify({"message": "Student not found in the active shift."}), 404

        conn.commit()

    except pymysql.IntegrityError as e:

        if conn:
            conn.rollback()

        print("student Integrity Error:", e)

        return jsonify({
            "message": "student could not be updated."
        }), 400

    except pymysql.MySQLError as e:

        if conn:
            conn.rollback()

        print("student MySQL Error:", e)

        return database_error_response()

    except Exception as e:
        if conn:
            conn.rollback()
        print("Unexpected Error:", e)
        return database_error_response()

    finally:

        if cursor:
            cursor.close()

        if conn:
            conn.close()


    return jsonify({
        "message": "Student Updated Successfully"
    })

# Delete Student

@app.route("/delete_student/<int:id>", methods=["DELETE"])
def delete_student(id):

    if not admin_shift_required():
        return jsonify({"message": "Admin login and shift selection required."}), 401

    if not admin_required():

        return jsonify({
            "message": "Admin login required."
        }), 401

    conn = None
    cursor = None

    try:

        conn = get_connection()
        cursor = conn.cursor()


        cursor.execute("""
            DELETE FROM student
            WHERE student_id=%s AND shift=%s
        """, (id, session["admin_shift"]))


        if cursor.rowcount == 0:
            conn.rollback()
            return jsonify({"message": "Student not found in the active shift."}), 404

        conn.commit()

    except pymysql.IntegrityError as e:

        if conn:
            conn.rollback()

        print("student Integrity Error:", e)

        return jsonify({
            "message": "student could not be deleted."
        }), 400

    except pymysql.MySQLError as e:

        if conn:
            conn.rollback()

        print("student MySQL Error:", e)

        return database_error_response()

    except Exception as e:
        if conn:
            conn.rollback()
        print("Unexpected Error:", e)
        return database_error_response()

    finally:

        if cursor:
            cursor.close()

        if conn:
            conn.close()

    return jsonify({
        "message": "Student Deleted Successfully"
    })


#=========================================================================================================================
#                                                    report
#=========================================================================================================================

@app.route("/reports")
def reports():

    if not admin_required():

        return redirect("/admin_login")

    return render_template("admin/reports.html")

#========================================================================================================================
#                                              department time table
#========================================================================================================================


@app.route("/report")
def report():

    if not admin_required():

        return redirect("/admin_login")

    return render_template("admin/report.html")


@app.route("/get_report")
def get_report():

    semester_type = request.args.get("semester_type", "Odd")
    shift = session.get("admin_shift")

    if "admin" not in session:
        return jsonify([])

    shift = session.get("admin_shift")

    if not shift:
        return jsonify([])

    conn = get_connection()
    cursor = conn.cursor()

    if semester_type == "Odd":

        semesters = (1, 3, 5)

    else:

        semesters = (2, 4, 6)

    sql = """
    SELECT
        t.department,
        t.semester,
        t.day_order,
        t.period_no,

        s.subject_code,
        s.subject_name,

        f.faculty_name,

        c.room_number

    FROM department_timetable t

    INNER JOIN subject s
        ON t.subject_id = s.subject_id

    LEFT JOIN faculty f
    ON t.faculty_id = f.faculty_id

    LEFT JOIN classroom c
    ON t.room_id = c.room_id

    WHERE t.semester IN %s
    AND t.shift = %s

    ORDER BY
    t.department,
    t.semester,
    t.day_order + 0,
    t.period_no
    """

    cursor.execute(sql, (semesters, shift))

    data = cursor.fetchall()

    cursor.close()
    conn.close()

    return jsonify(data)

# report acadamic setting

@app.route("/get_active_settings")
def get_active_settings():

    if (
        "admin" not in session
        and "faculty_id" not in session
        and "student_id" not in session
    ):

        return jsonify({
            "message": "Login required."
        }), 401

    conn = get_connection()
    cursor = conn.cursor()

    cursor.execute("""
        SELECT
            academic_year,
            semester_type
        FROM academic_settings
        ORDER BY setting_id DESC
        LIMIT 1
    """)

    data = cursor.fetchone()

    cursor.close()
    conn.close()

    if not data:

        return jsonify({
            # "academic_year": "2026-2027",
            # "semester_type": "Odd"
            "academic_year": "",
            "semester_type": ""
        })

    return jsonify(data)

#academic setting

@app.route("/save_active_settings", methods=["POST"])
def save_active_settings():

    if not admin_required():

        return jsonify({
            "message": "Admin login required."
        }), 401

    data = request.get_json(silent=True) or {}
    if not isinstance(data, dict):
        return jsonify({"message": "Invalid academic settings."}), 400
    year = str(data.get("academic_year") or "").strip()
    semester_type = str(data.get("semester_type") or "").strip()
    if not re.fullmatch(r"\d{4}-\d{4}", year) or int(year[5:]) != int(year[:4]) + 1:
        return jsonify({"message": "Academic year must use YYYY-YYYY format, such as 2026-2027."}), 400
    if semester_type not in ("Odd", "Even"):
        return jsonify({"message": "Semester type must be Odd or Even."}), 400

    conn = None
    cursor = None

    try:

        conn = get_connection()
        cursor = conn.cursor()

        # Check whether a settings row exists
        cursor.execute("""
            SELECT setting_id
            FROM academic_settings
            ORDER BY setting_id DESC
            LIMIT 1
        """)

        existing = cursor.fetchone()

        if existing:

            # Update existing settings row
            cursor.execute("""
                UPDATE academic_settings
                SET
                    academic_year=%s,
                    semester_type=%s
                WHERE setting_id=%s
            """, (
                year,
                semester_type,
                existing["setting_id"]
            ))

        else:

            # Create first settings row
            cursor.execute("""
                INSERT INTO academic_settings
                (
                    academic_year,
                    semester_type
                )
                VALUES (%s, %s)
            """, (
                year,
                semester_type
            ))

        conn.commit()

    except pymysql.IntegrityError as e:

        if conn:
            conn.rollback()

        print("Academic Settings Integrity Error:", e)

        return jsonify({
            "message": "Academic settings could not be saved."
        }), 400

    except pymysql.MySQLError as e:

        if conn:
            conn.rollback()

        print("Academic Settings MySQL Error:", e)

        return database_error_response()

    except Exception as e:

        if conn:
            conn.rollback()

        print("Unexpected Error:", e)

        return database_error_response()

    finally:

        if cursor:
            cursor.close()

        if conn:
            conn.close()

    return jsonify({
        "message": "Settings Updated"
    })

#exam time table

#============================================================================================================================
#                                                       Exam Report
#===========================================================================================================================

@app.route("/exam_report")
def exam_report():

    if not admin_required():

        return redirect("/admin_login")

    return render_template("admin/exam_report.html")

@app.route("/get_exam_report")
def get_exam_report():

    exam_name = request.args.get("exam_name")

    academic_year = request.args.get("academic_year")

    semester_type = request.args.get("semester_type")

    shift = session.get("admin_shift")

    if "admin" not in session:
        return jsonify([])

    if not shift:
        return jsonify([])


    conn = get_connection()
    cursor = conn.cursor()


    # =========================================
    # Odd / Even Semester Filter
    # =========================================

    if semester_type == "Odd":

        semesters = [1, 3, 5]

    elif semester_type == "Even":

        semesters = [2, 4, 6]

    else:

        semesters = [1, 2, 3, 4, 5, 6]


    placeholders = ",".join(
        ["%s"] * len(semesters)
    )


    # =========================================
    # Exam Report Query
    # =========================================

    sql = f"""
        SELECT

            e.exam_id,
            e.exam_name,
            e.academic_year,
            e.department,
            e.semester,
            e.subject_id,
            s.subject_code,
            s.subject_name,
            e.exam_date,
            e.session,
            e.start_time,
            e.end_time,
            e.room_id,
            r.room_number,
            e.faculty_id,
            f.faculty_name

        FROM exam_timetable e

        INNER JOIN subject s
            ON e.subject_id = s.subject_id

        INNER JOIN classroom r
            ON e.room_id = r.room_id

        INNER JOIN faculty f
            ON e.faculty_id = f.faculty_id

        WHERE e.exam_name = %s

        AND e.academic_year = %s

        AND e.semester IN ({placeholders})

        AND e.shift = %s

        ORDER BY
            e.exam_date,
            e.department,
            e.semester
    """


    cursor.execute(
        sql,
        [exam_name, academic_year] + semesters + [shift]
    )


    data = cursor.fetchall()


    # =========================================
    # Format Time
    # =========================================

    for row in data:

        if row["start_time"]:

            seconds = row["start_time"].seconds

            hours = seconds // 3600

            minutes = (seconds % 3600) // 60

            row["start_time"] = (
                f"{hours:02d}:{minutes:02d}"
            )


        if row["end_time"]:

            seconds = row["end_time"].seconds

            hours = seconds // 3600

            minutes = (seconds % 3600) // 60

            row["end_time"] = (
                f"{hours:02d}:{minutes:02d}"
            )


    cursor.close()

    conn.close()


    return jsonify(data)

# ====================================================================================================================
#                                                  Faculty Login
# ====================================================================================================================

@app.route("/faculty_login")
def faculty_login():
    return render_template("faculty/faculty_login.html")

# @app.route("/faculty_login_check", methods=["POST"])
# def faculty_login_check():

#     data = request.json

#     phone = data.get("phone")
#     password = data.get("password")

#     conn = get_connection()
#     cursor = conn.cursor()

#     sql = """
#     SELECT *
#     FROM faculty
#     WHERE phone=%s
#     """

#     cursor.execute(sql, (phone,))
#     faculty = cursor.fetchone()

#     cursor.close()
#     conn.close()

#     if not faculty:
#         return jsonify({
#             "status": "failed",
#             "message": "Invalid Phone Number or Password"
#         })

#     if not faculty["password"] or not check_password_hash(
#         faculty["password"],
#         password
#     ):
#         return jsonify({
#             "status": "failed",
#             "message": "Invalid Phone Number or Password"
#         })

#     session["faculty_id"] = faculty["faculty_id"]
#     session["faculty_name"] = faculty["faculty_name"]
#     session["department"] = faculty["department"]

#     return jsonify({
#         "status": "success"
#     })

@app.route("/faculty_login_check", methods=["POST"])
def faculty_login_check():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        data = {}
    error = _validate_login_payload(data, "email")
    email = str(data.get("email") or "").strip().lower()
    password = data.get("password") if isinstance(data, dict) else None
    identifier_hash = _login_identifier_hash(email)
    conn = None
    try:
        conn = get_connection()
        with conn.cursor() as cursor:
            state = _login_lock_state(cursor, "faculty", identifier_hash)
            if state["is_locked"]:
                conn.commit()
                remaining = max(1, int(state["remaining_seconds"] or 0))
                return jsonify({"status": "failed", "message": f"Too many failed attempts. Try again in about {max(1, (remaining + 59)//60)} minute(s)."}), 429
            cursor.execute("SELECT f.* FROM faculty f WHERE LOWER(f.email)=%s LIMIT 1", (email,))
            faculty = cursor.fetchone()
            stored_hash = faculty["password"] if faculty and faculty.get("password") else DUMMY_PASSWORD_HASH
            valid = bool(not error and check_password_hash(stored_hash, password))
            if not valid:
                lock_seconds = _record_login_failure(cursor, "faculty", identifier_hash)
                conn.commit()
                if lock_seconds:
                    return jsonify({"status": "failed", "message": "Too many failed attempts. Account temporarily locked for 15 minutes."}), 429
                return jsonify({"status": "failed", "message": "Invalid Email ID or Password"}), 401
            _clear_login_failures(cursor, "faculty", identifier_hash)
            conn.commit()
            session.clear()
            session.permanent = True
            session["faculty_id"] = faculty["faculty_id"]
            session["faculty_name"] = faculty["faculty_name"]
            session["department"] = faculty["department"]
            session["faculty_session_version"] = int(faculty.get("session_version") or 0)
            must_change = bool(faculty.get("must_change_password", 0))
            session["must_change_password"] = must_change
            return jsonify({"status": "success", "redirect": "/change_password" if must_change else "/faculty_dashboard", "must_change_password": must_change})
    except pymysql.MySQLError:
        if conn:
            conn.rollback()
        app.logger.exception("Faculty login failed due to a database error")
        return jsonify({"status": "failed", "message": "Unable to complete login. Please try again."}), 503
    finally:
        if conn:
            conn.close()


# ====================================================================================================================
#                                                  Faculty Dashboard
# ====================================================================================================================

@app.route("/faculty_dashboard")
def faculty_dashboard():

    if "faculty_id" not in session:

        return redirect("/faculty_login")

    return render_template("faculty/faculty_dashboard.html")

@app.route("/get_faculty_dashboard")
def get_faculty_dashboard():

    if not faculty_required():

        return jsonify({
            "success": False,
            "message": "Faculty login required."
        }), 401

    conn = get_connection()
    cursor = conn.cursor()

    cursor.execute("""

        SELECT
            faculty_name,
            department,
            email,
            designation

        FROM faculty

        WHERE faculty_id=%s

    """,(session["faculty_id"],))

    data = cursor.fetchone()

    cursor.close()
    conn.close()

    return jsonify(data)

# ====================================================================================================================
#                                                  Faculty Timetable
# ====================================================================================================================

@app.route("/faculty_timetable")
def faculty_timetable():

    if "faculty_id" not in session:
        return redirect("/faculty_login")

    return render_template("faculty/faculty_timetable.html")

# Faculty Timetable Data

@app.route("/get_faculty_timetable")
def get_faculty_timetable():

    if "faculty_id" not in session:

        return jsonify([])

    conn = get_connection()
    cursor = conn.cursor()

    sql = """
    SELECT

        f.faculty_name,

        a.academic_year,

        a.semester_type,

        t.day_order,

        t.period_no,

        t.department,

        t.semester,

        t.shift,

        s.subject_code,

        s.subject_name,

        c.room_number,

        CASE

            WHEN t.department='BCA1'
            THEN 'I BCA'

            WHEN t.department='BCA2'
            THEN 'II BCA'

            WHEN t.department='BCA3'
            THEN 'III BCA'

            WHEN t.department='MCA1'
            THEN 'I MCA'

            WHEN t.department='MCA2'
            THEN 'II MCA'

        END AS class_name

    FROM department_timetable t

    INNER JOIN faculty f
        ON t.faculty_id=f.faculty_id

    INNER JOIN subject s
        ON t.subject_id=s.subject_id

    INNER JOIN classroom c
        ON t.room_id=c.room_id

    CROSS JOIN
    (
        SELECT
            academic_year,
            semester_type
        FROM academic_settings
        ORDER BY setting_id DESC
        LIMIT 1
    ) a

    WHERE t.faculty_id=%s
      AND EXISTS (
          SELECT 1
          FROM faculty_teaching_shift fts
          WHERE fts.faculty_id=t.faculty_id
            AND fts.shift=t.shift
      )

    AND
    (
        (a.semester_type='Odd' AND t.semester IN (1,3,5))
        OR
        (a.semester_type='Even' AND t.semester IN (2,4,6))
    )

    ORDER BY

        t.day_order,
        t.period_no
    """

    cursor.execute(sql, (session["faculty_id"],))

    data=cursor.fetchall()

    cursor.close()
    conn.close()

    return jsonify(data)

# ====================================================================================================================
#                                                  Faculty Exam Duty
# ====================================================================================================================

@app.route("/faculty_exam_duty")
def faculty_exam_duty():

    if "faculty_id" not in session:
        return redirect("/faculty_login")

    return render_template("faculty/faculty_exam_duty.html")


@app.route("/get_faculty_exam_duty")
def get_faculty_exam_duty():

    if "faculty_id" not in session:
        return jsonify([])

    faculty_id = session["faculty_id"]

    conn = get_connection()
    cursor = conn.cursor()

    sql = """
    SELECT

    e.exam_name,
    e.shift,
    e.department,
    e.semester,
    e.exam_date,
    e.session,
    e.start_time,
    e.end_time,

    s.subject_code,
    s.subject_name,

    c.room_number,

    f.faculty_name

FROM exam_timetable e

CROSS JOIN (
    SELECT semester_type
    FROM academic_settings
    ORDER BY setting_id DESC
    LIMIT 1
) active_settings

INNER JOIN subject s
    ON e.subject_id = s.subject_id

INNER JOIN classroom c
    ON e.room_id = c.room_id

INNER JOIN faculty f
    ON e.faculty_id = f.faculty_id

WHERE e.faculty_id=%s
  AND ((active_settings.semester_type='Odd' AND e.semester IN (1,3,5))
       OR (active_settings.semester_type='Even' AND e.semester IN (2,4,6)))

ORDER BY e.exam_date, e.shift
    """

    cursor.execute(sql, (faculty_id,))

    data = cursor.fetchall()

    # Convert date and time for JSON
    for row in data:

        if row["exam_date"]:
            row["exam_date"] = str(row["exam_date"])

        if row["start_time"]:
            row["start_time"] = str(row["start_time"])

        if row["end_time"]:
            row["end_time"] = str(row["end_time"])

    cursor.close()
    conn.close()

    return jsonify(data)

# ====================================================================================================================
#                                                  Faculty Profile Page
# ====================================================================================================================

@app.route("/faculty_profile")
def faculty_profile():

    if "faculty_id" not in session:
        return redirect("/faculty_login")

    return render_template("faculty/faculty_profile.html")

# Get Faculty Profile

@app.route("/get_faculty_profile")
def get_faculty_profile():

    if "faculty_id" not in session:
        return jsonify({})

    faculty_id = session["faculty_id"]

    conn = get_connection()
    cursor = conn.cursor()

    sql = """
    SELECT
        faculty_id,
        faculty_name,
        department,
        designation,
        email
    FROM faculty
    WHERE faculty_id=%s
    """

    cursor.execute(sql,(faculty_id,))

    data = cursor.fetchone()

    cursor.close()
    conn.close()

    return jsonify(data)


# ====================================================================================================================
#                                                  Student Login
# ====================================================================================================================

@app.route("/student_login")
def student_login():

    return render_template("student/login.html")

@app.route("/student_login_api", methods=["POST"])
def student_login_api():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        data = {}
    error = _validate_login_payload(data, "register_number")
    register_number = str(data.get("register_number") or "").strip()
    password = data.get("password") if isinstance(data, dict) else None
    identifier_hash = _login_identifier_hash(register_number)
    conn = None
    try:
        conn = get_connection()
        with conn.cursor() as cursor:
            state = _login_lock_state(cursor, "student", identifier_hash)
            if state["is_locked"]:
                conn.commit()
                remaining = max(1, int(state["remaining_seconds"] or 0))
                return jsonify({"success": False, "message": f"Too many failed attempts. Try again in about {max(1, (remaining + 59)//60)} minute(s)."}), 429
            cursor.execute("SELECT * FROM student WHERE register_number=%s LIMIT 1", (register_number,))
            student = cursor.fetchone()
            stored_hash = student["password"] if student and student.get("password") else DUMMY_PASSWORD_HASH
            valid = bool(not error and check_password_hash(stored_hash, password))
            if not valid:
                lock_seconds = _record_login_failure(cursor, "student", identifier_hash)
                conn.commit()
                if lock_seconds:
                    return jsonify({"success": False, "message": "Too many failed attempts. Account temporarily locked for 15 minutes."}), 429
                return jsonify({"success": False, "message": "Invalid Register Number or Password"}), 401
            _clear_login_failures(cursor, "student", identifier_hash)
            conn.commit()
            session.clear()
            session.permanent = True
            session["student_id"] = student["student_id"]
            session["student_name"] = student["student_name"]
            session["student_register_number"] = student["register_number"]
            session["student_department"] = student["department"]
            session["student_semester"] = student["semester"]
            session["student_shift"] = student["shift"]
            session["student_session_version"] = int(student.get("session_version") or 0)
            must_change = bool(student.get("must_change_password", 0))
            session["must_change_password"] = must_change
            return jsonify({"success": True, "message": "Login successful", "redirect": "/change_password" if must_change else "/student_dashboard", "must_change_password": must_change})
    except pymysql.MySQLError:
        if conn:
            conn.rollback()
        app.logger.exception("Student login failed due to a database error")
        return jsonify({"success": False, "message": "Unable to complete login. Please try again."}), 503
    finally:
        if conn:
            conn.close()


@app.route("/get_student_shift")
def get_student_shift():

    if "student_id" not in session:

        return jsonify({
            "success": False,
            "message": "Student login required."
        }), 401


    shift = session.get("student_shift")


    if not shift:

        return jsonify({
            "success": False,
            "message": "Student shift not available."
        }), 404


    return jsonify({

        "success": True,

        "shift": shift

    })

# ====================================================================================================================
#                                                  Student Dashboard
# ====================================================================================================================

@app.route("/student_dashboard")
def student_dashboard():

    # Check student login
    if "student_id" not in session:

        return redirect("/student_login")

    return render_template("student/dashboard.html")


# Student Dashboard API


@app.route("/get_student_dashboard")
def get_student_dashboard():

    # Check student login
    if not student_required():

        return jsonify({
            "success": False,
            "message": "Student login required."
        }), 401

    return jsonify({

        "success": True,

        "student_name":
            session.get("student_name", ""),

        "register_number":
            session.get("student_register_number", ""),

        "department":
            session.get("student_department", ""),

        "semester":
            session.get("student_semester", "")

    })

#========================================================================================================================
#                                                  Student Logout
#=======================================================================================================================

@app.route("/student_logout", methods=["POST"])
def student_logout():
    student_id = session.get("student_id")
    if student_id:
        conn = None
        try:
            conn = get_connection()
            with conn.cursor() as cursor:
                cursor.execute("UPDATE student SET session_version=session_version+1 WHERE student_id=%s", (student_id,))
            conn.commit()
        except pymysql.MySQLError:
            if conn:
                conn.rollback()
            app.logger.exception("Could not invalidate student session during logout")
        finally:
            if conn:
                conn.close()
    session.clear()
    return redirect("/")


# ====================================================================================================================
#                                                  Student Timetable Page
# ====================================================================================================================

@app.route("/student_timetable")
def student_timetable():

    if "student_id" not in session:

        return redirect("/student_login")

    return render_template("student/student_timetable.html")

# Get Student Timetable

@app.route("/get_student_timetable")
def get_student_timetable():

    if "student_id" not in session:
        return jsonify([])

    shift = session.get("student_shift")

    if not shift:
        return jsonify([])

    # Check student login
    if "student_id" not in session:

        return jsonify({
            "success": False,
            "message": "Student not logged in"
        })


    department = session.get("student_department")
    semester = session.get("student_semester")


    if not department or not semester:

        return jsonify({
            "success": False,
            "message": "Student details not available"
        })


    semester = int(semester)

    # Find Timetable Department

    if department == "BCA":

        if semester in (1, 2):
            timetable_department = "BCA1"

        elif semester in (3, 4):
            timetable_department = "BCA2"

        elif semester in (5, 6):
            timetable_department = "BCA3"

        else:
            return jsonify({
                "success": False,
                "message": "Invalid BCA semester"
            })


    elif department == "MCA":

        if semester in (1, 2):
            timetable_department = "MCA1"

        elif semester in (3, 4):
            timetable_department = "MCA2"

        else:
            return jsonify({
                "success": False,
                "message": "Invalid MCA semester"
            })


    else:

        return jsonify({
            "success": False,
            "message": "Department not supported"
        })


    conn = get_connection()
    cursor = conn.cursor()



    # Get Active Academic Settings

    cursor.execute("""
        SELECT
            academic_year,
            semester_type
        FROM academic_settings
        ORDER BY setting_id DESC
        LIMIT 1
    """)

    settings = cursor.fetchone()


    # Get Student Timetable

    sql = """
    SELECT
        t.timetable_id,
        t.department,
        t.semester,
        t.shift,
        t.day_order,
        t.period_no,
        t.subject_id,

        s.subject_code,
        s.subject_name,

        t.faculty_id,
        f.faculty_name,

        t.room_id,
        c.room_number

    FROM department_timetable t

    INNER JOIN subject s
        ON t.subject_id = s.subject_id

    LEFT JOIN faculty f
        ON t.faculty_id = f.faculty_id

    LEFT JOIN classroom c
        ON t.room_id = c.room_id

    WHERE
        t.department = %s
        AND t.semester = %s
        AND t.shift = %s
        AND (
            (%s='Odd' AND t.semester IN (1,3,5))
            OR (%s='Even' AND t.semester IN (2,4,6))
        )

    ORDER BY
        t.day_order,
        t.period_no
    """

    cursor.execute(sql, (
        timetable_department,
        semester,
        shift,
        settings["semester_type"] if settings else "",
        settings["semester_type"] if settings else ""
    ))

    data = cursor.fetchall()


    cursor.close()
    conn.close()


    return jsonify({

        "success": True,

        "student_name":
            session.get("student_name", ""),

        "shift":
            shift,

        "register_number":
            session.get("student_register_number", ""),

        "department":
            department,

        "semester":
            semester,

        "academic_year":
            settings["academic_year"] if settings else "",

        "semester_type":
            settings["semester_type"] if settings else "",

        "timetable":
            data

    })


# ====================================================================================================================
#                                           Student Exam Timetable Page
# ====================================================================================================================

@app.route("/student_exam_timetable")
def student_exam_timetable():

    if "student_id" not in session:

        return redirect("/student_login")

    return render_template(
        "student/student_exam_timetable.html"
    )

# Get Student Exam Timetable

@app.route("/get_student_exam_timetable")
def get_student_exam_timetable():

    if "student_id" not in session:
        return jsonify([])

    student_shift = session.get("student_shift")

    if not student_shift:
        return jsonify([])

    # Check student login
    if "student_id" not in session:

        return jsonify({
            "success": False,
            "message": "Student not logged in"
        })


    department = session.get("student_department")

    semester = session.get("student_semester")


    if not department or not semester:

        return jsonify({
            "success": False,
            "message": "Student details not available"
        })


    semester = int(semester)



    # Convert Student Department


    if department == "BCA":

        if semester in (1, 2):
            timetable_department = "BCA1"

        elif semester in (3, 4):
            timetable_department = "BCA2"

        elif semester in (5, 6):
            timetable_department = "BCA3"

        else:
            return jsonify({
                "success": False,
                "message": "Invalid BCA semester"
            })


    elif department == "MCA":

        if semester in (1, 2):
            timetable_department = "MCA1"

        elif semester in (3, 4):
            timetable_department = "MCA2"

        else:
            return jsonify({
                "success": False,
                "message": "Invalid MCA semester"
            })


    else:

        return jsonify({
            "success": False,
            "message": "Department not supported"
        })


    conn = get_connection()
    cursor = conn.cursor()


    # Active Academic Settings

    cursor.execute("""
        SELECT
            academic_year,
            semester_type
        FROM academic_settings
        ORDER BY setting_id DESC
        LIMIT 1
    """)

    settings = cursor.fetchone()

    # Exam Timetable

    sql = """
    SELECT

        e.exam_id,
        e.exam_name,
        e.academic_year,
        e.department,
        e.semester,
        e.shift,

        e.subject_id,
        s.subject_code,
        s.subject_name,

        e.exam_date,
        e.session,
        e.start_time,
        e.end_time,

        e.room_id,
        r.room_number,

        e.faculty_id,
        f.faculty_name

    FROM exam_timetable e

    INNER JOIN subject s
        ON e.subject_id = s.subject_id

    INNER JOIN classroom r
        ON e.room_id = r.room_id

    INNER JOIN faculty f
        ON e.faculty_id = f.faculty_id

    WHERE
        e.department = %s
        AND e.semester = %s
        AND e.shift = %s
        AND (
            (%s='Odd' AND e.semester IN (1,3,5))
            OR (%s='Even' AND e.semester IN (2,4,6))
        )

    ORDER BY
        e.exam_date
    """

    cursor.execute(sql, (
        timetable_department,
        semester,
        student_shift,
        settings["semester_type"] if settings else "",
        settings["semester_type"] if settings else ""
    ))

    data = cursor.fetchall()


    # Convert timedelta time values into strings
    for row in data:

        if row["start_time"] is not None:

            row["start_time"] = str(
                row["start_time"]
            )

        if row["end_time"] is not None:

            row["end_time"] = str(
                row["end_time"]
            )


    cursor.close()
    conn.close()


    return jsonify({

        "success": True,

        "student_name":
            session.get("student_name", ""),

        "register_number":
            session.get(
                "student_register_number",
                ""
            ),

        "department":
            department,

        "semester":
            semester,

        "academic_year":
            settings["academic_year"]
            if settings else "",

        "semester_type":
            settings["semester_type"]
            if settings else "",

        "exam_timetable":
            data

    })

# ====================================================================================================================
#                                               Student Profile
# ====================================================================================================================

@app.route("/student_profile")
def student_profile():

    if "student_id" not in session:

        return redirect("/student_login")

    return render_template("student/profile.html")


if __name__ == "__main__":
    debug_enabled = os.getenv("FLASK_DEBUG", "false").strip().lower() in {
        "1", "true", "yes", "on"
    }
    if debug_enabled:
        app.logger.warning(
            "Flask debug mode is enabled. Keep FLASK_DEBUG=false outside local debugging."
        )
    app.run(debug=debug_enabled)