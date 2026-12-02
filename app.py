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
DEMO_USERNAME = "demo"
DEMO_PASSWORD = "Portal-demo!"


def connect(path):
    database = sqlite3.connect(path)
    database.row_factory = sqlite3.Row
    database.execute("PRAGMA foreign_keys = ON")
    return database


def initialize_database(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    with closing(connect(path)) as database:
        database.executescript(SCHEMA.read_text(encoding="utf-8"))
        with database:
            database.execute("BEGIN IMMEDIATE")
            exists = database.execute(
                "SELECT 1 FROM users WHERE username = ?", (DEMO_USERNAME,)
            ).fetchone()
            if exists is None:
                database.execute(
                    "INSERT INTO users (username, password_hash) VALUES (?, ?)",
                    (DEMO_USERNAME, generate_password_hash(DEMO_PASSWORD)),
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
                      users.username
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
        session = g.portal_session
        if session is None or session["user_id"] is None:
            return redirect(url_for("home"))
        return render_template("course-portal.html", user=session)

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
