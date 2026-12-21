"""SQLite database initialization, connection pooling, and CRUD helpers."""

from __future__ import annotations

import json
import sqlite3
import threading
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

SCHEMA_SQL = """
PRAGMA journal_mode = WAL;
PRAGMA foreign_keys = ON;
PRAGMA synchronous = NORMAL;

CREATE TABLE IF NOT EXISTS cards (
    id TEXT PRIMARY KEY,
    content_hash TEXT NOT NULL,
    input_kind TEXT NOT NULL,
    card_type TEXT NOT NULL DEFAULT 'spark',
    ai_status TEXT NOT NULL DEFAULT 'raw',
    title TEXT NOT NULL DEFAULT '',
    raw_text TEXT NOT NULL DEFAULT '',
    user_note TEXT NOT NULL DEFAULT '',
    ocr_text TEXT NOT NULL DEFAULT '',
    highlight_text TEXT NOT NULL DEFAULT '',
    cleaned_text TEXT NOT NULL DEFAULT '',
    source_book TEXT NOT NULL DEFAULT '',
    image_path TEXT NOT NULL DEFAULT '',
    md_path TEXT NOT NULL DEFAULT '',
    user_pinned_meta INTEGER NOT NULL DEFAULT 0,
    deleted_at TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_cards_status ON cards(ai_status);
CREATE INDEX IF NOT EXISTS idx_cards_hash ON cards(content_hash);
CREATE INDEX IF NOT EXISTS idx_cards_book ON cards(source_book);
CREATE INDEX IF NOT EXISTS idx_cards_created ON cards(created_at DESC);

CREATE VIRTUAL TABLE IF NOT EXISTS cards_fts USING fts5(
    card_id UNINDEXED,
    title,
    user_note,
    highlight_text,
    cleaned_text,
    source_book,
    tokenize='trigram'
);

CREATE TABLE IF NOT EXISTS card_embeddings (
    card_id TEXT PRIMARY KEY REFERENCES cards(id) ON DELETE CASCADE,
    model_name TEXT NOT NULL,
    dim INTEGER NOT NULL,
    vector BLOB NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS tags (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT UNIQUE NOT NULL,
    aliases_json TEXT NOT NULL DEFAULT '[]',
    usage_count INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS card_tags (
    card_id TEXT NOT NULL REFERENCES cards(id) ON DELETE CASCADE,
    tag_id INTEGER NOT NULL REFERENCES tags(id) ON DELETE CASCADE,
    PRIMARY KEY (card_id, tag_id)
);

CREATE TABLE IF NOT EXISTS topics (
    slug TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    summary TEXT NOT NULL DEFAULT '',
    md_path TEXT NOT NULL,
    dirty INTEGER NOT NULL DEFAULT 0,
    new_cards_since_synth INTEGER NOT NULL DEFAULT 0,
    card_count INTEGER NOT NULL DEFAULT 0,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS topic_cards (
    topic_slug TEXT NOT NULL REFERENCES topics(slug) ON DELETE CASCADE,
    card_id TEXT NOT NULL REFERENCES cards(id) ON DELETE CASCADE,
    relevance REAL NOT NULL DEFAULT 0.0,
    is_pinned INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (topic_slug, card_id)
);

CREATE TABLE IF NOT EXISTS card_links (
    src_card_id TEXT NOT NULL REFERENCES cards(id) ON DELETE CASCADE,
    dst_card_id TEXT NOT NULL REFERENCES cards(id) ON DELETE CASCADE,
    relation TEXT NOT NULL DEFAULT 'similar',
    reason TEXT NOT NULL DEFAULT '',
    score REAL NOT NULL DEFAULT 0.0,
    PRIMARY KEY (src_card_id, dst_card_id)
);

CREATE TABLE IF NOT EXISTS jobs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    job_type TEXT NOT NULL,
    target_id TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending',
    attempts INTEGER NOT NULL DEFAULT 0,
    next_run_at TEXT NOT NULL,
    last_error TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_jobs_poll ON jobs(status, next_run_at);
CREATE INDEX IF NOT EXISTS idx_jobs_target ON jobs(job_type, target_id, status);

CREATE TABLE IF NOT EXISTS notes (
    id TEXT PRIMARY KEY,
    parent_id TEXT NOT NULL DEFAULT '',
    title TEXT NOT NULL DEFAULT '未命名笔记',
    icon TEXT NOT NULL DEFAULT '📝',
    content_md TEXT NOT NULL DEFAULT '',
    sort_order INTEGER NOT NULL DEFAULT 100,
    is_pinned INTEGER NOT NULL DEFAULT 0,
    md_path TEXT NOT NULL DEFAULT '',
    source TEXT NOT NULL DEFAULT 'local',
    external_id TEXT NOT NULL DEFAULT '',
    external_updated_at TEXT NOT NULL DEFAULT '',
    deleted_at TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_notes_parent ON notes(parent_id);
CREATE INDEX IF NOT EXISTS idx_notes_deleted ON notes(deleted_at);
CREATE INDEX IF NOT EXISTS idx_notes_updated ON notes(updated_at DESC);
"""


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


