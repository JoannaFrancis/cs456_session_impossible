# CS456 Course Portal

A local Flask and SQLite course portal for CS456 Mini Group Project 2. This version implements sign-in, server-side sessions, a signed-in account page, and sign-out.

## Run locally

1. Install and start Docker Desktop on Windows or macOS, or use Docker Engine with the Compose plugin on Linux.
2. From the repository root, in the folder containing `compose.yaml`, run:

   ```sh
   docker compose up --build
   ```

3. Open [http://localhost:8000](http://localhost:8000) and sign in with the demo account.

   | Username | Password |
   | --- | --- |
   | `demo` | `Portal-demo!` |

SQLite initializes and seeds the demo account on first startup. The `login-data` Docker volume keeps the database between restarts. The credentials above are for local testing.

Press **Ctrl+C** in the terminal to stop the app. To remove the stopped containers while keeping the database, run `docker compose down`.

## Quick smoke test

| Action | Expected result |
| --- | --- |
| Open the portal in a signed-out browser | The course overview and sign-in form appear. |
| Submit an incorrect password | The portal shows **Invalid username or password**. |
| Sign in with the demo account | The portal opens `/account` and displays **Signed in as demo**. |
| Sign out, then open [http://localhost:8000/account](http://localhost:8000/account) | The portal redirects to the sign-in page. |

## Project files

| File | Purpose |
| --- | --- |
| `app.py` | Verifies credentials and manages login, session validation, and logout. |
| `schema.sql` | Defines the SQLite users and sessions tables. |
| `templates/course-portal.html` | Renders the course overview, sign-in form, and signed-in account view. |
| `Dockerfile` and `compose.yaml` | Build and run the app locally. |

## Next integration

The role and grade work can build on the authenticated user ID in `g.portal_session["user_id"]`. The final portal will need student and professor permissions, a student view that returns only that student's grades, and a professor operation that saves grade updates. When those features are connected, update this README with the two seeded student accounts and the seeded professor account.
