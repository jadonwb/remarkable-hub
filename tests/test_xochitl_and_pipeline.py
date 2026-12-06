"""Tests for xochitl scanning, OCR prompts/atomic writes, German SM-2, hype filtering, whiteboard & MCP."""

from __future__ import annotations

import datetime as dt
import json
from pathlib import Path

import httpx

from rm_hub.config import load_settings
from rm_hub.german import _extract_json, review_card, seed_starter_german_cards
from rm_hub.mcp_server import build_mcp_server
from rm_hub.newspaper import _HYPE_PATTERN, _html_to_paragraphs, build_newspaper
from rm_hub.ocr import _prompt_for_document, write_markdown_note
from rm_hub.store import NotesStore
from rm_hub.whiteboard import capture_live_frame
from rm_hub.xochitl import DocumentEntry, PageEntry, scan_xochitl


def test_scan_xochitl_handles_folders_trash_ordering_and_toc(tmp_path: Path) -> None:
    xdir = tmp_path / "xochitl"
    xdir.mkdir()

    # Active folder -> child folder -> active doc
    (xdir / "f_root.metadata").write_text(json.dumps({"type": "CollectionType", "visibleName": "Learning", "parent": ""}))
    (xdir / "f_sub.metadata").write_text(json.dumps({"type": "CollectionType", "visibleName": "German", "parent": "f_root"}))
    (xdir / "doc1.metadata").write_text(json.dumps({"type": "DocumentType", "visibleName": "German Practice", "parent": "f_sub", "lastModified": "1700000000000"}))
    (xdir / "doc1.content").write_text(
        json.dumps(
            {
                "fileType": "notebook",
                "tags": [{"name": "german"}],
                "cPages": {
                    "pages": [
                        {"id": "p_second", "idx": {"value": "bb"}},
                        {"id": "p_first", "idx": {"value": "ba"}},
                        {"id": "p_del", "idx": {"value": "bc"}, "deleted": {"value": 1}},
                    ]
                },
            }
        )
    )
    (xdir / "doc1").mkdir()
    (xdir / "doc1" / "p_first.rm").write_bytes(b"strokes-1")
    (xdir / "doc1" / "p_second.rm").write_bytes(b"strokes-2")
    (xdir / "doc1" / "toc.rm").write_bytes(b"bettertoc-ignored")

    # Trashed ancestor folder should hide descendant doc
    (xdir / "f_trash.metadata").write_text(json.dumps({"type": "CollectionType", "visibleName": "Old", "parent": "trash"}))
    (xdir / "doc_trashed.metadata").write_text(json.dumps({"type": "DocumentType", "visibleName": "Hidden", "parent": "f_trash"}))
    (xdir / "doc_trashed.content").write_text(json.dumps({"fileType": "notebook", "pages": ["p_x"]}))

    docs = scan_xochitl(xdir)
    assert len(docs) == 1
    d = docs[0]
    assert d.name == "German Practice"
    assert d.folder_path == "Learning/German"
    assert d.tags == ("german",)
    assert [p.page_uuid for p in d.pages] == ["p_first", "p_second"]
    assert all(p.rm_sha256 for p in d.annotated_pages)


def test_ocr_prompts_and_atomic_markdown_write(tmp_path: Path) -> None:
    p = PageEntry("u1", "p1", 1, tmp_path / "p1.rm", "abc123", None, None)
    de_doc = DocumentEntry("u1", "German Practice", "02 Practice", "notebook", 0, None, (), (p,))
    wb_doc = DocumentEntry("u2", "Whiteboard", "03 Study", "notebook", 0, None, (), (p,))
    pdf_p = PageEntry("u3", "p1", 1, tmp_path / "p1.rm", "abc123", 0, None)
    pdf_doc = DocumentEntry("u3", "CSAPP", "Books", "pdf", 0, tmp_path / "csapp.pdf", (), (pdf_p,))

    assert "WITHOUT silently correcting" in _prompt_for_document(de_doc, p)
    assert "Mermaid" in _prompt_for_document(wb_doc, p)
    assert "annotated PDF" in _prompt_for_document(pdf_doc, pdf_p)

    md_path = write_markdown_note(
        tmp_path / "notes",
        de_doc,
        p,
        ocr_text="Ich lese das Buch.",
        ocr_model="qwen3vl-it:4b",
        render_path=tmp_path / "render.png",
    )
    assert md_path.is_file()
    content = md_path.read_text(encoding="utf-8")
    assert "ocr_model: qwen3vl-it:4b" in content
    assert "Ich lese das Buch." in content
    assert not md_path.with_suffix(".md.tmp").exists()


def test_german_json_extraction_and_sm2_progression(tmp_path: Path) -> None:
    parsed = _extract_json('Here is the result:\n```json\n{"summary": "Good", "errors": []}\n```')
    assert parsed["summary"] == "Good"

    with NotesStore(tmp_path / "sm2.db", load_vec=False) as store:
        seed_starter_german_cards(store)
        cid = store._conn.execute("SELECT id FROM srs_cards LIMIT 1").fetchone()["id"]
        r1 = review_card(store, cid, 5)
        assert r1["interval_days"] == 1
        r2 = review_card(store, cid, 5)
        assert r2["interval_days"] == 6
        r3 = review_card(store, cid, 5)
        assert r3["interval_days"] > 6
        r_fail = review_card(store, cid, 1)
        assert r_fail["interval_days"] == 1


def test_hype_filter_html_cleanup_and_newspaper_history(tmp_path: Path) -> None:
    assert _HYPE_PATTERN.search("10x Prompt Hacks That Will Replace All Programmers")
    assert not _HYPE_PATTERN.search("Understanding Positional Embeddings in Modern LLMs")

    paras = _html_to_paragraphs("<p>Hello &mdash; world with enough text to keep cleanly.</p><script>bad()</script>")
    assert paras == ["Hello — world with enough text to keep cleanly."]

    settings = load_settings(tmp_path)
    with NotesStore(settings.db_path, load_vec=False) as store:
        store.record_newspaper_articles("2026-12-03", [("https://example.com/a", "A", "Src")])
        assert "https://example.com/a" in store.seen_article_urls()
        pdf = build_newspaper(settings, store, issue_date=dt.date(2026, 12, 4), skip_feeds=True)
        assert pdf.is_file()


def test_whiteboard_offline_and_mcp_server_builds(tmp_path: Path) -> None:
    settings = load_settings(tmp_path)
    # Use unreachable localhost port so capture returns structured ok=False cleanly
    from dataclasses import replace

    offline = replace(settings, whiteboard_url="http://127.0.0.1:1")
    res = capture_live_frame(offline, describe=False, auto_start=False, timeout_s=1.0)
    assert res["ok"] is False
    assert "Could not capture" in res["error"]

    with NotesStore(settings.db_path, load_vec=False) as store:
        server = build_mcp_server(store=store)
        assert server.name == "remarkable-hub"
