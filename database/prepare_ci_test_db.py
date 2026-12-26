from pathlib import Path
import re
import sys

# Add the project root so this script can import the root-level app.py.
PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import pymysql
import app as application

DATABASE_NAME = "department_ci_test"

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


def main():
    schema_path = Path(__file__).resolve().with_name("schema.sql")
    schema = schema_path.read_text(encoding="utf-8-sig")

    pattern = re.compile(
        r"CREATE TABLE\s+`([^`]+)`\s*\(.*?\)\s*ENGINE\s*=\s*InnoDB[^;]*;",
        re.IGNORECASE | re.DOTALL,
    )

    statements = list(pattern.finditer(schema))
    parsed_tables = {match.group(1) for match in statements}

    if len(statements) != 11 or parsed_tables != EXPECTED_TABLES:
        raise RuntimeError("Schema does not match the expected 11 tables.")

    connection = pymysql.connect(
        host=application.HOST,
        user=application.USER,
        password=application.PASSWORD,
        port=application.PORT,
        charset="utf8mb4",
        connect_timeout=5,
        autocommit=True,
        cursorclass=pymysql.cursors.DictCursor,
    )

    try:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT SCHEMA_NAME
                FROM information_schema.SCHEMATA
                WHERE SCHEMA_NAME=%s
                """,
                (DATABASE_NAME,),
            )

            if not cursor.fetchone():
                raise RuntimeError("Dedicated test database does not exist.")

            cursor.execute("USE `department_ci_test`")

            cursor.execute("SHOW TABLES")
            actual_tables = {
                next(iter(row.values()))
                for row in cursor.fetchall()
            }

            if not actual_tables:
                print("Empty test database. Creating tables.")

                cursor.execute("SET FOREIGN_KEY_CHECKS=0")

                try:
                    for match in statements:
                        cursor.execute(match.group(0))
                        print("CREATED:", match.group(1))
                finally:
                    cursor.execute("SET FOREIGN_KEY_CHECKS=1")

                actual_tables = EXPECTED_TABLES.copy()

            elif actual_tables != EXPECTED_TABLES:
                raise RuntimeError(
                    "Unexpected or incomplete schema. "
                    "Existing tables will not be deleted."
                )

            cursor.execute(
                """
                SELECT COUNT(*) AS total
                FROM information_schema.TABLES
                WHERE TABLE_SCHEMA=%s AND ENGINE='InnoDB'
                """,
                (DATABASE_NAME,),
            )
            innodb_count = cursor.fetchone()["total"]

            cursor.execute(
                """
                SELECT COUNT(*) AS total
                FROM information_schema.TABLE_CONSTRAINTS
                WHERE CONSTRAINT_SCHEMA=%s
                AND CONSTRAINT_TYPE='FOREIGN KEY'
                """,
                (DATABASE_NAME,),
            )
            foreign_key_count = cursor.fetchone()["total"]

            if innodb_count != 11 or foreign_key_count != 9:
                raise RuntimeError("Database schema verification failed.")

        print("\nDATABASE PREPARATION SUCCESSFUL")
        print("Database:", DATABASE_NAME)
        print("Tables:", len(actual_tables))
        print("InnoDB tables:", innodb_count)
        print("Foreign keys:", foreign_key_count)

    finally:
        connection.close()


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print("DATABASE PREPARATION FAILED:", type(exc).__name__, str(exc))
        sys.exit(1)
