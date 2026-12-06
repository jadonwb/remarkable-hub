"""Hybrid FTS5 + sqlite-vec note store for reMarkable pages."""

from __future__ import annotations

import json
import re
import struct
import time
from pathlib import Path
from typing import Any

from .db import connect
from .embeddings import DEFAULT_EMBEDDING_DIM, DEFAULT_EMBEDDING_MODEL, Embedder, FastEmbedProvider
from .xochitl import DocumentEntry, PageEntry


def _now_ms() -> int:
    return int(time.time() * 1000)


def _pack_f32(vec: list[float]) -> bytes:
    return struct.pack(f"<{len(vec)}f", *vec)


def _fts_query(raw: str) -> str:
    tokens = re.findall(r"[\w]+", raw, flags=re.UNICODE)
    if not tokens:
        return ""
    return " OR ".join(f'"{t}"' for t in tokens)


class NotesStore:
    def __init__(
        self,
        db_path: Path | str,
        *,
        embedder: Embedder | None = None,
        load_vec: bool = True,
    ) -> None:
        self.db_path = Path(db_path).expanduser()
        self.load_vec = load_vec
        self.embedder: Embedder = embedder or FastEmbedProvider(
            model_name=DEFAULT_EMBEDDING_MODEL,
            dim=DEFAULT_EMBEDDING_DIM,
        )
        self._conn = connect(
            self.db_path,
            load_vec=load_vec,
            embedding_model=self.embedder.model_name,
            embedding_dim=self.embedder.dim,
        )

    def __enter__(self) -> "NotesStore":
        return self

    def __exit__(self, *args: object) -> None:
        self.close()

    def close(self) -> None:
        self._conn.close()

    def seen_article_urls(self) -> set[str]:
        rows = self._conn.execute("SELECT url FROM newspaper_history").fetchall()
        return {str(r["url"]) for r in rows}

    def record_newspaper_articles(self, issue_date: str, items: list[tuple[str, str, str]]) -> None:
        now = _now_ms()
        for url, title, source in items:
            if not url:
                continue
            self._conn.execute(
                "INSERT OR IGNORE INTO newspaper_history(url, title, source, issue_date, published_at) VALUES (?, ?, ?, ?, ?)",
                (url, title, source, issue_date, now),
            )
        self._conn.commit()

    def upsert_document(self, doc: DocumentEntry) -> None:
        now = _now_ms()
        self._conn.execute(
            """
            INSERT INTO documents(
                doc_uuid, name, folder_path, doc_type, tags,
                last_modified_ms, pdf_path, page_count, annotated_count, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(doc_uuid) DO UPDATE SET
                name=excluded.name,
                folder_path=excluded.folder_path,
                doc_type=excluded.doc_type,
                tags=excluded.tags,
                last_modified_ms=excluded.last_modified_ms,
                pdf_path=excluded.pdf_path,
                page_count=excluded.page_count,
                annotated_count=excluded.annotated_count,
                updated_at=excluded.updated_at
            """,
            (
                doc.doc_uuid,
                doc.name,
                doc.folder_path,
                doc.doc_type,
                json.dumps(list(doc.tags)),
                doc.last_modified_ms,
                str(doc.pdf_path) if doc.pdf_path else None,
                len(doc.pages),
                len(doc.annotated_pages),
                now,
            ),
        )
        self._conn.commit()

    def get_page_record(self, doc_uuid: str, page_uuid: str) -> dict[str, Any] | None:
        row = self._conn.execute(
            "SELECT rowid, * FROM pages WHERE id = ?",
            (f"{doc_uuid}:{page_uuid}",),
        ).fetchone()
        return dict(row) if row else None

    def upsert_page_render(
        self,
        doc: DocumentEntry,
        page: PageEntry,
        render_path: Path,
    ) -> None:
        assert page.rm_sha256 is not None
        page_id = f"{doc.doc_uuid}:{page.page_uuid}"
        now = _now_ms()
        self._conn.execute(
            """
            INSERT INTO pages(
                id, doc_uuid, page_uuid, page_number, notebook_name,
                folder_path, tags, rm_sha256, pdf_page_index, render_path, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(id) DO UPDATE SET
                page_number=excluded.page_number,
                notebook_name=excluded.notebook_name,
                folder_path=excluded.folder_path,
                tags=excluded.tags,
                rm_sha256=excluded.rm_sha256,
                pdf_page_index=excluded.pdf_page_index,
                render_path=excluded.render_path,
                updated_at=excluded.updated_at
            """,
            (
                page_id,
                doc.doc_uuid,
                page.page_uuid,
                page.page_number,
                doc.name,
                doc.folder_path,
                json.dumps(list(doc.tags)),
                page.rm_sha256,
                page.pdf_page_index,
                str(render_path),
                now,
            ),
        )
        self._conn.commit()

    def save_page_ocr(
        self,
        doc_uuid: str,
        page_uuid: str,
        *,
        rm_sha256: str,
        ocr_text: str,
        ocr_model: str,
        markdown_path: Path | None,
        embed: bool = True,
    ) -> None:
        page_id = f"{doc_uuid}:{page_uuid}"
        now = _now_ms()
        self._conn.execute(
            """
            UPDATE pages
            SET ocr_text = ?, ocr_model = ?, ocr_sha256 = ?, markdown_path = ?, updated_at = ?
            WHERE id = ?
            """,
            (
                ocr_text,
                ocr_model,
                rm_sha256,
                str(markdown_path) if markdown_path else None,
                now,
                page_id,
            ),
        )
        self._conn.commit()
        if embed and self.load_vec and ocr_text.strip():
            self.embed_page(page_id)

    def embed_page(self, page_id: str) -> bool:
        if not self.load_vec:
            return False
        row = self._conn.execute(
            "SELECT rowid, notebook_name, folder_path, ocr_text, ocr_sha256 FROM pages WHERE id = ?",
            (page_id,),
        ).fetchone()
        if not row or not row["ocr_text"].strip():
            return False

        text_to_embed = f"{row['notebook_name']} ({row['folder_path']})\n\n{row['ocr_text']}"
        vec = self.embedder.embed_document(text_to_embed)
        blob = _pack_f32(vec)
        self._conn.execute("DELETE FROM pages_vec WHERE page_rowid = ?", (row["rowid"],))
        self._conn.execute(
            "INSERT INTO pages_vec(page_rowid, embedding) VALUES (?, ?)",
            (row["rowid"], blob),
        )
        self._conn.execute(
            "UPDATE pages SET embedded_sha256 = ? WHERE id = ?",
            (row["ocr_sha256"], page_id),
        )
        self._conn.commit()
        return True

    def embed_pending(self) -> int:
        if not self.load_vec:
            return 0
        rows = self._conn.execute(
            """
            SELECT id FROM pages
            WHERE ocr_text != '' AND (embedded_sha256 = '' OR embedded_sha256 != ocr_sha256)
            """
        ).fetchall()
        count = 0
        for row in rows:
            if self.embed_page(row["id"]):
                count += 1
        return count

    def list_notebooks(
        self,
        *,
        folder: str | None = None,
        annotated_only: bool = False,
    ) -> list[dict[str, Any]]:
        clauses = []
        params: list[Any] = []
        if folder:
            clauses.append("LOWER(folder_path) LIKE LOWER(?)")
            params.append(f"%{folder}%")
        if annotated_only:
            clauses.append("annotated_count > 0")
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        rows = self._conn.execute(
            f"""
            SELECT d.*,
                   (SELECT COUNT(*) FROM pages p WHERE p.doc_uuid = d.doc_uuid AND p.ocr_text != '') AS ocr_count
            FROM documents d
            {where}
            ORDER BY d.annotated_count DESC, d.last_modified_ms DESC
            """,
            params,
        ).fetchall()
        out = []
        for r in rows:
            item = dict(r)
            item["tags"] = json.loads(item["tags"])
            out.append(item)
        return out

    def get_page(self, doc_uuid_or_prefix: str, page_number: int) -> dict[str, Any] | None:
        row = self._conn.execute(
            """
            SELECT * FROM pages
            WHERE (doc_uuid = ? OR doc_uuid LIKE ?) AND page_number = ?
            LIMIT 1
            """,
            (doc_uuid_or_prefix, f"{doc_uuid_or_prefix}%", page_number),
        ).fetchone()
        if not row:
            return None
        item = dict(row)
        item["tags"] = json.loads(item["tags"])
        return item

    def get_recent_pages(self, *, days: int = 14, limit: int = 20) -> list[dict[str, Any]]:
        cutoff = _now_ms() - (days * 86_400_000)
        rows = self._conn.execute(
            """
            SELECT doc_uuid, page_uuid, page_number, notebook_name, folder_path,
                   render_path, markdown_path, ocr_text, ocr_model, updated_at
            FROM pages
            WHERE updated_at >= ?
            ORDER BY updated_at DESC
            LIMIT ?
            """,
            (cutoff, limit),
        ).fetchall()
        return [dict(r) for r in rows]

    def search(
        self,
        query: str,
        *,
        notebook: str | None = None,
        folder: str | None = None,
        limit: int = 10,
    ) -> list[dict[str, Any]]:
        """Hybrid FTS5 BM25 + sqlite-vec cosine search combined via Reciprocal Rank Fusion."""
        rrf_k = 60.0
        scores: dict[int, float] = {}
        fetch_k = max(limit * 4, 25)

        # 1. Lexical FTS5 pass
        fts_q = _fts_query(query)
        if fts_q:
            try:
                fts_rows = self._conn.execute(
                    """
                    SELECT p.rowid AS rid, bm25(pages_fts) AS rank
                    FROM pages_fts
                    JOIN pages p ON p.rowid = pages_fts.rowid
                    WHERE pages_fts MATCH ?
                    ORDER BY rank
                    LIMIT ?
                    """,
                    (fts_q, fetch_k),
                ).fetchall()
                for idx, r in enumerate(fts_rows, start=1):
                    scores[r["rid"]] = scores.get(r["rid"], 0.0) + 1.0 / (rrf_k + idx)
            except Exception:
                pass

        # 2. Vector semantic pass
        if self.load_vec:
            vec_count = self._conn.execute("SELECT COUNT(*) FROM pages_vec").fetchone()[0]
            if vec_count > 0:
                q_blob = _pack_f32(self.embedder.embed_query(query))
                vec_rows = self._conn.execute(
                    """
                    SELECT page_rowid AS rid, distance
                    FROM pages_vec
                    WHERE embedding MATCH ? AND k = ?
                    ORDER BY distance
                    """,
                    (q_blob, min(fetch_k, vec_count)),
                ).fetchall()
                for idx, r in enumerate(vec_rows, start=1):
                    scores[r["rid"]] = scores.get(r["rid"], 0.0) + 1.0 / (rrf_k + idx)

        if not scores:
            return []

        ranked_ids = [rid for rid, _ in sorted(scores.items(), key=lambda kv: -kv[1])]
        placeholders = ",".join("?" for _ in ranked_ids)
        rows = self._conn.execute(
            f"SELECT rowid, * FROM pages WHERE rowid IN ({placeholders})",
            ranked_ids,
        ).fetchall()
        by_id = {r["rowid"]: dict(r) for r in rows}

        results: list[dict[str, Any]] = []
        for rid in ranked_ids:
            item = by_id.get(rid)
            if not item:
                continue
            if notebook and notebook.lower() not in item["notebook_name"].lower():
                continue
            if folder and folder.lower() not in item["folder_path"].lower():
                continue
            item["tags"] = json.loads(item["tags"])
            item["score"] = round(scores[rid], 6)
            item.pop("rowid", None)
            results.append(item)
            if len(results) >= limit:
                break
        return results

    def stats(self) -> dict[str, Any]:
        docs = self._conn.execute("SELECT COUNT(*) FROM documents").fetchone()[0]
        pages = self._conn.execute("SELECT COUNT(*) FROM pages").fetchone()[0]
        ocr_done = self._conn.execute("SELECT COUNT(*) FROM pages WHERE ocr_text != ''").fetchone()[0]
        vec_done = (
            self._conn.execute("SELECT COUNT(*) FROM pages_vec").fetchone()[0]
            if self.load_vec
            else 0
        )
        srs = self._conn.execute("SELECT COUNT(*) FROM srs_cards").fetchone()[0]
        return {
            "db_path": str(self.db_path),
            "documents": docs,
            "annotated_pages": pages,
            "ocr_transcribed_pages": ocr_done,
            "embedded_pages": vec_done,
            "srs_cards": srs,
            "embedding_model": self.embedder.model_name,
        }

    def seen_puzzle_ids(self) -> set[str]:
        rows = self._conn.execute("SELECT puzzle_id FROM puzzle_history").fetchall()
        return {str(r["puzzle_id"]) for r in rows}

    def record_puzzles(self, items: list[tuple[str, str, str]]) -> None:
        now = _now_ms()
        for pid, title, source in items:
            self._conn.execute(
                "INSERT OR IGNORE INTO puzzle_history(puzzle_id, title, source, delivered_at) VALUES (?, ?, ?, ?)",
                (pid, title, source, now),
            )
        self._conn.commit()
