import hmac
import logging
import os
import secrets
import threading
import time
from dataclasses import dataclass
from functools import wraps
from typing import Any, Callable, TypeVar

import httpx
from dotenv import load_dotenv
from flask import (
    Flask,
    abort,
    flash,
    g,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
from postgrest.exceptions import APIError
from supabase import Client, ClientOptions, create_client
from supabase_auth.errors import AuthApiError

load_dotenv()

app = Flask(__name__)
app.config.update(
    SECRET_KEY=os.environ.get("FLASK_SECRET_KEY") or secrets.token_hex(32),
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    SESSION_COOKIE_SECURE=os.environ.get("COOKIE_SECURE", "").lower() == "true",
)

logger = logging.getLogger(__name__)
F = TypeVar("F", bound=Callable[..., Any])


@dataclass(frozen=True)
class AuthSession:
    user_id: str
    email: str
    access_token: str
    expires_at: float


_auth_sessions: dict[str, AuthSession] = {}
_auth_sessions_lock = threading.Lock()


class SupabaseConfigurationError(RuntimeError):
    pass


def _supabase_client(access_token: str | None = None) -> Client:
    url = os.environ.get("SUPABASE_URL")
    key = os.environ.get("SUPABASE_KEY")
    if not url or not key:
        raise SupabaseConfigurationError(
            "Set SUPABASE_URL and SUPABASE_KEY before connecting to Supabase."
        )

    options = ClientOptions(
        auto_refresh_token=False,
        persist_session=False,
    )
    if access_token:
        options.headers["Authorization"] = f"Bearer {access_token}"
    return create_client(url, key, options=options)


def _current_auth_session() -> AuthSession | None:
    session_id = session.get("auth_session_id")
    if not session_id:
        return None

    with _auth_sessions_lock:
        auth_session = _auth_sessions.get(session_id)
        if auth_session and auth_session.expires_at <= time.time():
            del _auth_sessions[session_id]
            auth_session = None

    if auth_session is None:
        session.clear()
    return auth_session


def _login_required(view: F) -> F:
    @wraps(view)
    def wrapped(*args: Any, **kwargs: Any) -> Any:
        auth_session = _current_auth_session()
        if auth_session is None:
            flash("Please log in to continue.", "info")
            return redirect(url_for("login"))
        g.auth_session = auth_session
        return view(*args, **kwargs)

    return wrapped  # type: ignore[return-value]


@app.before_request
def check_csrf_token() -> None:
    if request.method != "POST":
        return

    submitted_token = request.form.get("csrf_token", "")
    expected_token = session.get("csrf_token", "")
    if not expected_token or not hmac.compare_digest(submitted_token, expected_token):
        abort(400, description="Your form expired. Please refresh the page and try again.")


@app.context_processor
def inject_template_helpers() -> dict[str, Any]:
    def csrf_token() -> str:
        token = session.get("csrf_token")
        if not token:
            token = secrets.token_urlsafe(32)
            session["csrf_token"] = token
        return token

    return {"csrf_token": csrf_token}


def _start_user_session(user: Any, auth_session: Any) -> None:
    session.clear()
    session["csrf_token"] = secrets.token_urlsafe(32)
    session_id = secrets.token_urlsafe(32)
    expires_at = getattr(auth_session, "expires_at", None) or time.time() + 3600
    stored_session = AuthSession(
        user_id=user.id,
        email=user.email or "",
        access_token=auth_session.access_token,
        expires_at=float(expires_at),
    )
    with _auth_sessions_lock:
        _auth_sessions[session_id] = stored_session
    session["auth_session_id"] = session_id


def _configuration_message() -> str:
    return "Add SUPABASE_URL and SUPABASE_KEY to your environment to connect the app."


@app.route("/")
@_login_required
def index() -> Any:
    auth_session: AuthSession = g.auth_session

    task_filter = request.args.get("filter", "all")
    if task_filter not in {"all", "active", "completed"}:
        task_filter = "all"

    todos: list[dict[str, Any]] = []
    load_error = False
    total_count = 0
    try:
        result = (
            _supabase_client(auth_session.access_token)
            .table("todos")
            .select("id, title, notes, is_complete, created_at")
            .eq("user_id", auth_session.user_id)
            .order("created_at", desc=True)
            .execute()
        )
        all_todos = result.data or []
        total_count = len(all_todos)
        if task_filter == "active":
            todos = [todo for todo in all_todos if not todo["is_complete"]]
        elif task_filter == "completed":
            todos = [todo for todo in all_todos if todo["is_complete"]]
        else:
            todos = all_todos
        completed_count = sum(bool(todo["is_complete"]) for todo in all_todos)
    except SupabaseConfigurationError:
        flash(_configuration_message(), "error")
        load_error = True
        completed_count = 0
    except (APIError, httpx.HTTPError):
        logger.exception("Could not load todos from Supabase.")
        flash("Your tasks could not be loaded. Please try again.", "error")
        load_error = True
        completed_count = 0

    return render_template(
        "index.html",
        todos=todos,
        task_filter=task_filter,
        user_email=auth_session.email,
        completed_count=completed_count,
        total_count=total_count,
        load_error=load_error,
    )


@app.route("/signup", methods=["GET", "POST"])
def signup() -> Any:
    if request.method == "GET":
        if _current_auth_session():
            return redirect(url_for("index"))
        return render_template("auth.html", mode="signup")

    email = request.form.get("email", "").strip().lower()
    password = request.form.get("password", "")
    if not email or not password:
        flash("Please enter your email and password.", "error")
        return render_template("auth.html", mode="signup"), 400
    if len(password) < 8:
        flash("Choose a password with at least 8 characters.", "error")
        return render_template("auth.html", mode="signup"), 400

    try:
        response = _supabase_client().auth.sign_up(
            {"email": email, "password": password}
        )
    except AuthApiError:
        flash("We couldn't create your account. Check your details and try again.", "error")
        return render_template("auth.html", mode="signup"), 400
    except SupabaseConfigurationError:
        flash(_configuration_message(), "error")
        return render_template("auth.html", mode="signup"), 503
    except httpx.HTTPError:
        logger.exception("Supabase sign-up request failed.")
        flash("We couldn't reach the account service. Please try again.", "error")
        return render_template("auth.html", mode="signup"), 503

    if response.session:
        _start_user_session(response.user, response.session)
        flash("Your account is ready. Let's make today a little lighter!", "success")
        return redirect(url_for("index"))

    flash("Check your inbox to confirm your email, then come back to log in.", "success")
    return redirect(url_for("login"))


@app.route("/login", methods=["GET", "POST"])
def login() -> Any:
    if request.method == "GET":
        if _current_auth_session():
            return redirect(url_for("index"))
        return render_template("auth.html", mode="login")

    email = request.form.get("email", "").strip().lower()
    password = request.form.get("password", "")
    if not email or not password:
        flash("Please enter your email and password.", "error")
        return render_template("auth.html", mode="login"), 400

    try:
        response = _supabase_client().auth.sign_in_with_password(
            {"email": email, "password": password}
        )
    except AuthApiError:
        flash("That email and password don't look right. Please try again.", "error")
        return render_template("auth.html", mode="login"), 401
    except SupabaseConfigurationError:
        flash(_configuration_message(), "error")
        return render_template("auth.html", mode="login"), 503
    except httpx.HTTPError:
        logger.exception("Supabase sign-in request failed.")
        flash("We couldn't reach the account service. Please try again.", "error")
        return render_template("auth.html", mode="login"), 503

    _start_user_session(response.user, response.session)
    flash("Welcome back! Your little corner is ready.", "success")
    return redirect(url_for("index"))


@app.post("/logout")
def logout() -> Any:
    session_id = session.pop("auth_session_id", None)
    if session_id:
        with _auth_sessions_lock:
            _auth_sessions.pop(session_id, None)
    session.clear()
    flash("You've been logged out. See you soon!", "success")
    return redirect(url_for("login"))


@app.post("/todos")
@_login_required
def create_todo() -> Any:
    title = request.form.get("title", "").strip()
    notes = request.form.get("notes", "").strip()
    if not title:
        flash("Give your task a title first.", "error")
        return redirect(url_for("index"))
    if len(title) > 160 or len(notes) > 2000:
        flash("Keep the title under 160 characters and notes under 2,000.", "error")
        return redirect(url_for("index"))

    auth_session: AuthSession = g.auth_session
    try:
        _supabase_client(auth_session.access_token).table("todos").insert(
            {
                "user_id": auth_session.user_id,
                "title": title,
                "notes": notes or None,
            }
        ).execute()
    except SupabaseConfigurationError:
        flash(_configuration_message(), "error")
    except (APIError, httpx.HTTPError):
        logger.exception("Could not create a todo in Supabase.")
        flash("Your task couldn't be saved. Please try again.", "error")
    else:
        flash("A little step added to your list.", "success")
    return redirect(url_for("index"))


@app.post("/todos/<int:todo_id>/update")
@_login_required
def update_todo(todo_id: int) -> Any:
    title = request.form.get("title", "").strip()
    notes = request.form.get("notes", "").strip()
    if not title or len(title) > 160 or len(notes) > 2000:
        flash("Add a title (up to 160 characters) and notes under 2,000.", "error")
        return redirect(url_for("index"))

    auth_session: AuthSession = g.auth_session
    try:
        result = (
            _supabase_client(auth_session.access_token)
            .table("todos")
            .update({"title": title, "notes": notes or None})
            .eq("id", todo_id)
            .eq("user_id", auth_session.user_id)
            .select("id")
            .execute()
        )
    except SupabaseConfigurationError:
        flash(_configuration_message(), "error")
    except (APIError, httpx.HTTPError):
        logger.exception("Could not update a todo in Supabase.")
        flash("Your task couldn't be updated. Please try again.", "error")
    else:
        flash(
            "Task updated." if result.data else "That task wasn't found.",
            "success" if result.data else "error",
        )
    return redirect(url_for("index"))


@app.post("/todos/<int:todo_id>/toggle")
@_login_required
def toggle_todo(todo_id: int) -> Any:
    is_complete = request.form.get("is_complete") == "true"
    auth_session: AuthSession = g.auth_session
    try:
        result = (
            _supabase_client(auth_session.access_token)
            .table("todos")
            .update({"is_complete": is_complete})
            .eq("id", todo_id)
            .eq("user_id", auth_session.user_id)
            .select("id")
            .execute()
        )
    except SupabaseConfigurationError:
        flash(_configuration_message(), "error")
    except (APIError, httpx.HTTPError):
        logger.exception("Could not change todo completion in Supabase.")
        flash("Your task couldn't be updated. Please try again.", "error")
    else:
        flash(
            "Lovely, one more thing done!" if is_complete else "Task moved back to your list.",
            "success",
        ) if result.data else flash("That task wasn't found.", "error")
    return redirect(url_for("index"))


@app.post("/todos/<int:todo_id>/delete")
@_login_required
def delete_todo(todo_id: int) -> Any:
    auth_session: AuthSession = g.auth_session
    try:
        result = (
            _supabase_client(auth_session.access_token)
            .table("todos")
            .delete()
            .eq("id", todo_id)
            .eq("user_id", auth_session.user_id)
            .select("id")
            .execute()
        )
    except SupabaseConfigurationError:
        flash(_configuration_message(), "error")
    except (APIError, httpx.HTTPError):
        logger.exception("Could not delete a todo from Supabase.")
        flash("Your task couldn't be deleted. Please try again.", "error")
    else:
        flash("Task cleared away.", "success") if result.data else flash(
            "That task wasn't found.", "error"
        )
    return redirect(url_for("index"))


if __name__ == "__main__":
    app.run(debug=os.environ.get("FLASK_DEBUG", "").lower() == "true")