class Database:
    """Thread-safe SQLite wrapper for single-file Local-First storage."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path
        self._lock = threading.RLock()
        self.init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), timeout=30.0, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        return conn

    def init_db(self) -> None:
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        with self._lock:
            conn = self._connect()
            try:
                conn.executescript(SCHEMA_SQL)
                # Lightweight migration for existing databases missing deleted_at
                cols = {r["name"] for r in conn.execute("PRAGMA table_info(cards)").fetchall()}
                if "deleted_at" not in cols:
                    conn.execute("ALTER TABLE cards ADD COLUMN deleted_at TEXT NOT NULL DEFAULT ''")
                conn.execute("CREATE INDEX IF NOT EXISTS idx_cards_deleted ON cards(deleted_at)")

                note_cols = {r["name"] for r in conn.execute("PRAGMA table_info(notes)").fetchall()}
                if "source" not in note_cols:
                    conn.execute("ALTER TABLE notes ADD COLUMN source TEXT NOT NULL DEFAULT 'local'")
                if "external_id" not in note_cols:
                    conn.execute("ALTER TABLE notes ADD COLUMN external_id TEXT NOT NULL DEFAULT ''")
                if "external_updated_at" not in note_cols:
                    conn.execute("ALTER TABLE notes ADD COLUMN external_updated_at TEXT NOT NULL DEFAULT ''")
                conn.execute("CREATE INDEX IF NOT EXISTS idx_notes_external ON notes(external_id)")
                conn.commit()
            finally:
                conn.close()

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        with self._lock:
            conn = self._connect()
            try:
                yield conn
                conn.commit()
            except Exception:
                conn.rollback()
                raise
            finally:
                conn.close()

    @contextmanager
    def read(self) -> Iterator[sqlite3.Connection]:
        conn = self._connect()
        try:
            yield conn
        finally:
            conn.close()

    def sync_card_fts(self, conn: sqlite3.Connection, card_id: str) -> None:
        row = conn.execute(
            """
            SELECT id, title, user_note, highlight_text, cleaned_text, raw_text, ocr_text, source_book, deleted_at
            FROM cards WHERE id = ?
            """,
            (card_id,),
        ).fetchone()
        conn.execute("DELETE FROM cards_fts WHERE card_id = ?", (card_id,))
        if row is None or (row["deleted_at"] or ""):
            return
        body = row["cleaned_text"] or row["raw_text"] or row["ocr_text"] or ""
        conn.execute(
            """
            INSERT INTO cards_fts (card_id, title, user_note, highlight_text, cleaned_text, source_book)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                row["id"],
                row["title"] or "",
                row["user_note"] or "",
                row["highlight_text"] or "",
                body,
                row["source_book"] or "",
            ),
        )

    def enqueue_job(
        self,
        conn: sqlite3.Connection,
        job_type: str,
        target_id: str,
        next_run_at: str | None = None,
    ) -> int:
        existing = conn.execute(
            """
            SELECT id FROM jobs
            WHERE job_type = ? AND target_id = ? AND status IN ('pending', 'running', 'deferred')
            """,
            (job_type, target_id),
        ).fetchone()
        if existing:
            return int(existing["id"])
        now = utc_now_iso()
        cur = conn.execute(
            """
            INSERT INTO jobs (job_type, target_id, status, attempts, next_run_at, last_error, created_at)
            VALUES (?, ?, 'pending', 0, ?, '', ?)
            """,
            (job_type, target_id, next_run_at or now, now),
        )
        return int(cur.lastrowid)

    def set_card_tags(self, conn: sqlite3.Connection, card_id: str, tag_names: list[str]) -> list[str]:
        cleaned: list[str] = []
        seen: set[str] = set()
        for raw_name in tag_names:
            name = raw_name.strip().lstrip("#")
            if not name or name.lower() in seen:
                continue
            seen.add(name.lower())
            cleaned.append(name[:32])

        conn.execute("DELETE FROM card_tags WHERE card_id = ?", (card_id,))
        for name in cleaned:
            # Resolve alias if exists
            row = conn.execute("SELECT id, name FROM tags WHERE LOWER(name) = LOWER(?)", (name,)).fetchone()
            if row is None:
                # Check aliases
                alias_rows = conn.execute("SELECT id, name, aliases_json FROM tags").fetchall()
                for ar in alias_rows:
                    try:
                        aliases = json.loads(ar["aliases_json"] or "[]")
                    except Exception:
                        aliases = []
                    if any(a.lower() == name.lower() for a in aliases):
                        row = ar
                        break
            if row is None:
                cur = conn.execute("INSERT INTO tags (name, aliases_json, usage_count) VALUES (?, '[]', 0)", (name,))
                tag_id = int(cur.lastrowid)
            else:
                tag_id = int(row["id"])
            conn.execute(
                "INSERT OR IGNORE INTO card_tags (card_id, tag_id) VALUES (?, ?)",
                (card_id, tag_id),
            )

        # Refresh tag usage counts
        conn.execute(
            """
            UPDATE tags
            SET usage_count = (SELECT COUNT(*) FROM card_tags WHERE card_tags.tag_id = tags.id)
            """
        )
        return cleaned

    def get_card_tags(self, conn: sqlite3.Connection, card_id: str) -> list[str]:
        rows = conn.execute(
            """
            SELECT t.name FROM tags t
            JOIN card_tags ct ON ct.tag_id = t.id
            WHERE ct.card_id = ?
            ORDER BY t.usage_count DESC, t.name ASC
            """,
            (card_id,),
        ).fetchall()
        return [r["name"] for r in rows]

    def get_card_topics(self, conn: sqlite3.Connection, card_id: str) -> list[str]:
        rows = conn.execute(
            """
            SELECT topic_slug FROM topic_cards
            WHERE card_id = ?
            ORDER BY is_pinned DESC, relevance DESC
            """,
            (card_id,),
        ).fetchall()
        return [r["topic_slug"] for r in rows]

    def get_card_links(self, conn: sqlite3.Connection, card_id: str) -> list[dict[str, Any]]:
        rows = conn.execute(
            """
            SELECT l.dst_card_id AS target_card_id, c.title AS target_title, l.relation, l.reason, l.score
            FROM card_links l
            LEFT JOIN cards c ON c.id = l.dst_card_id
            WHERE l.src_card_id = ?
            ORDER BY l.score DESC
            """,
            (card_id,),
        ).fetchall()
        return [dict(r) for r in rows]

    def get_top_tags(self, conn: sqlite3.Connection, limit: int = 40) -> list[str]:
        rows = conn.execute(
            "SELECT name FROM tags WHERE usage_count > 0 ORDER BY usage_count DESC, name ASC LIMIT ?",
            (limit,),
        ).fetchall()
        return [r["name"] for r in rows]
