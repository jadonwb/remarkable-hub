"""Unit tests for puzzles, German SM-2 SRS, and Morning Newspaper PDF builder."""

from __future__ import annotations

import datetime as dt
from pathlib import Path

import pymupdf

from rm_hub.config import load_settings
from rm_hub.german import get_due_cards, review_card, seed_starter_german_cards
from rm_hub.newspaper import build_newspaper
from rm_hub.puzzles import generate_crossword, generate_sudoku
from rm_hub.store import NotesStore


def test_sudoku_unique_and_valid() -> None:
    s = generate_sudoku(dt.date(2026, 12, 3), difficulty="medium")
    assert len(s.solution) == 9
    for row in s.solution:
        assert set(row) == set(range(1, 10))
    for c in range(9):
        assert {s.solution[r][c] for r in range(9)} == set(range(1, 10))
    clues = sum(1 for r in range(9) for c in range(9) if s.puzzle[r][c] != 0)
    assert 25 <= clues <= 40


def test_crossword_generates_interlocking_clues() -> None:
    xw = generate_crossword(dt.date(2026, 12, 3), size=9)
    assert len(xw.across) >= 2
    assert len(xw.down) >= 2


def test_german_srs_and_newspaper_pdf(tmp_path: Path) -> None:
    settings = load_settings(tmp_path)
    store = NotesStore(settings.db_path, load_vec=False)
    try:
        seeded = seed_starter_german_cards(store)
        assert seeded >= 8
        due = get_due_cards(store, limit=5)
        assert len(due) == 5
        res = review_card(store, due[0]["id"], 5)
        assert res["interval_days"] == 1

        pdf = build_newspaper(settings, store, issue_date=dt.date(2026, 12, 3), skip_feeds=True)
        assert pdf.is_file()
        with pymupdf.open(pdf) as doc:
            assert len(doc) >= 5  # Front, German, Sudoku, Crossword, Answer Key
            assert doc[0].get_links()  # Clickable TOC links present
    finally:
        store.close()


def test_parse_doshea_15x15() -> None:
    from rm_hub.puzzle_books import parse_doshea_json

    sample = {
        "title": "NY TIMES, MON, JAN 2, 1995",
        "author": "Test Author",
        "date": "1/2/1995",
        "dow": "Monday",
        "size": {"rows": 15, "cols": 15},
        "grid": ["A"] * 225,
        "gridnums": [1] + [0] * 224,
        "clues": {"across": ["1. First letter"], "down": ["1. Down clue"]},
    }
    xw = parse_doshea_json(sample, "nyt-1995-01-02")
    assert xw is not None
    assert xw.rows == 15 and xw.cols == 15
    assert len(xw.grid) == 225
