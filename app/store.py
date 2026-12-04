"""Voice metadata in SQLite. Audio files live on disk under DATA_DIR/voices/<id>/."""

from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS voices (
    id          TEXT PRIMARY KEY,
    name        TEXT NOT NULL UNIQUE,
    description TEXT NOT NULL DEFAULT '',
    language    TEXT NOT NULL DEFAULT 'en',
    method      TEXT NOT NULL DEFAULT 'clone',
    ref_text    TEXT,
    ref_path    TEXT NOT NULL,
    duration_s  REAL NOT NULL,
    created_at  TEXT NOT NULL,
    design_instruction TEXT
);
"""

COLUMNS = ("id", "name", "description", "language", "method", "ref_text", "ref_path", "duration_s", "created_at",
           "design_instruction")


class DuplicateVoiceName(Exception):
    pass


class VoiceStore:
    def __init__(self, data_dir: Path):
        data_dir.mkdir(parents=True, exist_ok=True)
        self.data_dir = data_dir
        self.db_path = data_dir / "voices.db"
        with self._connect() as conn:
            conn.executescript(SCHEMA)
            # Databases created before MVP 5 lack the design_instruction column.
            cols = {row["name"] for row in conn.execute("PRAGMA table_info(voices)")}
            if "design_instruction" not in cols:
                conn.execute("ALTER TABLE voices ADD COLUMN design_instruction TEXT")

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def voice_dir(self, voice_id: str) -> Path:
        return self.data_dir / "voices" / voice_id

    def list(self) -> list[dict]:
        with self._connect() as conn:
            rows = conn.execute("SELECT * FROM voices ORDER BY created_at").fetchall()
        return [dict(r) for r in rows]

    def get(self, voice_id: str) -> dict | None:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM voices WHERE id = ?", (voice_id,)).fetchone()
        return dict(row) if row else None

    def get_by_name(self, name: str) -> dict | None:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM voices WHERE name = ?", (name,)).fetchone()
        return dict(row) if row else None

    def delete(self, voice_id: str) -> None:
        with self._connect() as conn:
            conn.execute("DELETE FROM voices WHERE id = ?", (voice_id,))

    def add(self, voice_id: str, name: str, ref_path: str, duration_s: float,
            description: str = "", ref_text: str | None = None, method: str = "clone",
            design_instruction: str | None = None) -> dict:
        created = datetime.now(timezone.utc).isoformat()
        values = (voice_id, name, description, "en", method, ref_text, ref_path, duration_s, created,
                  design_instruction)
        try:
            with self._connect() as conn:
                conn.execute(f"INSERT INTO voices ({', '.join(COLUMNS)}) VALUES ({', '.join('?' * len(COLUMNS))})",
                             values)
        except sqlite3.IntegrityError as e:
            raise DuplicateVoiceName(name) from e
        return dict(zip(COLUMNS, values))
