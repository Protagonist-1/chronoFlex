"""
seed_data.py  —  Run once to insert dummy game history for both users.
Usage: python seed_data.py
"""

from dotenv import load_dotenv
load_dotenv()

from db import users_col, games_col
from datetime import datetime, timezone, timedelta
from bson import ObjectId

# ── Find both users ───────────────────────────────────────
sameer = users_col.find_one({"username": "sameer4821"})
sam    = users_col.find_one({"username": "Sam2059"})

if not sameer:
    print("❌ User 'sameer4821' not found. Make sure they registered first.")
    exit()
if not sam:
    print("❌ User 'Sam2059' not found. Make sure they registered first.")
    exit()

print(f"✅ Found sameer4821 : {sameer['_id']}")
print(f"✅ Found Sam2059    : {sam['_id']}")

# ── Helper ────────────────────────────────────────────────
def days_ago(n):
    return datetime.now(timezone.utc) - timedelta(days=n)

# ═══════════════════════════════════════════════════════════
# PROFILE 1 — sameer4821
# Target: INTERMEDIATE (rating ~1050, good accuracy)
# ═══════════════════════════════════════════════════════════

sameer_games = [
    # (result, accuracy, moves, mode, difficulty, rating_before, rating_after, days_ago)
    ("loss", 48, 34, "casual",      "easy",   800,  796,  10),
    ("win",  62, 41, "casual",      "easy",   796,  804,   9),
    ("win",  70, 38, "casual",      "medium", 804,  816,   8),
    ("loss", 55, 29, "casual",      "medium", 816,  810,   7),
    ("win",  74, 44, "casual",      "hard",   810,  828,   6),
    ("win",  78, 52, "competitive", "—",      828,  853,   5),
    ("win",  81, 47, "competitive", "—",      853,  878,   4),
    ("loss", 66, 33, "competitive", "—",      878,  863,   3),
    ("win",  83, 56, "competitive", "—",      863,  888,   2),
    ("win",  85, 49, "casual",      "hard",   888,  906,   1),
]

# ═══════════════════════════════════════════════════════════
# PROFILE 2 — Sam2059
# Target: ADVANCED (rating ~1420, high accuracy)
# ═══════════════════════════════════════════════════════════

sam_games = [
    ("win",  72, 38, "casual",      "medium", 800,  812,  10),
    ("win",  79, 42, "casual",      "hard",   812,  830,   9),
    ("win",  84, 51, "competitive", "—",      830,  855,   8),
    ("loss", 70, 36, "competitive", "—",      855,  840,   7),
    ("win",  88, 48, "competitive", "—",      840,  865,   6),
    ("win",  91, 55, "competitive", "—",      865,  890,   5),
    ("win",  87, 44, "casual",      "hard",   890,  908,   4),
    ("win",  93, 60, "competitive", "—",      908,  933,   3),
    ("draw", 82, 70, "competitive", "—",      933,  938,   2),
    ("win",  95, 53, "competitive", "—",      938,  963,   1),
]

# ── Insert games + compute stats ─────────────────────────

def insert_games(user, game_list):
    uid = str(user["_id"])

    # Clear old seeded games to avoid duplicates on re-run
    games_col.delete_many({"user_id": uid, "seeded": True})

    total = wins = losses = draws = casual = competitive = 0
    win_streak = longest_streak = 0
    final_rating = peak_rating = 800

    for (result, accuracy, moves, mode, difficulty,
         r_before, r_after, ago) in game_list:

        games_col.insert_one({
            "user_id":       uid,
            "result":        result,
            "accuracy":      accuracy,
            "moves":         moves,
            "mode":          mode,
            "difficulty":    difficulty,
            "rating_before": r_before,
            "rating_after":  r_after,
            "played_at":     days_ago(ago),
            "seeded":        True,
        })

        total += 1
        if result == "win":
            wins += 1
            win_streak += 1
            if win_streak > longest_streak:
                longest_streak = win_streak
        elif result == "loss":
            losses += 1
            win_streak = 0
        else:
            draws += 1
            win_streak = 0

        if mode == "casual":
            casual += 1
        else:
            competitive += 1

        final_rating = r_after
        if r_after > peak_rating:
            peak_rating = r_after

    # Update user document
    users_col.update_one({"_id": user["_id"]}, {"$set": {
        "rating":      final_rating,
        "peak_rating": peak_rating,
        "stats": {
            "total":          total,
            "wins":           wins,
            "losses":         losses,
            "draws":          draws,
            "casual":         casual,
            "competitive":    competitive,
            "win_streak":     win_streak,
            "longest_streak": longest_streak,
        }
    }})

    print(f"✅ {user['username']}: {total} games inserted | "
          f"Rating: {final_rating} | Peak: {peak_rating} | "
          f"W{wins}/L{losses}/D{draws}")


insert_games(sameer, sameer_games)
insert_games(sam,    sam_games)

print("\n🎉 Seed complete! Refresh your dashboard.")
