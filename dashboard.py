"""
dashboard.py  —  Dashboard blueprint for ChronoFlex
"""

from flask import Blueprint, render_template, session, redirect, url_for, jsonify, make_response
from bson import ObjectId
from db import users_col, games_col

dashboard_bp = Blueprint("dashboard", __name__)

NO_CACHE = {
    "Cache-Control": "no-store, no-cache, must-revalidate, max-age=0",
    "Pragma":        "no-cache",
    "Expires":       "0",
}


def _login_required(f):
    from functools import wraps
    @wraps(f)
    def wrapper(*args, **kwargs):
        if "user_id" not in session:
            return redirect(url_for("auth.login"))
        return f(*args, **kwargs)
    return wrapper


def _get_user():
    uid = session.get("user_id")
    if not uid:
        return None
    return users_col.find_one({"_id": ObjectId(uid)})


def _badge(rating: int, avg_accuracy: float) -> dict:
    if rating >= 1400 or avg_accuracy >= 85:
        return {"label": "Advanced",          "color": "#A855F7", "icon": "🏆"}
    if rating >= 1100 or avg_accuracy >= 70:
        return {"label": "Tactical Player",   "color": "#4F8CFF", "icon": "⚔️"}
    if rating >= 950  or avg_accuracy >= 55:
        return {"label": "Consistent Player", "color": "#19C37D", "icon": "📈"}
    if rating >= 850:
        return {"label": "Intermediate",      "color": "#F59E0B", "icon": "⚡"}
    return     {"label": "Beginner",          "color": "#AAB2C0", "icon": "🌱"}


# ─────────────────────────────────────────────────────────────────────────────

@dashboard_bp.route("/dashboard")
@_login_required
def index():
    user   = _get_user()
    if not user:
        return redirect(url_for("auth.login"))

    # Last 20 games for history table
    games  = list(games_col.find({"user_id": str(user["_id"])})
                            .sort("played_at", -1).limit(20))

    stats  = user.get("stats", {})
    total  = stats.get("total", 0)
    wins   = stats.get("wins",  0)
    losses = stats.get("losses",0)
    draws  = stats.get("draws", 0)

    # Avg accuracy from last 20 games
    acc_list  = [g.get("accuracy", 0) for g in games]
    avg_acc   = round(sum(acc_list) / len(acc_list), 1) if acc_list else 0

    win_rate  = round((wins / total) * 100, 1) if total else 0
    badge     = _badge(user.get("rating", 800), avg_acc)

    # Chart data — last 5 games (oldest first for trend)
    last5     = games[:5][::-1]
    acc_trend = [g.get("accuracy", 0) for g in last5]
    acc_labels= [f"G{i+1}" for i in range(len(last5))]

    # Rating history from last 10 games
    last10    = games[:10][::-1]
    rat_data  = [g.get("rating_after", user.get("rating", 800)) for g in last10]
    rat_labels= [f"G{i+1}" for i in range(len(last10))]

    resp = make_response(render_template("dashboard.html",
        user       = user,
        games      = games,
        stats      = stats,
        total      = total,
        wins       = wins,
        losses     = losses,
        draws      = draws,
        win_rate   = win_rate,
        avg_acc    = avg_acc,
        badge      = badge,
        acc_trend  = acc_trend,
        acc_labels = acc_labels,
        rat_data   = rat_data,
        rat_labels = rat_labels,
    ))
    for k, v in NO_CACHE.items():
        resp.headers[k] = v
    return resp


@dashboard_bp.route("/api/stats")
@_login_required
def api_stats():
    user  = _get_user()
    games = list(games_col.find({"user_id": str(user["_id"])})
                           .sort("played_at", -1).limit(20))
    acc_list = [g.get("accuracy", 0) for g in games]
    avg_acc  = round(sum(acc_list) / len(acc_list), 1) if acc_list else 0
    stats    = user.get("stats", {})
    return jsonify(
        rating     = user.get("rating", 800),
        peak       = user.get("peak_rating", 800),
        avg_acc    = avg_acc,
        **stats,
    )
