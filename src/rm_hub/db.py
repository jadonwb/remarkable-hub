"""SQLite database initialization with WAL, FTS5, sqlite-vec, SRS, and newspaper history."""

from __future__ import annotations

import os
import sqlite3
import stat
from pathlib import Path

from .embeddings import DEFAULT_EMBEDDING_DIM, DEFAULT_EMBEDDING_MODEL

SCHEMA_VERSION = "2"


def ensure_private_permissions(db_path: Path) -> None:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    if db_path.exists():
        try:
            os.chmod(db_path, stat.S_IRUSR | stat.S_IWUSR)
        except OSError:
            pass


def connect(
    db_path: Path | str,
    *,
    load_vec: bool = True,
    read_only: bool = False,
    embedding_model: str = DEFAULT_EMBEDDING_MODEL,
    embedding_dim: int = DEFAULT_EMBEDDING_DIM,
) -> sqlite3.Connection:
    path = Path(db_path).expanduser()
    if read_only:
        conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=10.0)
    else:
        ensure_private_permissions(path)
        conn = sqlite3.connect(path, timeout=10.0)
        ensure_private_permissions(path)

    conn.row_factory = sqlite3.Row

    if load_vec:
        import sqlite_vec

        conn.enable_load_extension(True)
        try:
            sqlite_vec.load(conn)
        finally:
            conn.enable_load_extension(False)

    if not read_only:
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA synchronous=NORMAL")
        conn.execute("PRAGMA foreign_keys=ON")
        conn.execute("PRAGMA busy_timeout=10000")
        init_schema(
            conn,
            load_vec=load_vec,
            embedding_model=embedding_model,
            embedding_dim=embedding_dim,
        )
        ensure_private_permissions(path)
    else:
        conn.execute("PRAGMA busy_timeout=10000")

    return conn


