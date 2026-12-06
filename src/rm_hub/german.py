"""German handwriting grading and SM-2 spaced-repetition flashcard loop."""

from __future__ import annotations

import hashlib
import json
import re
import time
from typing import Any

import httpx

from .config import Settings
from .ocr import resolve_inference_endpoint
from .store import NotesStore


def _now_ms() -> int:
    return int(time.time() * 1000)


def _extract_json(raw: str) -> dict[str, Any]:
    text = raw.strip()
    m = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, flags=re.DOTALL)
    if m:
        text = m.group(1)
    else:
        start = text.find("{")
        end = text.rfind("}")
        if start != -1 and end != -1 and end > start:
            text = text[start : end + 1]
    return json.loads(text)


def grade_german_text(
    ocr_text: str,
    settings: Settings,
    *,
    model: str | None = None,
    timeout_s: float = 120.0,
) -> tuple[dict[str, Any], str]:
    """Grade handwritten German sentences and extract structured errors + flashcards."""
    resolved = resolve_inference_endpoint(settings, model_override=model)
    if not resolved:
        raise RuntimeError(f"No LLM available at {settings.ocr_base_url} or {settings.ocr_fallback_url}")
    base_url, resolved_model = resolved

    prompt = (
        "You are a concise, strict German tutor grading a learner's handwritten German notebook page.\n"
        "Analyze the German text below. Focus on noun gender (der/die/das), case endings "
        "(Nominativ/Akkusativ/Dativ/Genitiv), verb conjugation, word order (V2 / subordinate verb-final), "
        "and spelling. Ignore pure English headings/metadata.\n\n"
        "Return ONLY valid JSON matching this exact schema:\n"
        "{\n"
        '  "summary": "1-2 sentence overall assessment",\n'
        '  "corrected_text": "Clean corrected German version of the sentences",\n'
        '  "errors": [\n'
        '    {"type": "gender|case|verb|word_order|spelling", "written": "...", "corrected": "...", "explanation": "brief rule"}\n'
        "  ],\n"
        '  "flashcards": [\n'
        '    {"front": "English prompt or fill-in-the-blank German", "back": "Correct German with article (der/die/das)", "notes": "short grammar tip"}\n'
        "  ]\n"
        "}\n\n"
        f"Learner text:\n{ocr_text}"
    )

    r = httpx.post(
        f"{base_url}/chat/completions",
        headers={
            "Authorization": f"Bearer {settings.ocr_api_key}",
            "Content-Type": "application/json",
        },
        json={
            "model": resolved_model,
            "temperature": 0.1,
            "messages": [{"role": "user", "content": prompt}],
        },
        timeout=timeout_s,
    )
    r.raise_for_status()
    raw = str(r.json()["choices"][0]["message"]["content"])
    parsed = _extract_json(raw)
    return parsed, resolved_model


