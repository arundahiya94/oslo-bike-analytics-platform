"""A prototype login gate: two demo roles in a local SQLite file.

This is not real security. The demo passwords are public, and all data shown is public.
"""

from __future__ import annotations

import hashlib
import hmac
import os
import sqlite3
from contextlib import closing
from pathlib import Path

DEFAULT_DB = Path(__file__).resolve().parent / "users.db"
# username -> (role, demo password, environment variable that replaces it)
ACCOUNTS = {
    "admin": ("admin", "root", "DASHBOARD_ADMIN_PASSWORD"),
    "viewer": ("viewer", "viewer", "DASHBOARD_VIEWER_PASSWORD"),
}


def db_path() -> Path:
    return Path(os.getenv("DASHBOARD_USERS_DB") or DEFAULT_DB)


def _hash(password: str, salt: bytes) -> bytes:
    return hashlib.scrypt(password.encode("utf-8"), salt=salt, n=2**14, r=8, p=1)


def ensure_users(path: Path | None = None) -> None:
    """Create the user table and keep each account in step with its configured password."""
    with closing(sqlite3.connect(path or db_path())) as connection, connection:
        connection.execute(
            "create table if not exists users"
            " (username text primary key, role text not null, salt blob not null, hash blob not null)"
        )
        for username, (role, demo, variable) in ACCOUNTS.items():
            password = os.getenv(variable) or demo
            row = connection.execute(
                "select salt, hash from users where username = ?", (username,)
            ).fetchone()
            if row and hmac.compare_digest(_hash(password, row[0]), row[1]):
                continue
            salt = os.urandom(16)
            connection.execute(
                "insert or replace into users values (?, ?, ?, ?)",
                (username, role, salt, _hash(password, salt)),
            )


def verify(username: str, password: str, path: Path | None = None) -> str | None:
    """The user's role, or None if the name or password is wrong."""
    with closing(sqlite3.connect(path or db_path())) as connection:
        row = connection.execute(
            "select role, salt, hash from users where username = ?", (username,)
        ).fetchone()
    if row and hmac.compare_digest(_hash(password, row[1]), row[2]):
        return row[0]
    return None


def demo_hint() -> str:
    """The demo accounts still using their public password."""
    shown = [f"{name} / {demo}" for name, (_, demo, variable) in ACCOUNTS.items() if not os.getenv(variable)]
    return "Demo accounts: " + ", ".join(shown) if shown else ""
