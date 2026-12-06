"""Unit tests for NotesStore hybrid search (FTS5 + sqlite-vec) and incremental tracking."""

from __future__ import annotations

from pathlib import Path

from rm_hub.store import NotesStore
from rm_hub.xochitl import DocumentEntry, PageEntry


class DummyEmbedder:
    model_name = "dummy-4d"
    dim = 4

    def _vec(self, text: str) -> list[float]:
        t = text.lower()
        return [
            1.0 if "german" in t or "buch" in t else 0.1,
            1.0 if "chord" in t or "harmony" in t else 0.1,
            1.0 if "cache" in t or "memory" in t else 0.1,
            0.5,
        ]

    def embed_document(self, text: str) -> list[float]:
        return self._vec(text)

    def embed_query(self, text: str) -> list[float]:
        return self._vec(text)


def test_hybrid_search_and_incremental_updates(tmp_path: Path) -> None:
    db = tmp_path / "test.db"
    store = NotesStore(db, embedder=DummyEmbedder())
    try:
        doc1 = DocumentEntry(
            doc_uuid="11111111-1111-1111-1111-111111111111",
            name="German Practice",
            folder_path="Learning",
            doc_type="notebook",
            last_modified_ms=1700000000000,
            pdf_path=None,
            tags=("german",),
            pages=(
                PageEntry(
                    doc_uuid="11111111-1111-1111-1111-111111111111",
                    page_uuid="aaaa",
                    page_number=1,
                    rm_path=tmp_path / "a.rm",
                    rm_sha256="sha-1",
                    pdf_page_index=None,
                    template="Lined",
                ),
            ),
        )
        doc2 = DocumentEntry(
            doc_uuid="22222222-2222-2222-2222-222222222222",
            name="Music Theory",
            folder_path="Music",
            doc_type="notebook",
            last_modified_ms=1700000001000,
            pdf_path=None,
            tags=("music",),
            pages=(
                PageEntry(
                    doc_uuid="22222222-2222-2222-2222-222222222222",
                    page_uuid="bbbb",
                    page_number=1,
                    rm_path=tmp_path / "b.rm",
                    rm_sha256="sha-2",
                    pdf_page_index=None,
                    template="Staff",
                ),
            ),
        )
        store.upsert_document(doc1)
        store.upsert_document(doc2)
        store.upsert_page_render(doc1, doc1.pages[0], tmp_path / "p1.png")
        store.upsert_page_render(doc2, doc2.pages[0], tmp_path / "p2.png")

        store.save_page_ocr(
            doc1.doc_uuid,
            "aaaa",
            rm_sha256="sha-1",
            ocr_text="Ich lese das Buch jeden Morgen mit Kaffee.",
            ocr_model="test-vlm",
            markdown_path=tmp_path / "p1.md",
        )
        store.save_page_ocr(
            doc2.doc_uuid,
            "bbbb",
            rm_sha256="sha-2",
            ocr_text="Dominant seventh chord resolves to tonic harmony in C major.",
            ocr_model="test-vlm",
            markdown_path=tmp_path / "p2.md",
        )

        hits = store.search("das Buch")
        assert hits
        assert hits[0]["notebook_name"] == "German Practice"

        music_hits = store.search("harmony resolution", folder="Music")
        assert len(music_hits) == 1
        assert music_hits[0]["notebook_name"] == "Music Theory"

        st = store.stats()
        assert st["documents"] == 2
        assert st["annotated_pages"] == 2
        assert st["ocr_transcribed_pages"] == 2
        assert st["embedded_pages"] == 2
    finally:
        store.close()
