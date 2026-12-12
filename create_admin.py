
import os
import re
import getpass
import pymysql

from werkzeug.security import generate_password_hash


# ---------------------------------------------------------
# Load .env configuration (same behavior as app.py)
# ---------------------------------------------------------

def load_local_env():
    env_path = os.path.join(
        os.path.dirname(os.path.abspath(__file__)),
        ".env"
    )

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

                if len(value) >= 2 and value[0] == value[-1]:
                    if value[0] in ("\"", "'"):
                        value = value[1:-1]

                os.environ.setdefault(key, value)

    except OSError as exc:
        raise RuntimeError(
            "Unable to read the .env configuration file."
        ) from exc


def get_database_connection():
    host = os.getenv("DB_HOST", "localhost").strip() or "localhost"
    user = os.getenv("DB_USER", "root").strip() or "root"
    password = os.getenv("DB_PASSWORD", "")
    database = os.getenv("DB_NAME", "").strip()

    if not database:
        raise RuntimeError(
            "DB_NAME is missing. Configure it before continuing."
        )

    try:
        port = int(os.getenv("DB_PORT", "3306"))
    except ValueError as exc:
        raise RuntimeError("DB_PORT must be a valid integer.") from exc

    if not 1 <= port <= 65535:
        raise RuntimeError("DB_PORT must be between 1 and 65535.")

    return pymysql.connect(
        host=host,
        user=user,
        password=password,
        database=database,
        port=port,
        charset="utf8mb4",
        connect_timeout=5,
        cursorclass=pymysql.cursors.DictCursor
    )


# ---------------------------------------------------------
# Admin account creation
# ---------------------------------------------------------


def main():
    load_local_env()

    database = os.getenv("DB_NAME", "").strip()

    if not database:
        print("ERROR: DB_NAME is not configured.")
        return

    print("\nADMIN ACCOUNT INITIALIZATION")
    print("--------------------------------")
    print("Target database:", database)

    confirmation = input(
        "\nType the database name exactly to continue: "
    ).strip()

    if confirmation != database:
        print("Database confirmation failed. No changes made.")
        return

    username = input("\nEnter Admin username: ").strip()

    if not username or len(username) > 50:
        print("Username must contain 1-50 characters.")
        return

    if not re.fullmatch(r"[A-Za-z0-9_.-]+", username):
        print("Use only letters, numbers, dots, underscores, and hyphens.")
        return

    password = getpass.getpass("Enter Admin password: ")
    confirm_password = getpass.getpass("Confirm Admin password: ")

    if password != confirm_password:
        print("Passwords do not match.")
        return

    if len(password) < 12:
        print("Password must contain at least 12 characters.")
        return

    if len(password) > 128:
        print("Password must not exceed 128 characters.")
        return

    connection = None
    lock_acquired = False
    lock_name = "department_exam_timetable_admin_init"

    try:
        connection = get_database_connection()

        with connection.cursor() as cursor:
            # Prevent simultaneous initial Admin creation.
            cursor.execute(
                "SELECT GET_LOCK(%s, 10) AS lock_status",
                (lock_name,)
            )

            lock_result = cursor.fetchone()

            if not lock_result or lock_result["lock_status"] != 1:
                print(
                    "\nCould not acquire the Admin initialization lock."
                    "\nAnother initialization may be running."
                    "\nNo account was created."
                )
                return

            lock_acquired = True

            cursor.execute("""
                SELECT COUNT(*) AS admin_count
                FROM users
                WHERE role = 'Admin'
            """)

            result = cursor.fetchone()

            if int(result["admin_count"]) > 0:
                print(
                    "\nAn Admin account already exists."
                    "\nNo new account was created."
                )
                return

            cursor.execute("""
                SELECT user_id
                FROM users
                WHERE username = %s
                LIMIT 1
            """, (username,))

            if cursor.fetchone():
                print("This username is already in use.")
                return

            password_hash = generate_password_hash(password)

            cursor.execute("""
                INSERT INTO users
                    (username, password, role, session_version)
                VALUES (%s, %s, 'Admin', 0)
            """, (username, password_hash))

        connection.commit()

        print("\nAdmin account created successfully.")
        print("You can now log in through /admin_login.")

    except pymysql.MySQLError:
        if connection:
            connection.rollback()

        print(
            "\nDatabase operation failed."
            "\nCheck the database configuration and table structure."
        )

    except RuntimeError as exc:
        print("\nConfiguration error:", exc)

    finally:
        if connection:
            if lock_acquired:
                try:
                    with connection.cursor() as cursor:
                        cursor.execute(
                            "SELECT RELEASE_LOCK(%s)",
                            (lock_name,)
                        )
                except pymysql.MySQLError:
                    pass

            connection.close()


if __name__ == "__main__":
    main()
