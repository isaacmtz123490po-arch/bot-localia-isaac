import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional


class MemoryDatabase:
    """Gestor de base de datos SQLite local para historial, aprendizaje y estado del bot."""

    def __init__(self, db_path: str) -> None:
        self.db_path = db_path
        Path(db_path).parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_schema(self) -> None:
        with self._lock, self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS users (
                    user_id INTEGER PRIMARY KEY,
                    username TEXT,
                    first_name TEXT,
                    voice_enabled INTEGER DEFAULT 1,
                    preferences_json TEXT DEFAULT '{}',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS messages (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER NOT NULL,
                    role TEXT NOT NULL,
                    content TEXT NOT NULL,
                    input_type TEXT DEFAULT 'text',
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS learning_logs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER NOT NULL,
                    category TEXT DEFAULT 'general',
                    fact TEXT NOT NULL,
                    source TEXT DEFAULT 'auto',
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS generated_files (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER NOT NULL,
                    filename TEXT NOT NULL,
                    filepath TEXT NOT NULL,
                    size_bytes INTEGER DEFAULT 0,
                    created_at TEXT NOT NULL
                );
                """
            )

    @staticmethod
    def _now() -> str:
        return datetime.now(timezone.utc).isoformat()

    def upsert_user(
        self, user_id: int, username: Optional[str], first_name: Optional[str]
    ) -> None:
        now = self._now()
        with self._lock, self._connect() as conn:
            existing = conn.execute(
                "SELECT user_id FROM users WHERE user_id = ?", (user_id,)
            ).fetchone()
            if existing:
                conn.execute(
                    """
                    UPDATE users
                    SET username = ?, first_name = ?, updated_at = ?
                    WHERE user_id = ?
                    """,
                    (username, first_name, now, user_id),
                )
            else:
                conn.execute(
                    """
                    INSERT INTO users (user_id, username, first_name, voice_enabled, created_at, updated_at)
                    VALUES (?, ?, ?, 1, ?, ?)
                    """,
                    (user_id, username, first_name, now, now),
                )

    def set_voice_enabled(self, user_id: int, enabled: bool) -> None:
        now = self._now()
        with self._lock, self._connect() as conn:
            conn.execute(
                "UPDATE users SET voice_enabled = ?, updated_at = ? WHERE user_id = ?",
                (1 if enabled else 0, now, user_id),
            )

    def is_voice_enabled(self, user_id: int) -> bool:
        with self._lock, self._connect() as conn:
            row = conn.execute(
                "SELECT voice_enabled FROM users WHERE user_id = ?", (user_id,)
            ).fetchone()
            return bool(row["voice_enabled"]) if row else True

    def add_message(
        self, user_id: int, role: str, content: str, input_type: str = "text"
    ) -> None:
        now = self._now()
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT INTO messages (user_id, role, content, input_type, created_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (user_id, role, content, input_type, now),
            )

    def get_recent_messages(
        self, user_id: int, limit: int = 20
    ) -> List[Dict[str, str]]:
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                """
                SELECT role, content, input_type, created_at
                FROM messages
                WHERE user_id = ?
                ORDER BY id DESC
                LIMIT ?
                """,
                (user_id, limit),
            ).fetchall()
        return [dict(r) for r in reversed(rows)]

    def clear_history(self, user_id: int) -> None:
        with self._lock, self._connect() as conn:
            conn.execute("DELETE FROM messages WHERE user_id = ?", (user_id,))

    def add_learning(
        self, user_id: int, fact: str, category: str = "general", source: str = "auto"
    ) -> None:
        fact_clean = fact.strip()
        if not fact_clean:
            return
        now = self._now()
        with self._lock, self._connect() as conn:
            dup = conn.execute(
                "SELECT id FROM learning_logs WHERE user_id = ? AND fact = ?",
                (user_id, fact_clean),
            ).fetchone()
            if not dup:
                conn.execute(
                    """
                    INSERT INTO learning_logs (user_id, category, fact, source, created_at)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (user_id, category, fact_clean, source, now),
                )

    def get_learnings(self, user_id: Optional[int] = None) -> List[Dict[str, Any]]:
        with self._lock, self._connect() as conn:
            if user_id is not None:
                rows = conn.execute(
                    """
                    SELECT id, user_id, category, fact, source, created_at
                    FROM learning_logs
                    WHERE user_id = ?
                    ORDER BY id ASC
                    """,
                    (user_id,),
                ).fetchall()
            else:
                rows = conn.execute(
                    """
                    SELECT id, user_id, category, fact, source, created_at
                    FROM learning_logs
                    ORDER BY id ASC
                    """
                ).fetchall()
        return [dict(r) for r in rows]

    def log_generated_file(
        self, user_id: int, filename: str, filepath: str, size_bytes: int
    ) -> None:
        now = self._now()
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT INTO generated_files (user_id, filename, filepath, size_bytes, created_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (user_id, filename, filepath, size_bytes, now),
            )

    def export_all_tables(self) -> Dict[str, List[Dict[str, Any]]]:
        """Exporta todas las tablas para respaldo persistente en GitHub."""
        with self._lock, self._connect() as conn:
            users = [dict(r) for r in conn.execute("SELECT * FROM users ORDER BY user_id").fetchall()]
            messages = [dict(r) for r in conn.execute("SELECT * FROM messages ORDER BY id").fetchall()]
            learnings = [dict(r) for r in conn.execute("SELECT * FROM learning_logs ORDER BY id").fetchall()]
            files = [dict(r) for r in conn.execute("SELECT * FROM generated_files ORDER BY id").fetchall()]
        return {
            "exported_at": self._now(),
            "users": users,
            "messages": messages,
            "learning_logs": learnings,
            "generated_files": files,
        }

    def create_consistent_backup(self, dest_path: str) -> None:
        """Crea una copia consistente del archivo SQLite usando sqlite3.backup."""
        Path(dest_path).parent.mkdir(parents=True, exist_ok=True)
        with self._lock, self._connect() as src:
            with sqlite3.connect(dest_path) as dst:
                src.backup(dst)
