# Department & Exam Timetable Generation System

A web-based academic timetable generation and management application built with **Python, Flask, MySQL, HTML5, CSS3, and JavaScript**. The application provides separate Admin, Faculty, and Student portals for managing department schedules, examination timetables, academic records, and timetable access.

> **Portfolio demo:** The repository's demonstration setup uses synthetic faculty and student records. It does not include the developer's original college database or private credentials.

## Screenshots

### Home page

![Department and Exam Timetable home page](docs/screenshots/home-page.png)

### Admin dashboard

![Admin dashboard with demonstration data](docs/screenshots/admin-dashboard.png)

### Smart timetable generator

![Smart timetable generator preview](docs/screenshots/smart-timetable-generator.png)

### Faculty portal

| Faculty dashboard | Faculty timetable |
|---|---|
| ![Faculty dashboard](docs/screenshots/faculty-dashboard.png) | ![Faculty timetable](docs/screenshots/faculty-timetable.png) |

### Student portal

| Student dashboard | Student timetable |
|---|---|
| ![Student dashboard](docs/screenshots/student-dashboard.png) | ![Student timetable](docs/screenshots/student-timetable.png) |

### Examination timetable

![Examination timetable](docs/screenshots/exam-timetable.png)

All screenshots use fictional demonstration identities and sample academic records. Timetable preview content shown on the home page is illustrative, not live database data.

## Features

### Admin portal

- Admin authentication and dashboard.
- Faculty, student, subject, and classroom management.
- Shift and academic-setting management.
- Manual department timetable management.
- Smart timetable generation for eligible classes in the selected shift.
- Generated timetable preview with a separate administrator replacement action.
- Examination timetable management.
- Reports and timetable printing.

### Faculty portal

- Faculty authentication and dashboard.
- Assigned weekly department timetable.
- Examination duty information.
- Faculty profile view.

### Student portal

- Student authentication and dashboard.
- Personal department timetable.
- Examination timetable.
- Student profile view.

### Scheduling and presentation

- Configured scheduling across six day orders and five periods per day.
- Faculty, classroom, and class allocation validation in timetable workflows.
- Subject distribution rules in the timetable generator.
- A4 timetable print layouts with landscape and portrait orientations.
- Responsive public landing page.

## Timetable generation approach

The timetable generator in `timetable_generator.py` uses a randomized, bounded backtracking search. It schedules the most constrained classes and subjects first, assigns weekly subject occurrences to available day/period slots, and checks scheduling constraints while searching.

The generator includes rules for class-slot availability, faculty availability, laboratory occupancy, subject distribution across days, and avoiding adjacent periods for the same subject. Search is bounded by node and time limits; it is not presented as a proof of global optimality.

The application also performs timetable validation in its management workflows. Generated schedules are shown as a preview; replacing existing manual timetable entries is a separate administrator action.

## Technology stack

| Layer | Technology |
|---|---|
| Backend | Python, Flask |
| Frontend | HTML5, CSS3, JavaScript |
| Templates | Jinja2 |
| Database | MySQL 8.x |
| Python database connector | PyMySQL |
| Password hashing | Werkzeug security utilities |
| Local development environment | Windows and WAMP Server |

## Requirements

- Windows 10 or later (the commands below use PowerShell).
- Python 3.10 or newer.
- WAMP Server with MySQL 8.x, or a compatible local MySQL server.
- Git (for cloning the repository).

## Installation and setup (Windows)

### 1. Clone the repository

```powershell
git clone https://github.com/kamaleshselvaraju/department-exam-timetable-generation-system.git
cd department-exam-timetable-generation-system
```

### 2. Create and activate a virtual environment

```powershell
py -m venv .venv
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
.\.venv\Scripts\Activate.ps1
```

### 3. Install dependencies

```powershell
py -m pip install --upgrade pip
py -m pip install -r requirements.txt
```

### 4. Create the local environment file

```powershell
if (-not (Test-Path .env)) {
    Copy-Item .env.example .env
}
else {
    Write-Host ".env already exists. Keeping it unchanged."
}
```

Generate a secret key:

```powershell
py -c "import secrets; print(secrets.token_hex(32))"
```

Open `.env` and set your local MySQL connection details and generated `FLASK_SECRET_KEY`. The `.env` file is local configuration and must never be committed.

For the portfolio demo database, the configuration should use:

```dotenv
DB_HOST=localhost
DB_PORT=3306
DB_NAME=department_portfolio_demo
DB_USER=root
DB_PASSWORD=your_local_mysql_password
```

Use the appropriate MySQL username and password for your own environment. Do not copy real credentials into this README or any public file.

## Database setup

The repository contains:

- `database/schema.sql` — table definitions for a fresh installation.
- `database/seed_demo.py` — creates synthetic portfolio demonstration records in the fixed database `department_portfolio_demo`.

### Important schema safety notice

`database/schema.sql` contains `DROP TABLE IF EXISTS` statements for the application's tables. Import it **only into a newly created, empty database**. Importing it into a database that already contains records can delete and recreate those tables. Never run it against an existing project, college, or production database.

### 1. Create a fresh demo database

