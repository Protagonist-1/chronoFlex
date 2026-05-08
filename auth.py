"""
auth.py  —  Authentication blueprint for ChronoFlex
Handles: register, login, logout, username selection, Google OAuth
"""

from flask import (Blueprint, render_template, request, redirect,
                   url_for, session, jsonify)
from werkzeug.security import generate_password_hash, check_password_hash
from datetime import datetime, timezone
import re, random, string

from db import users_col

auth_bp = Blueprint("auth", __name__)

# ── helpers ─────────────────────────────

def _slug(email: str) -> str:
    """Derive a base username from an email address."""
    base = email.split("@")[0]
    base = re.sub(r"[^a-z0-9]", "", base.lower())
    suffix = "".join(random.choices(string.digits, k=4))
    return (base[:12] or "player") + suffix


def _username_free(username: str) -> bool:
    return users_col.find_one({"username": username}) is None


def _email_free(email: str) -> bool:
    return users_col.find_one({"email": email}) is None


def _create_user(email: str, username: str,
                 password_hash: str | None = None,
                 google_id: str | None = None) -> str:
    doc = {
        "email":         email,
        "username":      username,
        "password_hash": password_hash,
        "google_id":     google_id,
        "created_at":    datetime.now(timezone.utc),
        "rating":        800,
        "peak_rating":   800,
        "stats": {
            "total": 0, "wins": 0, "losses": 0, "draws": 0,
            "casual": 0, "competitive": 0,
            "win_streak": 0, "longest_streak": 0,
        }
    }
    result = users_col.insert_one(doc)
    return str(result.inserted_id)


# ── routes 

@auth_bp.route("/register", methods=["GET", "POST"])
def register():
    import os
    if request.method == "GET":
        return render_template("register.html",
            google_client_id=os.environ.get("GOOGLE_CLIENT_ID", ""))

    data  = request.get_json(silent=True) or {}
    email = data.get("email", "").strip().lower()
    pwd   = data.get("password", "")
    cpwd  = data.get("confirm_password", "")

    if not email or not pwd:
        return jsonify(ok=False, msg="Email and password are required.")
    if pwd != cpwd:
        return jsonify(ok=False, msg="Passwords do not match.")
    if len(pwd) < 6:
        return jsonify(ok=False, msg="Password must be at least 6 characters.")
    if not _email_free(email):
        return jsonify(ok=False, msg="Email already registered.")

    pw_hash = generate_password_hash(pwd)
    suggested = _slug(email)
    while not _username_free(suggested):
        suggested = _slug(email)

    # Stash in session until username confirmed
    session["pending_reg"] = {
        "email":     email,
        "pw_hash":   pw_hash,
        "suggested": suggested,
    }
    return jsonify(ok=True, suggested=suggested)


@auth_bp.route("/choose-username", methods=["GET", "POST"])
def choose_username():
    if request.method == "GET":
        pending = session.get("pending_reg") or session.get("pending_google")
        if not pending:
            return redirect(url_for("auth.register"))
        return render_template("choose_username.html",
                               suggested=pending.get("suggested", ""))

    data     = request.get_json(silent=True) or {}
    username = data.get("username", "").strip()

    if not username or len(username) < 3:
        return jsonify(ok=False, msg="Username must be at least 3 characters.")
    if not re.match(r"^[a-z0-9_]+$", username.lower()):
        return jsonify(ok=False, msg="Only letters, numbers, underscores allowed.")
    if not _username_free(username):
        return jsonify(ok=False, msg="Username already taken.")

    # Finalise registration
    pending = session.pop("pending_reg", None) or session.pop("pending_google", None)
    if not pending:
        return jsonify(ok=False, msg="Session expired. Please register again.")

    user_id = _create_user(
        email         = pending["email"],
        username      = username,
        password_hash = pending.get("pw_hash"),
        google_id     = pending.get("google_id"),
    )
    session["user_id"]  = user_id
    session["username"] = username
    return jsonify(ok=True, redirect=url_for("dashboard.index"))


@auth_bp.route("/check-username")
def check_username():
    uname = request.args.get("username", "").strip().lower()
    if not uname or len(uname) < 3:
        return jsonify(available=False, msg="Too short")
    if not re.match(r"^[a-z0-9_]+$", uname):
        return jsonify(available=False, msg="Invalid characters")
    avail = _username_free(uname)
    return jsonify(available=avail,
                   msg="Available ✅" if avail else "Already taken ❌")


@auth_bp.route("/login", methods=["GET", "POST"])
def login():
    import os
    if request.method == "GET":
        return render_template("login.html",
            google_client_id=os.environ.get("GOOGLE_CLIENT_ID", ""))

    data       = request.get_json(silent=True) or {}
    identifier = data.get("identifier", "").strip()
    pwd        = data.get("password", "")

    if not identifier or not pwd:
        return jsonify(ok=False, msg="All fields required.")

    # Allow login by email OR username
    user = (users_col.find_one({"email": identifier.lower()}) or
            users_col.find_one({"username": identifier}))

    if not user or not user.get("password_hash"):
        return jsonify(ok=False, msg="Invalid credentials.")
    if not check_password_hash(user["password_hash"], pwd):
        return jsonify(ok=False, msg="Invalid credentials.")

    session["user_id"]  = str(user["_id"])
    session["username"] = user["username"]
    return jsonify(ok=True, redirect=url_for("dashboard.index"))


@auth_bp.route("/logout")
def logout():
    session.clear()
    response = redirect("/")
    response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
    response.headers["Pragma"]        = "no-cache"
    response.headers["Expires"]       = "0"
    return response


# ── Google OAuth (client-side token flow) 

@auth_bp.route("/google-auth", methods=["POST"])
def google_auth():
    """
    Receives the Google ID-token from the frontend (Google One-Tap / GSI).
    Verifies it, then either logs in or starts username-selection flow.
    """
    try:
        from google.oauth2 import id_token
        from google.auth.transport import requests as grequests
        import os
        CLIENT_ID = os.environ.get("GOOGLE_CLIENT_ID", "")
    except ImportError:
        return jsonify(ok=False, msg="Google auth library not installed.")

    token = (request.get_json(silent=True) or {}).get("credential", "")
    if not token:
        return jsonify(ok=False, msg="No credential provided.")

    try:
        info = id_token.verify_oauth2_token(
            token,
            grequests.Request(),
            CLIENT_ID,
            clock_skew_in_seconds=10
        )
    except Exception as e:
        return jsonify(ok=False, msg=f"Token verification failed: {e}")

    google_id = info["sub"]
    email     = info.get("email", "").lower()

    # Returning user?
    user = users_col.find_one({"google_id": google_id})
    if user:
        session["user_id"]  = str(user["_id"])
        session["username"] = user["username"]
        return jsonify(ok=True, redirect=url_for("dashboard.index"))

    # Existing email (linked)?
    user = users_col.find_one({"email": email})
    if user:
        users_col.update_one({"_id": user["_id"]}, {"$set": {"google_id": google_id}})
        session["user_id"]  = str(user["_id"])
        session["username"] = user["username"]
        return jsonify(ok=True, redirect=url_for("dashboard.index"))

    # New user → username selection
    suggested = _slug(email)
    while not _username_free(suggested):
        suggested = _slug(email)

    session["pending_google"] = {
        "email":     email,
        "google_id": google_id,
        "suggested": suggested,
    }
    return jsonify(ok=True, redirect=url_for("auth.choose_username"))
