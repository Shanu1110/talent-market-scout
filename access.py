"""Fail closed for hosted AI. Never accept identity via query strings or widgets."""
import hashlib
import os
import sqlite3
from contextlib import closing
from pathlib import Path


def owner_profile(email, environ=None):
    env = os.environ if environ is None else environ
    expected = env.get("SCOUT_OWNER_EMAIL", "").strip().casefold()
    if expected:
        if "@" not in expected or expected == "test@example.com" or not isinstance(email, str):
            return None
        if email.strip().casefold() != expected:
            return None
        return hashlib.sha256(expected.encode()).hexdigest()
    if env.get("SCOUT_LOCAL_ONLY") == "1":
        return "local"
    return None


def preference(profile, currency=None, path=None):
    """Persist only validated owner currency. Public users never touch disk."""
    if not profile:
        return None
    if currency is not None and currency not in ("USD", "INR", "EUR", "GBP", "AUD", "CAD"):
        raise ValueError("Unknown currency")
    db = path or Path.home() / ".talent-scout.db"
    with closing(sqlite3.connect(db, timeout=2)) as conn, conn:
        conn.execute("CREATE TABLE IF NOT EXISTS preferences(profile TEXT PRIMARY KEY, currency TEXT)")
        if currency:
            conn.execute("INSERT OR REPLACE INTO preferences VALUES (?, ?)", (profile, currency))
        row = conn.execute("SELECT currency FROM preferences WHERE profile=?", (profile,)).fetchone()
        return row[0] if row else None
