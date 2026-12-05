# CS456 Course Portal

A local Flask and SQLite course portal for CS456 Mini Group Project 2. It implements sign-in, server-side sessions, sign-out, and three user roles: anonymous visitor, student, and professor.

## Run locally

1. Install and start Docker Desktop on Windows or macOS, or use Docker Engine with the Compose plugin on Linux.
2. From the repository root, in the folder containing `compose.yaml`, run:

   ```sh
   docker compose up --build
   ```

3. Open [http://localhost:8000](http://localhost:8000) and sign in with one of the test accounts.

   | Username | Password | Role |
   | --- | --- | --- |
   | `user1` | `Student-one!` | Student (standard user) |
   | `user2` | `Student-two!` | Student (standard user) |
   | `admin` | `Professor-admin!` | Professor (administrator) |

SQLite initializes and seeds these accounts and sample grades for `user1` and `user2` on first startup. The `login-data` Docker volume keeps the database between restarts. The credentials above are for local testing.

Press **Ctrl+C** in the terminal to stop the app. To remove the stopped containers while keeping the database, run `docker compose down`.

## Roles

| Role | Description |
| --- | --- |
| Anonymous visitor | Not signed in. Can view the course overview and sign in; `/account` redirects to sign-in. |
| Student (`user1`, `user2`) | Authenticated standard user. Can view only their own grades. |
| Professor (`admin`) | Authenticated administrator. Can view and update every student's grades. |

Each user's role is stored in the `users` table. On every request the app looks up the session ID from the `HttpOnly` cookie, joins it to the user, and reads the role from the database, so the client cannot choose its own role.

## Quick smoke test

| Action | Expected result |
| --- | --- |
| Open the portal in a signed-out browser | The course overview and sign-in form appear. |
| Submit an incorrect password | The portal shows **Invalid username or password**. |
| Sign in as `user1` | The portal opens `/account` and displays **Signed in as user1 (student)**. |
| Sign in as `user1` | **My grades** lists Homework 1: 88, Homework 2: 94, Midterm: 92, and no `user2` grades. |
| Sign in as `user2` | **My grades** lists Homework 1: 75, Homework 2: 83, Midterm: 81, and no `user1` grades. |
| Sign in as `admin` | The portal opens `/account` and displays **Signed in as admin (professor)** and **All student grades** for both students. |
| As `admin`, change `user1` Midterm to 95 and select **Save** | The page reloads with 95; `user1` sees 95 after signing in. |
| Sign out, then open [http://localhost:8000/account](http://localhost:8000/account) | The portal redirects to the sign-in page. |

## Project files

| File | Purpose |
| --- | --- |
| `app.py` | Verifies credentials, manages login, session validation, and logout, loads each user's role, and runs the protected grade operations. |
| `schema.sql` | Defines the SQLite users (with roles), sessions, and grades tables. |
| `templates/course-portal.html` | Renders the course overview, sign-in form, and signed-in account view with the student or professor grade table. |
| `Dockerfile` and `compose.yaml` | Build and run the app locally. |

## Protected operations

| Operation | Route | Allowed | Anonymous visitor | Student |
| --- | --- | --- | --- | --- |
| View own grades | `GET /account` | Student | Redirected to sign-in | Sees only their own rows |
| View all students' grades | `GET /account` | Professor | Redirected to sign-in | Sees only their own rows |
| Update a grade | `POST /grades/update` | Professor | Redirected to sign-in | `403 Forbidden` |

- The student's ID comes from the server-side session, never from the URL or a form field, so a student cannot request another student's grades.
- `POST /grades/update` checks the role, then the CSRF token, then the input: the score must be a number from 0 to 100 (`400` otherwise), and the grade must belong to a student (`404` otherwise). SQL uses `?` placeholders.
- Seeded grades use `INSERT OR IGNORE`, so restarting the app does not overwrite the professor's changes.
