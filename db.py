"""
database.py
-----------
All SQLite work for NoteNest lives here, separate from the routes in app.py.

Every query uses parameter placeholders (?) so user input never becomes SQL.
"""

import os
import sqlite3
from contextlib import contextmanager
from datetime import datetime

# The database file sits next to this file: flask_app/notenest.db
DB_PATH = os.environ.get(
    "NOTENEST_DB",
    os.path.join(os.path.dirname(os.path.abspath(__file__)), "notenest.db"),
)

CATEGORIES = ["Personal", "Work", "Ideas", "Study", "Health", "Finance"]


@contextmanager
def get_db():
    """Give each request its own connection and always close it afterwards."""
    connection = sqlite3.connect(DB_PATH, timeout=5)
    connection.row_factory = sqlite3.Row

    connection.execute("PRAGMA foreign_keys = ON")
    try:
        yield connection
        connection.commit()
    finally:
        connection.close()


def now_string():
    """Timestamps are stored as simple 'YYYY-MM-DD HH:MM:SS' text."""
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def init_db():
    """Create the tables if they do not exist yet."""
    with get_db() as db:
        db.executescript(
            """
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                email TEXT NOT NULL UNIQUE,
                password TEXT NOT NULL,
                created_at TEXT NOT NULL
            );


            CREATE TABLE IF NOT EXISTS notes (
                id          INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id     INTEGER REFERENCES users(id) ON DELETE CASCADE,
                title       TEXT NOT NULL,
                content     TEXT NOT NULL,
                category    TEXT NOT NULL DEFAULT 'Personal',
                tags        TEXT NOT NULL DEFAULT '',
                is_pinned   INTEGER NOT NULL DEFAULT 0,
                created_at  TEXT NOT NULL,
                updated_at  TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS settings (
                id               INTEGER PRIMARY KEY CHECK (id = 1),
                display_name     TEXT NOT NULL DEFAULT 'Alex',
                default_category TEXT NOT NULL DEFAULT 'Personal'
            );
            """
        )

        # Add user_id to existing databases if missing
        columns = db.execute("PRAGMA table_info(notes)").fetchall()

        if not any(column["name"] == "user_id" for column in columns):
            db.execute(
                "ALTER TABLE notes ADD COLUMN user_id INTEGER REFERENCES users(id)"
            )

        db.execute(
            "INSERT OR IGNORE INTO settings (id, display_name, default_category) VALUES (1, ?, ?)",
            ("Alex", "Personal"),
        )


# ---------------------------------------------------------------- reading


def list_notes(query="", category="", pinned=False, sort="newest", user_id=None):
    sql = "SELECT * FROM notes WHERE user_id = ?"
    params = [user_id]

    if query:
        sql += " AND (title LIKE ? OR content LIKE ? OR tags LIKE ?)"
        search = f"%{query}%"
        params.extend([search, search, search])

    if category and category != "All":
        sql += " AND category = ?"
        params.append(category)

    if pinned:
        sql += " AND is_pinned = 1"

    if sort == "oldest":
        sql += " ORDER BY created_at ASC, id ASC"
    elif sort == "updated":
        sql += " ORDER BY updated_at DESC, id DESC"
    else:
        sql += " ORDER BY created_at DESC, id DESC"

    with get_db() as db:
        return db.execute(sql, params).fetchall()


def get_note(note_id, user_id):
    with get_db() as db:
        return db.execute(
            "SELECT * FROM notes WHERE id = ? AND user_id = ?",
            (note_id, user_id),
        ).fetchone()


def get_stats(user_id):
    with get_db() as db:
        row = db.execute(
            """
            SELECT
                COUNT(*) AS total,
                COALESCE(SUM(is_pinned), 0) AS pinned
            FROM notes
            WHERE user_id = ?
            """,
            (user_id,),
        ).fetchone()

    return {"total": row["total"], "pinned": row["pinned"]}



def get_category_counts(user_id):
    with get_db() as db:
        rows = db.execute(
            """
            SELECT category, COUNT(*) AS count
            FROM notes
            WHERE user_id = ?
            GROUP BY category
            """,
            (user_id,),
        ).fetchall()

    counts = {row["category"]: row["count"] for row in rows}

    return [
        {"name": name, "count": counts.get(name, 0)}
        for name in CATEGORIES
    ]

def get_settings():
    """The single settings row that stores the workspace preferences."""
    with get_db() as db:
        row = db.execute("SELECT * FROM settings WHERE id = 1").fetchone()

    if row is None:
        return {"display_name": "Alex", "default_category": "Personal"}
    return row


# ---------------------------------------------------------------- writing


def create_note(title, content, category, tags, is_pinned, user_id):
    timestamp = now_string()

    with get_db() as db:
        cursor = db.execute(
            """
            INSERT INTO notes
            (user_id, title, content, category, tags, is_pinned,
             created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                user_id, title, content, category, tags,
                is_pinned, timestamp, timestamp
            ),
        )
        return cursor.lastrowid
    

def update_note(note_id, title, content, category, tags, is_pinned, user_id):
    with get_db() as db:
        cursor = db.execute(
            """
            UPDATE notes
            SET title = ?, content = ?, category = ?,
                tags = ?, is_pinned = ?, updated_at = ?
            WHERE id = ? AND user_id = ?
            """,
            (
                title, content, category, tags,
                is_pinned, now_string(), note_id, user_id
            ),
        )
        return cursor.rowcount > 0


def delete_note(note_id, user_id):
    with get_db() as db:
        cursor = db.execute(
            "DELETE FROM notes WHERE id = ? AND user_id = ?",
            (note_id, user_id),
        )
        return cursor.rowcount > 0
    

def toggle_pin(note_id, user_id):
    with get_db() as db:
        db.execute(
            """
            UPDATE notes
            SET is_pinned = CASE
                WHEN is_pinned = 1 THEN 0 ELSE 1
            END,
            updated_at = ?
            WHERE id = ? AND user_id = ?
            """,
            (now_string(), note_id, user_id),
        )

        row = db.execute(
            "SELECT is_pinned FROM notes WHERE id = ? AND user_id = ?",
            (note_id, user_id),
        ).fetchone()

    return None if row is None else bool(row["is_pinned"])


def save_settings(display_name, default_category):
    with get_db() as db:
        db.execute(
            "UPDATE settings SET display_name = ?, default_category = ? WHERE id = 1",
            (display_name, default_category),
        )


# ---------------------------------------------------------------- authentication

def create_user(name, email, password_hash):
    with get_db() as db:
        cursor = db.execute(
            """
            INSERT INTO users (name, email, password, created_at)
            VALUES (?, ?, ?, ?)
            """,
            (name, email, password_hash, now_string()),
        )
        return cursor.lastrowid


def get_user_by_email(email):
    with get_db() as db:
        return db.execute(
            "SELECT * FROM users WHERE email = ?",
            (email,),
        ).fetchone()


def get_user_by_id(user_id):
    with get_db() as db:
        return db.execute(
            "SELECT * FROM users WHERE id = ?",
            (user_id,),
        ).fetchone()


def claim_unassigned_notes(user_id):
    """Assign old notes to the first registered user."""
    with get_db() as db:
        db.execute(
            "UPDATE notes SET user_id = ? WHERE user_id IS NULL",
            (user_id,),
        )