Start WAMP/MySQL, then create the database in phpMyAdmin or the MySQL client:

```sql
CREATE DATABASE department_portfolio_demo
CHARACTER SET utf8mb4
COLLATE utf8mb4_unicode_ci;
```

### 2. Import the schema

Select `department_portfolio_demo` as the target database. From the project root, the following PowerShell command can import the schema using the WAMP MySQL client; adjust the executable path to match your WAMP installation:

```powershell
Get-Content ".\database\schema.sql" -Raw |
    & "C:\wamp64\bin\mysql\mysql8.4.7\bin\mysql.exe" `
        --host=localhost `
        --port=3306 `
        --user=root `
        --password `
        department_portfolio_demo
```

Enter the local MySQL password when prompted. If your local MySQL root account has no password, use `--skip-password` instead of `--password`.

### 3. Seed synthetic demonstration data

Run the seeder from the project root:

```powershell
py .\database\seed_demo.py --database department_portfolio_demo --dry-run
py .\database\seed_demo.py --database department_portfolio_demo
```

The seeder asks you to type `department_portfolio_demo` to confirm the target. It only permits that fixed database, checks that all required tables exist and are empty, and uses a transaction for inserting records. It reads the MySQL host, port, username, and password from local environment configuration but deliberately ignores `DB_NAME` when choosing its target.

The demo seed creates fictional faculty and student accounts, sample subjects and classrooms, a generated department timetable, and sample examination timetable entries. Random Faculty and Student demo passwords are printed in the terminal when seeding succeeds. Save them locally if you need to log in; **do not commit or publish those credentials**. The Admin account is created separately.

### 4. Create the initial Admin account

The following command temporarily selects `department_portfolio_demo` for Admin creation. It does not modify your existing `.env` file:

```powershell
cmd /c "set DB_NAME=department_portfolio_demo&& py create_admin.py"
```

Follow the prompts to create a unique Admin username and a strong password. The script checks for an existing Admin account and prevents duplicate initial Admin creation. Keep the credentials private.

### 5. Run the application

```powershell
py .\app.py
```

Open:

```text
http://127.0.0.1:5000
```

Use the Admin, Faculty, and Student demonstration accounts created for your local demo database. Do not use real college credentials in a public demonstration.

## Testing

Compile the main Python files:

```powershell
py -m py_compile app.py timetable_generator.py test_timetable_generator.py test_app_routes.py test_validation.py create_admin.py database/seed_demo.py
```

Run the timetable generator test suite:

```powershell
py test_timetable_generator.py
```
Run the Flask route and security tests:

```powershell
py -m unittest test_app_routes.py
```

Run the input validation test suite:

```powershell
py -m unittest test_validation.py
```

Run the demo seeder's generator dry-run without connecting to MySQL:

```powershell
py .\database\seed_demo.py --database department_portfolio_demo --dry-run
```

The automated tests cover timetable generation, Flask route access control, session handling, cross-origin request protection, security headers, login input validation, identifier hashing, whole-number parsing, and exam scheduling validation. The Flask route and input validation tests run without requiring a MySQL connection. These checks do not replace full browser, MySQL integration, or production deployment testing.

## Security notes

- Keep `.env`, database backups, and generated demo passwords private.
- Use a unique, strong `FLASK_SECRET_KEY` in each environment.
- The application uses Werkzeug password hashing for account passwords.
- The application includes role-specific portals and session handling.
- `SESSION_COOKIE_SECURE` should be enabled when the application is served over HTTPS; keep it disabled for local HTTP development.
- Use a dedicated, least-privilege MySQL account rather than `root` for a shared or deployed environment.
- Do not publish real student, faculty, or institutional database records.

## Project structure

```text
Department-Exam-Timetable-Generation-System/
├── app.py
├── create_admin.py
├── timetable_generator.py
├── test_timetable_generator.py
├── test_app_routes.py
├── test_validation.py
├── requirements.txt
├── README.md
├── .env.example
├── .gitignore
├── database/
│   ├── schema.sql
│   └── seed_demo.py
├── docs/
│   └── screenshots/
│       ├── home-page.png
│       ├── admin-dashboard.png
│       ├── smart-timetable-generator.png
│       ├── faculty-dashboard.png
│       ├── faculty-timetable.png
│       ├── student-dashboard.png
│       ├── student-timetable.png
│       └── exam-timetable.png
├── templates/
│   ├── index.html
│   ├── change_password.html
│   ├── admin/
│   ├── faculty/
│   └── student/
└── static/
    ├── css/
    ├── js/
    └── images/
```

## Limitations and deployment considerations

This project is an academic portfolio application intended for local development and demonstration. The Flask development server is not intended for production deployment.

Before production use, configure a production WSGI server, HTTPS, a dedicated database account, managed secrets, database backups, monitoring, and complete security and integration testing.

## Author

**Kamalesh**
MCA Final-Year Academic Project
Thanthai Periyar Government Arts and Science College (Autonomous), Tiruchirappalli

- GitHub: https://github.com/kamaleshselvaraju
- LinkedIn: https://linkedin.com/in/kamaleshselvaraju
