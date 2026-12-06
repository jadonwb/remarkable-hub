"""MCP server exposing searchable reMarkable handwritten notes, German SRS, and live whiteboard."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from mcp.server.mcpserver import MCPServer

from .config import load_settings
from .german import get_due_cards, get_recent_reviews
from .store import NotesStore
from .whiteboard import capture_live_frame


def _iso_date(ts_ms: int | None) -> str:
    if not ts_ms:
        return ""
    return datetime.fromtimestamp(ts_ms / 1000.0, tz=timezone.utc).strftime("%Y-%m-%d")


def build_mcp_server(db_path: Path | str | None = None, store: NotesStore | None = None) -> MCPServer:
    settings = load_settings()
    notes = store or NotesStore(db_path=db_path or settings.db_path)
    mcp = MCPServer("remarkable-hub")

    @mcp.tool()
    def search_notes(
        query: str,
        notebook: str | None = None,
        folder: str | None = None,
        limit: int = 8,
    ) -> dict[str, Any]:
        """Hybrid lexical (FTS5) + semantic (sqlite-vec) search across OCR-transcribed reMarkable pages."""
        hits = notes.search(query, notebook=notebook, folder=folder, limit=limit)
        compact = []
        for h in hits:
            snippet = h["ocr_text"][:500]
            if len(h["ocr_text"]) > 500:
                snippet += "..."
            compact.append(
                {
                    "doc_uuid": h["doc_uuid"],
                    "notebook": h["notebook_name"],
                    "folder": h["folder_path"],
                    "page_number": h["page_number"],
                    "score": h["score"],
                    "updated": _iso_date(h.get("updated_at")),
                    "render_path": h.get("render_path"),
                    "markdown_path": h.get("markdown_path"),
                    "snippet": snippet,
                }
            )
        return {"query": query, "count": len(compact), "results": compact}

    @mcp.tool()
    def list_notebooks(
        folder: str | None = None,
        annotated_only: bool = False,
    ) -> dict[str, Any]:
        """List synced reMarkable notebooks and annotated PDFs with folder paths and OCR counts."""
        docs = notes.list_notebooks(folder=folder, annotated_only=annotated_only)
        return {
            "count": len(docs),
            "notebooks": [
                {
                    "doc_uuid": d["doc_uuid"],
                    "name": d["name"],
                    "folder": d["folder_path"],
                    "type": d["doc_type"],
                    "annotated_pages": d["annotated_count"],
                    "ocr_pages": d["ocr_count"],
                    "updated": _iso_date(d.get("last_modified_ms")),
                }
                for d in docs
            ],
        }

    @mcp.tool()
    def get_notebook_page(doc_uuid: str, page_number: int) -> dict[str, Any]:
        """Return full OCR transcript, Markdown path, and rendered PNG path for one notebook page."""
        page = notes.get_page(doc_uuid, page_number)
        if not page:
            return {"error": f"Page {page_number} not found for document '{doc_uuid}'"}
        return {
            "doc_uuid": page["doc_uuid"],
            "notebook": page["notebook_name"],
            "folder": page["folder_path"],
            "page_number": page["page_number"],
            "ocr_model": page["ocr_model"],
            "updated": _iso_date(page.get("updated_at")),
            "render_path": page.get("render_path"),
            "markdown_path": page.get("markdown_path"),
            "ocr_text": page["ocr_text"],
        }

    @mcp.tool()
    def get_recent_notes(days: int = 14, limit: int = 15) -> dict[str, Any]:
        """Return recently updated annotated reMarkable pages."""
        pages = notes.get_recent_pages(days=days, limit=limit)
        return {
            "count": len(pages),
            "pages": [
                {
                    "doc_uuid": p["doc_uuid"],
                    "notebook": p["notebook_name"],
                    "folder": p["folder_path"],
                    "page_number": p["page_number"],
                    "updated": _iso_date(p.get("updated_at")),
                    "render_path": p.get("render_path"),
                    "has_ocr": bool(p.get("ocr_text")),
                    "preview": (p.get("ocr_text") or "")[:240],
                }
                for p in pages
            ],
        }

    @mcp.tool()
    def get_german_status(limit: int = 10) -> dict[str, Any]:
        """Return due German SRS flashcards and recent graded notebook feedback."""
        return {
            "due_cards": get_due_cards(notes, deck="german", limit=limit),
            "recent_reviews": get_recent_reviews(notes, limit=3),
        }

    @mcp.tool()
    def capture_live_whiteboard(describe: bool = True) -> dict[str, Any]:
        """Grab a live PNG frame from goMarkableStream on the Paper Pro (no manual sync) and summarize via VLM."""
        return capture_live_frame(settings, describe=describe)

    @mcp.tool()
    def stats() -> dict[str, Any]:
        """Return database and indexing statistics for remarkable-hub."""
        return notes.stats()

    return mcp
