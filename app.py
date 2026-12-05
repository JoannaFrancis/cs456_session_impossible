import os
import secrets
import sqlite3
import time
from contextlib import closing
from pathlib import Path

from flask import Flask, abort, g, make_response, redirect, render_template, request, url_for
from werkzeug.security import check_password_hash, generate_password_hash

SCHEMA = Path(__file__).with_name("schema.sql")
SESSION_COOKIE = "portal_session"
SIGN_IN_SECONDS = 600
SESSION_SECONDS = 3600

STUDENT = "student"
PROFESSOR = "professor"

#Basic users built in
SEED_USERS = [
    ("user1", "Student-one!", STUDENT),
    ("user2", "Student-two!", STUDENT),
    ("admin", "Professor-admin!", PROFESSOR),
]
# Pre-seeded grades for the student accounts
SEED_GRADES = {
    "user1": [("Homework 1", 88), ("Homework 2", 94), ("Midterm", 92)],
    "user2": [("Homework 1", 75), ("Homework 2", 83), ("Midterm", 81)],
}


def connect(path):
    database = sqlite3.connect(path)
    database.row_factory = sqlite3.Row
    database.execute("PRAGMA foreign_keys = ON")
    return database


def initialize_database(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    with closing(connect(path)) as database:
        database.executescript(SCHEMA.read_text(encoding="utf-8"))

        columns = {row["name"] for row in database.execute("PRAGMA table_info(users)")}
        if "role" not in columns:
            database.execute(
                "ALTER TABLE users ADD COLUMN role TEXT NOT NULL DEFAULT 'student' "
                "CHECK (role IN ('student', 'professor'))"
            )
        with database:
            database.execute("BEGIN IMMEDIATE")
            for username, password, role in SEED_USERS:
                exists = database.execute(
                    "SELECT 1 FROM users WHERE username = ?", (username,)
                ).fetchone()
                if exists is None:
                    database.execute(
                        "INSERT INTO users (username, password_hash, role) VALUES (?, ?, ?)",
                        (username, generate_password_hash(password), role),
                    )
            for username, grades in SEED_GRADES.items():
                for assignment, score in grades:
                    database.execute(
                        """INSERT OR IGNORE INTO grades (student_id, assignment, score)
                           SELECT id, ?, ? FROM users WHERE username = ?""",
                        (assignment, score, username),
                    )


def create_app(database_path=None):
    app = Flask(__name__)
    path = Path(database_path or os.environ.get("PORTAL_DB", "instance/portal-login.sqlite3"))
    initialize_database(path)
    secure_cookie = os.environ.get("PORTAL_SECURE_COOKIE") == "1"
    dummy_password_hash = generate_password_hash(secrets.token_urlsafe(32))
    app.config["MAX_CONTENT_LENGTH"] = 16 * 1024

    @app.before_request
    def load_session():
        g.db = connect(path)
        g.portal_session = g.db.execute(
            """SELECT sessions.id, sessions.csrf_token, users.id AS user_id,
                      users.username, users.role
               FROM sessions LEFT JOIN users ON users.id = sessions.user_id
               WHERE sessions.id = ? AND sessions.expires_at > ?""",
            (request.cookies.get(SESSION_COOKIE), int(time.time())),
        ).fetchone()

    @app.after_request
    def prevent_caching(response):
        response.headers["Cache-Control"] = "no-store"
        return response

    @app.teardown_request
    def close_database(_error):
        database = g.pop("db", None)
        if database is not None:
            database.close()

    def new_session(user_id, lifetime, old_id=None):
        session_id = secrets.token_urlsafe(32)
        csrf_token = secrets.token_urlsafe(32)
        now = int(time.time())

        with g.db:
            if old_id is not None:
                deleted = g.db.execute(
                    "DELETE FROM sessions WHERE id = ? AND expires_at > ?", (old_id, now)
                )
                if deleted.rowcount != 1:
                    abort(400, "This form expired. Reload the page and try again.")
            g.db.execute("DELETE FROM sessions WHERE expires_at <= ?", (now,))
            g.db.execute(
                "INSERT INTO sessions (id, user_id, csrf_token, expires_at) VALUES (?, ?, ?, ?)",
                (session_id, user_id, csrf_token, now + lifetime),
            )

        return session_id, csrf_token

    def set_session_cookie(response, session_id, lifetime):
        response.set_cookie(
            SESSION_COOKIE, session_id, max_age=lifetime, httponly=True,
            samesite="Lax", secure=secure_cookie,
        )
        return response

    def validate_form():
        session = g.portal_session
        submitted_token = request.form.get("csrf_token", "")
        if session is None or not secrets.compare_digest(
            session["csrf_token"].encode("ascii"), submitted_token.encode("utf-8")
        ):
            abort(400, "This form expired. Reload the page and try again.")

    # Roles: 
    # anonymous visitor (no signed-in user on the session) 
    # student(standard user)
    # and professor (administrator). 

    def require_signed_in():
        session = g.portal_session
        if session is None or session["user_id"] is None:
            return None
        return session

    def require_professor():
        session = require_signed_in()
        if session is not None and session["role"] != PROFESSOR:
            abort(403, "Only the professor can do this.")
        return session

    @app.get("/")
    def home():
        session = g.portal_session
        if session is not None:
            if session["user_id"] is not None:
                return redirect(url_for("account"))
            return render_template("course-portal.html", csrf_token=session["csrf_token"])

        session_id, csrf_token = new_session(None, SIGN_IN_SECONDS)
        response = make_response(render_template("course-portal.html", csrf_token=csrf_token))
        return set_session_cookie(response, session_id, SIGN_IN_SECONDS)

    @app.post("/login")
    def login():
        validate_form()
        session = g.portal_session
        if session["user_id"] is not None:
            return redirect(url_for("account"), code=303)

        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        user = g.db.execute(
            "SELECT id, password_hash FROM users WHERE username = ?", (username,)
        ).fetchone()
        password_hash = user["password_hash"] if user is not None else dummy_password_hash
        password_matches = check_password_hash(password_hash, password)
        if user is None or not password_matches:
            return render_template(
                "course-portal.html", csrf_token=session["csrf_token"],
                error="Invalid username or password.",
            ), 401

        session_id, _ = new_session(user["id"], SESSION_SECONDS, old_id=session["id"])
        response = redirect(url_for("account"), code=303)
        return set_session_cookie(response, session_id, SESSION_SECONDS)

    @app.get("/account")
    def account():
        session = require_signed_in()
        if session is None:
            return redirect(url_for("home"))

        if session["role"] == PROFESSOR:
            # Protected operation: the professor sees every student's grades.
            grades = g.db.execute(
                """SELECT users.id AS student_id, users.username,
                          grades.assignment, grades.score
                   FROM grades JOIN users ON users.id = grades.student_id
                   WHERE users.role = ?
                   ORDER BY users.username, grades.assignment""",
                (STUDENT,),
            ).fetchall()
        else:
            # Protected operation: a student sees only their own grades. The
            # student ID comes from the server-side session, never the request.
            grades = g.db.execute(
                """SELECT assignment, score FROM grades
                   WHERE student_id = ? ORDER BY assignment""",
                (session["user_id"],),
            ).fetchall()

        return render_template("course-portal.html", user=session, grades=grades)

    @app.post("/grades/update")
    def update_grade():
        # Protected operation: only the professor can change a grade.
        session = require_professor()  # a signed-in student gets 403 here
        if session is None:
            return redirect(url_for("home"), code=303)
        validate_form()

        try:
            student_id = int(request.form["student_id"])
            score = float(request.form["score"])
        except (KeyError, ValueError):
            abort(400, "Invalid grade.")
        assignment = request.form.get("assignment", "")
        if not 0 <= score <= 100:  # also rejects NaN
            abort(400, "Score must be between 0 and 100.")

        with g.db:
            updated = g.db.execute(
                """UPDATE grades SET score = ?
                   WHERE student_id = ? AND assignment = ?
                     AND student_id IN (SELECT id FROM users WHERE role = ?)""",
                (score, student_id, assignment, STUDENT),
            )
        if updated.rowcount != 1:
            abort(404, "Grade not found.")
        return redirect(url_for("account"), code=303)

    @app.post("/logout")
    def logout():
        validate_form()
        with g.db:
            g.db.execute("DELETE FROM sessions WHERE id = ?", (g.portal_session["id"],))
        response = redirect(url_for("home"), code=303)
        response.delete_cookie(SESSION_COOKIE, httponly=True, samesite="Lax", secure=secure_cookie)
        return response

    return app


if __name__ == "__main__":
    create_app().run(host=os.environ.get("PORTAL_HOST", "127.0.0.1"), port=8000)
