"""
db.py  —  MongoDB connection + collection handles
"""

import os
from dotenv import load_dotenv
from pymongo import MongoClient, ASCENDING, DESCENDING

load_dotenv()

MONGO_URI = os.environ.get("MONGO_URI", "mongodb://localhost:27017/")
DB_NAME   = os.environ.get("MONGO_DB",  "chronoflex")

_client = MongoClient(MONGO_URI)
db      = _client[DB_NAME]

users_col = db["users"]
games_col = db["games"]

# ── Indexes ───────────────────────────────────────────────────────────────────
users_col.create_index([("email",    ASCENDING)], unique=True, sparse=True)
users_col.create_index([("username", ASCENDING)], unique=True)
games_col.create_index([("user_id",  ASCENDING)])
games_col.create_index([("played_at", DESCENDING)])