def grade_pending_german_pages(
    settings: Settings,
    store: NotesStore,
    *,
    notebook_filter: str = "german",
    model: str | None = None,
    force: bool = False,
) -> list[dict[str, Any]]:
    """Grade all OCR-transcribed German notebook pages that haven't been graded at their current hash."""
    rows = store._conn.execute(
        """
        SELECT p.id, p.doc_uuid, p.page_number, p.notebook_name, p.rm_sha256, p.ocr_text
        FROM pages p
        WHERE p.ocr_text != ''
          AND (LOWER(p.notebook_name) LIKE ? OR LOWER(p.folder_path) LIKE ? OR LOWER(p.tags) LIKE ?)
        ORDER BY p.updated_at DESC
        """,
        (f"%{notebook_filter.lower()}%", f"%{notebook_filter.lower()}%", f"%{notebook_filter.lower()}%"),
    ).fetchall()

    results: list[dict[str, Any]] = []
    for row in rows:
        existing = store._conn.execute(
            "SELECT id, rm_sha256 FROM german_reviews WHERE page_id = ? ORDER BY created_at DESC LIMIT 1",
            (row["id"],),
        ).fetchone()
        if not force and existing and existing["rm_sha256"] == row["rm_sha256"]:
            continue

        graded, used_model = grade_german_text(row["ocr_text"], settings, model=model)
        now = _now_ms()
        rev_id = hashlib.sha256(f"{row['id']}:{row['rm_sha256']}".encode()).hexdigest()[:16]

        store._conn.execute(
            """
            INSERT OR REPLACE INTO german_reviews(
                id, page_id, rm_sha256, notebook_name, page_number,
                summary, corrected_text, errors_json, model, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                rev_id,
                row["id"],
                row["rm_sha256"],
                row["notebook_name"],
                row["page_number"],
                str(graded.get("summary") or ""),
                str(graded.get("corrected_text") or ""),
                json.dumps(graded.get("errors") or [], ensure_ascii=False),
                used_model,
                now,
            ),
        )

        added_cards = 0
        for card in graded.get("flashcards") or []:
            front = str(card.get("front") or "").strip()
            back = str(card.get("back") or "").strip()
            notes = str(card.get("notes") or "").strip()
            if not front or not back:
                continue
            cid = hashlib.sha256(f"german:{front.lower()}:{back.lower()}".encode()).hexdigest()[:16]
            store._conn.execute(
                """
                INSERT OR IGNORE INTO srs_cards(
                    id, deck, front, back, notes, source_page_id,
                    ease_factor, interval_days, repetitions, due_at, created_at, updated_at
                ) VALUES (?, 'german', ?, ?, ?, ?, 2.5, 1, 0, ?, ?, ?)
                """,
                (cid, front, back, notes, row["id"], now, now, now),
            )
            added_cards += 1

        store._conn.commit()
        results.append(
            {
                "review_id": rev_id,
                "notebook": row["notebook_name"],
                "page_number": row["page_number"],
                "model": used_model,
                "errors": len(graded.get("errors") or []),
                "flashcards_added": added_cards,
                "summary": graded.get("summary", ""),
            }
        )
    return results


def seed_starter_german_cards(store: NotesStore) -> int:
    """Seed a small starter A1/A2 German SRS deck if srs_cards is empty (useful for initial newspapers)."""
    count = store._conn.execute("SELECT COUNT(*) FROM srs_cards WHERE deck = 'german'").fetchone()[0]
    if count > 0:
        return 0
    now = _now_ms()
    starters = [
        ("the book (article + noun)", "das Buch (pl. die Bücher)", "Neutrum — green ink"),
        ("the table (article + noun)", "der Tisch (pl. die Tische)", "Maskulin — blue ink"),
        ("the time (article + noun)", "die Zeit (pl. die Zeiten)", "Feminin — red ink"),
        ("the decision (article + noun)", "die Entscheidung (-ung = always die)", "All -ung nouns are feminine"),
        ("I put the book on the table (motion)", "Ich lege das Buch auf den Tisch.", "Wechselpräposition + Wohin? -> Akkusativ (den)"),
        ("The book is lying on the table (static)", "Das Buch liegt auf dem Tisch.", "Wechselpräposition + Wo? -> Dativ (dem)"),
        ("with the friend (Dativ)", "mit dem Freund", "mit ALWAYS takes Dativ"),
        ("for the dog (Akkusativ)", "für den Hund", "für ALWAYS takes Akkusativ (DOGFU)"),
        ("Today I am reading a book. (V2 order)", "Heute lese ich ein Buch.", "Conjugated verb stays in position 2"),
        ("...because I am learning German.", "...weil ich Deutsch lerne.", "weil sends conjugated verb to the end"),
    ]
    for front, back, notes in starters:
        cid = hashlib.sha256(f"german:{front.lower()}:{back.lower()}".encode()).hexdigest()[:16]
        store._conn.execute(
            """
            INSERT OR IGNORE INTO srs_cards(
                id, deck, front, back, notes, source_page_id,
                ease_factor, interval_days, repetitions, due_at, created_at, updated_at
            ) VALUES (?, 'german', ?, ?, ?, NULL, 2.5, 1, 0, ?, ?, ?)
            """,
            (cid, front, back, notes, now, now, now),
        )
    store._conn.commit()
    return len(starters)


def get_due_cards(store: NotesStore, *, deck: str = "german", limit: int = 8) -> list[dict[str, Any]]:
    now = _now_ms()
    rows = store._conn.execute(
        """
        SELECT * FROM srs_cards
        WHERE deck = ? AND due_at <= ?
        ORDER BY due_at ASC
        LIMIT ?
        """,
        (deck, now, limit),
    ).fetchall()
    return [dict(r) for r in rows]


def review_card(store: NotesStore, card_id: str, quality: int) -> dict[str, Any]:
    """Apply SM-2 spaced repetition update (quality 0..5)."""
    q = max(0, min(5, int(quality)))
    row = store._conn.execute("SELECT * FROM srs_cards WHERE id = ? OR id LIKE ? LIMIT 1", (card_id, f"{card_id}%")).fetchone()
    if not row:
        raise ValueError(f"Card not found: {card_id}")

    ef = float(row["ease_factor"])
    reps = int(row["repetitions"])
    interval = int(row["interval_days"])

    if q < 3:
        reps = 0
        interval = 1
    else:
        if reps == 0:
            interval = 1
        elif reps == 1:
            interval = 6
        else:
            interval = round(interval * ef)
        reps += 1

    ef = max(1.3, ef + (0.1 - (5 - q) * (0.08 + (5 - q) * 0.02)))
    now = _now_ms()
    due = now + interval * 86_400_000

    store._conn.execute(
        """
        UPDATE srs_cards
        SET ease_factor = ?, interval_days = ?, repetitions = ?, due_at = ?, updated_at = ?
        WHERE id = ?
        """,
        (ef, interval, reps, due, now, row["id"]),
    )
    store._conn.commit()
    return {"id": row["id"], "front": row["front"], "interval_days": interval, "ease_factor": round(ef, 2)}


def get_recent_reviews(store: NotesStore, *, limit: int = 3) -> list[dict[str, Any]]:
    rows = store._conn.execute(
        "SELECT * FROM german_reviews ORDER BY created_at DESC LIMIT ?",
        (limit,),
    ).fetchall()
    out = []
    for r in rows:
        item = dict(r)
        item["errors"] = json.loads(item["errors_json"])
        out.append(item)
    return out
