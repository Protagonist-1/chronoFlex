"""
game_save.py  —  Rating + accuracy logic + game-save helper
Called at the end of every chess game from app.py
"""

from datetime import datetime, timezone
from bson import ObjectId
from db import users_col, games_col

# ── Rating tables ─────────────────────────────────────────────────────────────

CASUAL_RATING = {
    "easy":   {"win": +8,  "loss": -4,  "draw": 0},
    "medium": {"win": +12, "loss": -6,  "draw": 0},
    "hard":   {"win": +18, "loss": -9,  "draw": 0},
}

COMPETITIVE_RATING = {"win": +25, "loss": -15, "draw": +5}


def _calc_accuracy(strong, good, weak, blunders) -> int:
    """Weighted accuracy: strong=100%, good=75%, weak=40%, blunder=0%."""
    total = strong + good + weak + blunders
    if total == 0:
        return 0
    score = strong * 1.0 + good * 0.75 + weak * 0.4
    return max(0, min(100, round((score / total) * 100)))


def _rating_delta(mode: str, difficulty: str, result: str) -> int:
    if mode == "competitive":
        return COMPETITIVE_RATING.get(result, 0)
    table = CASUAL_RATING.get(difficulty, CASUAL_RATING["medium"])
    return table.get(result, 0)


def save_game(user_id: str, analysis: dict) -> dict:
    """
    Persist one completed game and update the user's aggregate stats.

    Parameters
    ----------
    user_id  : str   MongoDB _id of the logged-in user
    analysis : dict  The analysis payload from build_analysis_payload()
    """
    user = users_col.find_one({"_id": ObjectId(user_id)})
    if not user:
        return {}

    mode        = analysis.get("mode", "casual")
    difficulty  = analysis.get("difficulty") or "medium"
    reason      = analysis.get("reason", "checkmate")
    player_side = analysis.get("player_side", "white")

    # Determine result from the player's perspective
    if reason in ("resignation",):
        result = "loss"
    elif reason == "stalemate":
        result = "draw"
    elif reason == "draw":
        result = "draw"
    else:
        # checkmate — whoever is in checkmate lost
        # build_analysis_payload sets reason="checkmate" for the side that WON
        # the frontend tells us who won via analysis["winner"] (added below in app.py)
        winner = analysis.get("winner", "ai")  # "player" or "ai"
        if winner == "player":
            result = "win"
        else:
            result = "loss"

    accuracy     = _calc_accuracy(
        analysis.get("strong_moves", 0),
        analysis.get("good_moves",   0),
        analysis.get("weak_moves",   0),
        analysis.get("blunders",     0),
    )
    rating_before = user.get("rating", 800)
    delta         = _rating_delta(mode, difficulty, result)
    rating_after  = max(100, rating_before + delta)

    # ── Save game document ────────────────────────────────────
    game_doc = {
        "user_id":      user_id,
        "result":       result,
        "accuracy":     accuracy,
        "moves":        analysis.get("total_moves", 0),
        "mode":         mode,
        "difficulty":   difficulty if mode == "casual" else "—",
        "rating_before":rating_before,
        "rating_after": rating_after,
        "strong_moves": analysis.get("strong_moves", 0),
        "good_moves":   analysis.get("good_moves",   0),
        "weak_moves":   analysis.get("weak_moves",   0),
        "blunders":     analysis.get("blunders",     0),
        "checks_given": analysis.get("checks_given", 0),
        "played_at":    datetime.now(timezone.utc),
    }
    games_col.insert_one(game_doc)

    # ── Update user stats atomically ──────────────────────────
    inc = {
        "stats.total": 1,
        f"stats.{result}s" if result != "draw" else "stats.draws": 1,
        f"stats.{mode}": 1,
    }
    set_ops = {"rating": rating_after}
    if rating_after > user.get("peak_rating", 800):
        set_ops["peak_rating"] = rating_after

    # Win streak
    stats = user.get("stats", {})
    if result == "win":
        new_streak = stats.get("win_streak", 0) + 1
        inc["stats.win_streak"] = 1
        if new_streak > stats.get("longest_streak", 0):
            set_ops["stats.longest_streak"] = new_streak
    else:
        set_ops["stats.win_streak"] = 0

    users_col.update_one(
        {"_id": ObjectId(user_id)},
        {"$inc": inc, "$set": set_ops}
    )

    return {
        "result":        result,
        "accuracy":      accuracy,
        "rating_before": rating_before,
        "rating_after":  rating_after,
        "delta":         delta,
    }