def init_schema(
    conn: sqlite3.Connection,
    *,
    load_vec: bool = True,
    embedding_model: str = DEFAULT_EMBEDDING_MODEL,
    embedding_dim: int = DEFAULT_EMBEDDING_DIM,
) -> None:
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS meta (
            key TEXT PRIMARY KEY,
            value TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS documents (
            doc_uuid TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            folder_path TEXT NOT NULL DEFAULT '',
            doc_type TEXT NOT NULL DEFAULT 'notebook',
            tags TEXT NOT NULL DEFAULT '[]',
            last_modified_ms INTEGER NOT NULL DEFAULT 0,
            pdf_path TEXT,
            page_count INTEGER NOT NULL DEFAULT 0,
            annotated_count INTEGER NOT NULL DEFAULT 0,
            updated_at INTEGER NOT NULL
        );

        CREATE TABLE IF NOT EXISTS pages (
            id TEXT UNIQUE NOT NULL,
            doc_uuid TEXT NOT NULL REFERENCES documents(doc_uuid) ON DELETE CASCADE,
            page_uuid TEXT NOT NULL,
            page_number INTEGER NOT NULL,
            notebook_name TEXT NOT NULL,
            folder_path TEXT NOT NULL DEFAULT '',
            tags TEXT NOT NULL DEFAULT '[]',
            rm_sha256 TEXT NOT NULL,
            pdf_page_index INTEGER,
            render_path TEXT,
            markdown_path TEXT,
            ocr_text TEXT NOT NULL DEFAULT '',
            ocr_model TEXT NOT NULL DEFAULT '',
            ocr_sha256 TEXT NOT NULL DEFAULT '',
            embedded_sha256 TEXT NOT NULL DEFAULT '',
            updated_at INTEGER NOT NULL
        );

        CREATE INDEX IF NOT EXISTS idx_pages_doc_num
            ON pages(doc_uuid, page_number);
        CREATE INDEX IF NOT EXISTS idx_pages_updated
            ON pages(updated_at DESC);

        CREATE VIRTUAL TABLE IF NOT EXISTS pages_fts USING fts5(
            notebook_name,
            folder_path,
            tags,
            ocr_text,
            content='pages',
            content_rowid='rowid',
            tokenize='porter unicode61'
        );

        CREATE TRIGGER IF NOT EXISTS pages_ai AFTER INSERT ON pages BEGIN
            INSERT INTO pages_fts(rowid, notebook_name, folder_path, tags, ocr_text)
            VALUES (new.rowid, new.notebook_name, new.folder_path, new.tags, new.ocr_text);
        END;

        CREATE TRIGGER IF NOT EXISTS pages_ad AFTER DELETE ON pages BEGIN
            INSERT INTO pages_fts(pages_fts, rowid, notebook_name, folder_path, tags, ocr_text)
            VALUES ('delete', old.rowid, old.notebook_name, old.folder_path, old.tags, old.ocr_text);
        END;

        CREATE TRIGGER IF NOT EXISTS pages_au AFTER UPDATE ON pages BEGIN
            INSERT INTO pages_fts(pages_fts, rowid, notebook_name, folder_path, tags, ocr_text)
            VALUES ('delete', old.rowid, old.notebook_name, old.folder_path, old.tags, old.ocr_text);
            INSERT INTO pages_fts(rowid, notebook_name, folder_path, tags, ocr_text)
            VALUES (new.rowid, new.notebook_name, new.folder_path, new.tags, new.ocr_text);
        END;

        CREATE TABLE IF NOT EXISTS srs_cards (
            id TEXT PRIMARY KEY,
            deck TEXT NOT NULL DEFAULT 'german',
            front TEXT NOT NULL,
            back TEXT NOT NULL,
            notes TEXT NOT NULL DEFAULT '',
            source_page_id TEXT REFERENCES pages(id) ON DELETE SET NULL,
            ease_factor REAL NOT NULL DEFAULT 2.5,
            interval_days INTEGER NOT NULL DEFAULT 1,
            repetitions INTEGER NOT NULL DEFAULT 0,
            due_at INTEGER NOT NULL,
            created_at INTEGER NOT NULL,
            updated_at INTEGER NOT NULL
        );

        CREATE INDEX IF NOT EXISTS idx_srs_due ON srs_cards(deck, due_at);

        CREATE TABLE IF NOT EXISTS german_reviews (
            id TEXT PRIMARY KEY,
            page_id TEXT NOT NULL REFERENCES pages(id) ON DELETE CASCADE,
            rm_sha256 TEXT NOT NULL,
            notebook_name TEXT NOT NULL,
            page_number INTEGER NOT NULL,
            summary TEXT NOT NULL DEFAULT '',
            corrected_text TEXT NOT NULL DEFAULT '',
            errors_json TEXT NOT NULL DEFAULT '[]',
            model TEXT NOT NULL DEFAULT '',
            created_at INTEGER NOT NULL
        );

        CREATE INDEX IF NOT EXISTS idx_german_reviews_created
            ON german_reviews(created_at DESC);

        CREATE TABLE IF NOT EXISTS newspaper_history (
            url TEXT PRIMARY KEY,
            title TEXT NOT NULL,
            source TEXT NOT NULL,
            issue_date TEXT NOT NULL,
            published_at INTEGER NOT NULL
        );

        CREATE INDEX IF NOT EXISTS idx_newspaper_history_date
            ON newspaper_history(issue_date DESC);

        CREATE TABLE IF NOT EXISTS puzzle_history (
            puzzle_id TEXT PRIMARY KEY,
            title TEXT NOT NULL,
            source TEXT NOT NULL,
            delivered_at INTEGER NOT NULL
        );
        """
    )

    if load_vec:
        conn.execute(
            f"""
            CREATE VIRTUAL TABLE IF NOT EXISTS pages_vec USING vec0(
                page_rowid INTEGER PRIMARY KEY,
                embedding float[{int(embedding_dim)}] distance_metric=cosine
            )
            """
        )

    conn.execute("INSERT OR REPLACE INTO meta(key, value) VALUES ('schema_version', ?)", (SCHEMA_VERSION,))
    conn.execute("INSERT OR REPLACE INTO meta(key, value) VALUES ('embedding_model', ?)", (embedding_model,))
    conn.execute("INSERT OR REPLACE INTO meta(key, value) VALUES ('embedding_dim', ?)", (str(embedding_dim),))
    conn.commit()
