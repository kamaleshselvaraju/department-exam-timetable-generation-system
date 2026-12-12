# Department & Exam Timetable Generation System

A web-based timetable generation and management application built using Python, Flask, MySQL, HTML, CSS and JavaScript.

The system supports department timetable generation, examination scheduling, faculty and student portals, classroom management, and administrative operations.

## 1. Features

- Admin authentication and dashboard.
- Faculty management.
- Student management.
- Subject and classroom management.
- Shift-wise data management.
- Department timetable generation.
- Manual timetable management.
- Examination timetable management.
- Faculty and student portals.
- Timetable viewing and reporting.
- Timetable conflict validation.
- Session management and password security.

## 2. Technology Stack

| Component | Technology |
|---|---|
| Backend | Python, Flask |
| Frontend | HTML5, CSS3, JavaScript |
| Template Engine | Jinja2 |
| Database | MySQL |
| Database Connector | PyMySQL |
| Local Server | WAMP |

## 3. Requirements

- Windows 10 or later.
- Python 3.10 or newer.
- WAMP Server with MySQL 8.x.
- Git (optional, for cloning the repository).

## 4. Installation on Windows

### Step 1: Clone or download the project

```powershell
git clone https://github.com/kamaleshselvaraju/department-exam-timetable-generation-system.git
cd department-exam-timetable-generation-system
```

Alternatively, download the repository ZIP and extract it.

### Step 2: Create a virtual environment

```powershell
py -m venv .venv
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
.\.venv\Scripts\Activate.ps1
```

### Step 3: Install dependencies

```powershell
py -m pip install --upgrade pip
py -m pip install -r requirements.txt
```

### Step 4: Configure environment variables

Create your local environment file:

```powershell
Copy-Item .env.example .env
```

Generate a Flask secret key:

```powershell
py -c "import secrets; print(secrets.token_hex(32))"
```

Open `.env` and configure the database connection and secret key.

Never upload `.env` to a public repository.

## 5. Database Setup

The repository includes a clean database schema at:

```text
database/schema.sql
```

This file contains the database structure only. It does not include existing faculty, student, administrator, or timetable records.

The schema includes:

- 11 application tables.
- 9 foreign-key constraints.
- Primary keys and unique constraints.
- Supporting database indexes.

### Step 1: Create a database

Start WAMP and create an empty MySQL database named:

```sql
CREATE DATABASE department_demo
CHARACTER SET utf8mb4
COLLATE utf8mb4_unicode_ci;
```

### Step 2: Import the schema

From the project root, run:

```powershell
Get-Content ".\database\schema.sql" -Raw |
    & "C:\wamp64\bin\mysql\mysql8.4.7\bin\mysql.exe" `
        --host=localhost `
        --port=3306 `
        --user=root `
        --password `
        department_demo
```

Enter your MySQL password when prompted.

If your local MySQL root account has no password, replace `--password` with `--skip-password`.

Adjust the MySQL executable path if your WAMP installation uses a different version or directory.

**Important:** Import this schema into a newly created empty database. Do not import it over an existing database containing important records.

**Database safety:** This schema contains `DROP TABLE IF EXISTS` statements and can delete and recreate existing application tables. Import it only into a newly created, empty database. Never use it on a database containing records you need to preserve.

## 6. Configure Initial Account Passwords

Configure the following values in your private `.env` file:

```dotenv
FACULTY_INITIAL_PASSWORD=your_strong_faculty_password
STUDENT_INITIAL_PASSWORD=your_different_student_password
```

- Use different strong passwords for faculty and student accounts.
- Each initial password must contain at least eight characters.
- These values are used only when creating new accounts.
- Existing account passwords are not reset.
- Newly created accounts require a password change at first login.
- Passwords are stored using Werkzeug password hashing.

Never commit real passwords or secret values.

## 7. Create the First Admin Account

After configuring `.env` and importing the database schema, run:

```powershell
py create_admin.py
```

Follow the instructions to create the first administrator account.

The script checks whether an Admin account already exists and prevents duplicate initial Admin creation.

Choose a strong administrator password and keep it private.

## 8. Run the Application

Activate the virtual environment if it is not already active.

Start the application:

```powershell
py app.py
```

Open the following address in your browser:

```text
http://127.0.0.1:5000
```

Flask debug mode is disabled by default.

For local development only, debugging can be enabled using `FLASK_DEBUG=true` in `.env`.

Disable debugging after development.

## 9. Session and Security Configuration

- Session cookies use HttpOnly and SameSite=Lax.
- Successful logins start a fresh session.
- Sessions have an eight-hour lifetime.
- Configure a stable `FLASK_SECRET_KEY`.
- Use `SESSION_COOKIE_SECURE=true` only when serving the application over HTTPS.
- Keep `.env` and database backups private.

## 10. Testing

Compile the main Python files:

```powershell
py -m py_compile app.py timetable_generator.py test_timetable_generator.py create_admin.py
```

Run the timetable generator tests:

```powershell
py test_timetable_generator.py
```

These tests check timetable generator logic. They do not replace complete integration testing with MySQL and browser-based testing.

## 11. Project Limitations and Deployment

This project is intended for academic demonstration and local development.

The built-in Flask development server is not intended for production deployment.

Before production use:

- Perform complete role-based testing.
- Configure a production WSGI server.
- Enable HTTPS.
- Use a dedicated least-privilege MySQL account.
- Configure database backups.
- Review logging and error handling.
- Perform security and deployment testing.

## 12. Project Structure

```text
Department-Exam-Timetable-Generation-System/
|
|-- app.py
|-- create_admin.py
|-- timetable_generator.py
|-- test_timetable_generator.py
|-- requirements.txt
|-- README.md
|-- .env.example
|-- .gitignore
|
|-- database/
|   |-- schema.sql
|
|-- templates/
|   |-- index.html
|   |-- change_password.html
|   |-- admin/
|   |-- faculty/
|   |-- student/
|
|-- static/
    |-- css/
    |-- js/
```

The directory structure above is a simplified overview. Additional project files may be present.

## 13. Author

**Kamalesh**

GitHub: https://github.com/kamaleshselvaraju

LinkedIn: https://linkedin.com/in/kamaleshselvaraju

---

**Academic Project:** MCA Final Year Project

**Institution:** Thanthai Periyar Government Arts and Science College (Autonomous), Tiruchirappalli.
