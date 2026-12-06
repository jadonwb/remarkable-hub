#!/usr/bin/env python3
"""Generate crisp vector PDF templates & hyperlinked workbooks for reMarkable Paper Pro (3:4 = 540x720 pt)."""

from __future__ import annotations

import math
from pathlib import Path
import pymupdf

W, H = 540.0, 720.0  # Exact 3:4 aspect ratio matching 1620x2160 Paper Pro

# E-ink friendly colors (0..1 RGB)
BLACK = (0.10, 0.10, 0.10)
DARK_GRAY = (0.30, 0.30, 0.30)
MID_GRAY = (0.58, 0.58, 0.58)
LIGHT_GRAY = (0.82, 0.82, 0.82)
FAINT_GRAY = (0.91, 0.91, 0.91)
BLUE = (0.15, 0.35, 0.72)
RED = (0.72, 0.16, 0.16)
GREEN = (0.13, 0.50, 0.24)
YELLOW_BG = (0.98, 0.94, 0.72)
BLUE_BG = (0.89, 0.93, 0.99)
RED_BG = (0.99, 0.90, 0.90)
GREEN_BG = (0.89, 0.97, 0.91)
SEYES_MAJOR = (0.45, 0.52, 0.72)
SEYES_MINOR = (0.77, 0.82, 0.92)
SEYES_MARGIN = (0.78, 0.38, 0.38)


def _new_doc() -> pymupdf.Document:
    return pymupdf.open()


def _add_page(doc: pymupdf.Document) -> pymupdf.Page:
    return doc.new_page(width=W, height=H)


_PENDING_LINKS: list[tuple[int, pymupdf.Rect, int]] = []


def _add_index_link(page: pymupdf.Page, rect: pymupdf.Rect, target_page: int) -> None:
    _PENDING_LINKS.append((page.number, rect, target_page))


def _flush_links(doc: pymupdf.Document) -> None:
    for pno, rect, target_page in _PENDING_LINKS:
        doc[pno].insert_link({"kind": pymupdf.LINK_GOTO, "from": rect, "page": target_page})
    _PENDING_LINKS.clear()


def _header(page: pymupdf.Page, title: str, right_text: str = "", back_to_index: bool = False) -> None:
    page.insert_text((36, 32), title, fontsize=12, fontname="hebo", color=BLACK)
    if right_text:
        tw = pymupdf.get_text_length(right_text, fontname="helv", fontsize=9)
        page.insert_text((W - 36 - tw, 32), right_text, fontsize=9, fontname="helv", color=DARK_GRAY)
    if back_to_index:
        btn = pymupdf.Rect(W - 96, 18, W - 36, 36)
        page.draw_rect(btn, color=MID_GRAY, fill=FAINT_GRAY, width=0.6)
        page.insert_textbox(btn, "Index", fontsize=8.5, fontname="hebo", color=BLACK, align=1)
        _add_index_link(page, btn, 0)
    page.draw_line((36, 40), (W - 36, 40), color=DARK_GRAY, width=0.8)


# 1. Seyes French Ruled (Handwriting)
def make_seyes(out: Path, pages: int = 24) -> None:
    doc = _new_doc()
    mm = 72.0 / 25.4  # points per mm (~2.835 pt)
    step = 2.0 * mm   # 2mm minor spacing
    major = 8.0 * mm  # 8mm major spacing
    margin_x = 36 + 18 * mm
    top_y = 66.0
    bot_y = H - 30.0

    for i in range(pages):
        p = _add_page(doc)
        _header(p, "Seyes Practice", f"Page {i + 1} / {pages}   Date: ____________")
        # Vertical 8mm grid
        x = margin_x
        while x <= W - 24:
            p.draw_line((x, top_y), (x, bot_y), color=SEYES_MINOR, width=0.4)
            x += major
        # Horizontal 2mm minor + 8mm major lines
        y = top_y
        idx = 0
        while y <= bot_y:
            is_major = (idx % 4 == 0)
            p.draw_line(
                (24, y),
                (W - 24, y),
                color=SEYES_MAJOR if is_major else SEYES_MINOR,
                width=0.85 if is_major else 0.35,
            )
            y += step
            idx += 1
        # Red left margin line
        p.draw_line((margin_x, top_y), (margin_x, bot_y), color=SEYES_MARGIN, width=1.1)

    out.parent.mkdir(parents=True, exist_ok=True)
    _flush_links(doc)
    doc.save(out, deflate=True)
    doc.close()


# 2. Italic Handwriting & Copywork Practice
def make_italic_practice(out: Path, pages: int = 16) -> None:
    doc = _new_doc()
    for i in range(pages):
        p = _add_page(doc)
        _header(p, "Italic Handwriting & Copywork", f"Page {i + 1} / {pages}   Date: ____________")
        p.insert_text(
            (36, 55),
            "Warmup Drills (consistent 7-deg slant, uniform x-height band)  |  Lower half: 10-min Copywork",
            fontsize=8,
            fontname="helv",
            color=DARK_GRAY,
        )
        # 7 italic practice bands in upper half
        y = 74.0
        for row in range(11):
            asc = y
            xtop = y + 12.0
            base = y + 24.0
            desc = y + 36.0
            # Light shade inside x-height band
            p.draw_rect(pymupdf.Rect(36, xtop, W - 36, base), color=None, fill=(0.95, 0.96, 0.98))
            p.draw_line((36, asc), (W - 36, asc), color=LIGHT_GRAY, width=0.4, dashes="[2 2]")
            p.draw_line((36, xtop), (W - 36, xtop), color=SEYES_MAJOR, width=0.6)
            p.draw_line((36, base), (W - 36, base), color=DARK_GRAY, width=0.85)
            p.draw_line((36, desc), (W - 36, desc), color=LIGHT_GRAY, width=0.4, dashes="[2 2]")
            # 7-degree slant guides every 24 pt
            dx = 36.0 * math.tan(math.radians(7.0))
            sx = 44.0
            while sx < W - 40:
                p.draw_line((sx + dx, asc), (sx, desc), color=FAINT_GRAY, width=0.4)
                sx += 24.0
            y += 54.0
            if row == 4:
                p.insert_text((36, y - 6), "Copywork Passage (Source: _____________________________________________)", fontsize=8.5, fontname="hebo", color=DARK_GRAY)
                y += 10.0

    out.parent.mkdir(parents=True, exist_ok=True)
    _flush_links(doc)
    doc.save(out, deflate=True)
    doc.close()


# 3. Words & Spelling Log (Hyperlinked 50 pages)
def make_words_spelling(out: Path, entry_pages: int = 48) -> None:
    doc = _new_doc()
    # Index page
    idx_p = _add_page(doc)
    _header(idx_p, "Words, Spelling & Vocabulary Log — Index", f"{entry_pages} pages")
    idx_p.insert_text(
        (36, 58),
        "Capture triggers: >2s spelling pause, unfamiliar word in reading, or passive word to activate.",
        fontsize=8.5,
        fontname="helv",
        color=DARK_GRAY,
    )
    cols = 3
    per_col = math.ceil(entry_pages / cols)
    col_w = (W - 72 - 24) / cols
    for n in range(entry_pages):
        c = n // per_col
        r = n % per_col
        x = 36 + c * (col_w + 12)
        y = 78 + r * 36
        if y + 28 > H - 24:
            continue
        box = pymupdf.Rect(x, y, x + col_w, y + 26)
        idx_p.draw_rect(box, color=LIGHT_GRAY, fill=FAINT_GRAY, width=0.5)
        idx_p.insert_text((x + 6, y + 16), f"p.{n + 1:02d}  ________________", fontsize=8.5, fontname="helv", color=BLACK)
        _add_index_link(idx_p, box, n + 1)

    for n in range(1, entry_pages + 1):
        p = _add_page(doc)
        _header(p, f"Words & Spelling — Page {n:02d}", back_to_index=True)
        slot_h = 156.0
        for s in range(4):
            y0 = 52 + s * (slot_h + 8)
            rect = pymupdf.Rect(36, y0, W - 36, y0 + slot_h)
            p.draw_rect(rect, color=MID_GRAY, width=0.7)
            # Top word bar
            p.draw_rect(pymupdf.Rect(36, y0, W - 36, y0 + 26), color=MID_GRAY, fill=FAINT_GRAY, width=0.5)
            p.insert_text((44, y0 + 17), "Word / Syllables:", fontsize=8.5, fontname="hebo", color=DARK_GRAY)
            p.insert_text((310, y0 + 17), "Source / Tag:", fontsize=8.5, fontname="helv", color=DARK_GRAY)
            # Definition lines
            p.insert_text((44, y0 + 42), "Own-words meaning:", fontsize=8, fontname="hebo", color=DARK_GRAY)
            p.draw_line((44, y0 + 58), (W - 44, y0 + 58), color=LIGHT_GRAY, width=0.5)
            p.draw_line((44, y0 + 76), (W - 44, y0 + 76), color=LIGHT_GRAY, width=0.5)
            # Sentence
            p.insert_text((44, y0 + 92), "Original sentence:", fontsize=8, fontname="hebo", color=DARK_GRAY)
            p.draw_line((44, y0 + 108), (W - 44, y0 + 108), color=LIGHT_GRAY, width=0.5)
            p.draw_line((44, y0 + 124), (W - 44, y0 + 124), color=LIGHT_GRAY, width=0.5)
            # 5x spelling drill line
            p.insert_text((44, y0 + 144), "5x Spelling drill:", fontsize=8, fontname="hebo", color=RED)
            p.draw_line((122, y0 + 147), (W - 44, y0 + 147), color=SEYES_MARGIN, width=0.6)

    out.parent.mkdir(parents=True, exist_ok=True)
    _flush_links(doc)
    doc.save(out, deflate=True)
    doc.close()


# 4. Feynman Blank-Page Recap Workbook (Hyperlinked 40 pages)
def make_feynman_workbook(out: Path, recap_pages: int = 36) -> None:
    doc = _new_doc()
    idx_p = _add_page(doc)
    _header(idx_p, "Feynman Blank-Page Recaps — Index", f"{recap_pages} pages")
    idx_p.insert_text(
        (36, 58),
        "1) Close source -> explain & diagram in black/blue   2) Reopen -> audit gaps in RED   3) Re-test Day 3 & Day 14",
        fontsize=8,
        fontname="helv",
        color=DARK_GRAY,
    )
    cols = 2
    per_col = math.ceil(recap_pages / cols)
    col_w = (W - 72 - 14) / cols
    for n in range(recap_pages):
        c = n // per_col
        r = n % per_col
        x = 36 + c * (col_w + 14)
        y = 78 + r * 33
        if y + 26 > H - 20:
            continue
        box = pymupdf.Rect(x, y, x + col_w, y + 24)
        idx_p.draw_rect(box, color=LIGHT_GRAY, fill=FAINT_GRAY, width=0.5)
        idx_p.insert_text((x + 6, y + 15), f"#{n + 1:02d}  ____________________________", fontsize=8.5, fontname="helv", color=BLACK)
        _add_index_link(idx_p, box, n + 1)

    for n in range(1, recap_pages + 1):
        p = _add_page(doc)
        _header(p, f"Feynman Recap #{n:02d}", back_to_index=True)
        # Meta box
        p.insert_text((36, 58), "Concept / Chapter:", fontsize=8.5, fontname="hebo", color=DARK_GRAY)
        p.draw_line((126, 60), (W - 36, 60), color=MID_GRAY, width=0.6)
        p.insert_text((36, 76), "Source:", fontsize=8.5, fontname="hebo", color=DARK_GRAY)
        p.draw_line((76, 78), (315, 78), color=MID_GRAY, width=0.6)
        p.insert_text((325, 76), "Date: _________   [ ] D+3   [ ] D+14", fontsize=8.5, fontname="helv", color=DARK_GRAY)

        # Dot-grid explanation canvas
        grid_rect = pymupdf.Rect(36, 88, W - 36, 558)
        p.draw_rect(grid_rect, color=LIGHT_GRAY, width=0.6)
        gx = 50.0
        while gx < W - 44:
            gy = 102.0
            while gy < 550:
                p.draw_circle((gx, gy), 0.6, color=MID_GRAY, fill=MID_GRAY)
                gy += 16.0
            gx += 16.0

        # Red-ink gap audit box
        audit = pymupdf.Rect(36, 568, W - 36, H - 28)
        p.draw_rect(audit, color=RED, fill=RED_BG, width=0.8)
        p.insert_text((44, 582), "Red-Ink Audit — Gaps, Misconceptions & Missing Derivations:", fontsize=8.5, fontname="hebo", color=RED)
        for ly in range(602, int(H - 36), 20):
            p.draw_line((44, ly), (W - 44, ly), color=(0.88, 0.72, 0.72), width=0.5)

    out.parent.mkdir(parents=True, exist_ok=True)
    _flush_links(doc)
    doc.save(out, deflate=True)
    doc.close()


# Helper: draw a 5-line musical staff
def _draw_staff(page: pymupdf.Page, x0: float, x1: float, y_top: float, line_gap: float = 5.5) -> float:
    for i in range(5):
        y = y_top + i * line_gap
        page.draw_line((x0, y), (x1, y), color=BLACK, width=0.65)
    return y_top + 4 * line_gap


# 5. Grand Staff 10-Stave Sheet Music Paper
def make_grand_staff(out: Path, pages: int = 24) -> None:
    doc = _new_doc()
    for i in range(pages):
        p = _add_page(doc)
        if i == 0:
            p.insert_text((36, 36), "Title: ______________________________________", fontsize=11, fontname="hebo", color=BLACK)
            p.insert_text((36, 54), "Composer / Key / Tempo: ____________________________________________", fontsize=8.5, fontname="helv", color=DARK_GRAY)
            start_y = 78.0
            systems = 5
        else:
            _header(p, "Grand Staff", f"Page {i + 1}")
            start_y = 64.0
            systems = 5

        sys_spacing = (H - start_y - 34) / systems
        for s in range(systems):
            y0 = start_y + s * sys_spacing
            top_bot = _draw_staff(p, 42, W - 36, y0, line_gap=5.2)
            bot_top = top_bot + 26.0
            bot_bot = _draw_staff(p, 42, W - 36, bot_top, line_gap=5.2)
            # Connect grand staff on left & right
            p.draw_line((42, y0), (42, bot_bot), color=BLACK, width=1.4)
            p.draw_line((38, y0), (38, bot_bot), color=BLACK, width=0.6)
            p.draw_line((W - 36, y0), (W - 36, bot_bot), color=BLACK, width=0.8)

    out.parent.mkdir(parents=True, exist_ok=True)
    _flush_links(doc)
    doc.save(out, deflate=True)
    doc.close()


# 6. Ear-Training & Music Transcription Log (Hyperlinked 40 pages)
def make_ear_training_log(out: Path, session_pages: int = 36) -> None:
    doc = _new_doc()
    idx_p = _add_page(doc)
    _header(idx_p, "Music — Ear-Training & Transcription Log", f"{session_pages} sessions")
    idx_p.insert_text(
        (36, 58),
        "Pass 1: Rhythm above staff | Pass 2: Bass/Roots | Pass 3: Melody & Chords | Pass 4: Verify in RED",
        fontsize=8,
        fontname="helv",
        color=DARK_GRAY,
    )
    cols = 2
    per_col = math.ceil(session_pages / cols)
    col_w = (W - 72 - 14) / cols
    for n in range(session_pages):
        c = n // per_col
        r = n % per_col
        x = 36 + c * (col_w + 14)
        y = 78 + r * 33
        if y + 26 > H - 20:
            continue
        box = pymupdf.Rect(x, y, x + col_w, y + 24)
        idx_p.draw_rect(box, color=LIGHT_GRAY, fill=FAINT_GRAY, width=0.5)
        idx_p.insert_text((x + 6, y + 15), f"S{n + 1:02d}  ____________________________", fontsize=8.5, fontname="helv", color=BLACK)
        _add_index_link(idx_p, box, n + 1)

    for n in range(1, session_pages + 1):
        p = _add_page(doc)
        _header(p, f"Ear-Training Session #{n:02d}", back_to_index=True)
        p.insert_text((36, 57), "Piece / Artist: ____________________________________   Date: ___________", fontsize=8.5, fontname="helv", color=BLACK)
        p.insert_text((36, 73), "Key (guess -> actual): _______________   BPM: ______   Time: _____   Loop: ______", fontsize=8.5, fontname="helv", color=DARK_GRAY)

        # Section A: 10-slot interval/chord drill table
        p.insert_text((36, 94), "A. Interval / Chord Quality Warmup (10 reps — mark misses in RED)", fontsize=8.5, fontname="hebo", color=BLUE)
        ty = 100.0
        row_h = 18.0
        for col in range(2):
            cx = 36 + col * 240
            p.draw_rect(pymupdf.Rect(cx, ty, cx + 228, ty + row_h), color=MID_GRAY, fill=FAINT_GRAY, width=0.5)
            p.insert_text((cx + 5, ty + 12), "#   Guess        Actual       Note", fontsize=7.5, fontname="hebo", color=DARK_GRAY)
            for r in range(5):
                ry = ty + (r + 1) * row_h
                p.draw_rect(pymupdf.Rect(cx, ry, cx + 228, ry + row_h), color=LIGHT_GRAY, width=0.5)
                p.insert_text((cx + 5, ry + 12), f"{col * 5 + r + 1:02d}", fontsize=8, fontname="helv", color=DARK_GRAY)

        # Section B: Transcription Staves (4 wide systems with rhythm + chord space)
        p.insert_text((36, 224), "B. 4- to 8-Bar Phrase Transcription (Blue=Tonic, Yellow=Predom, Red=Dom, Green=NCT)", fontsize=8.5, fontname="hebo", color=BLUE)
        for s in range(4):
            sy = 252 + s * 92
            p.draw_line((42, sy - 12), (W - 36, sy - 12), color=LIGHT_GRAY, width=0.4, dashes="[3 3]")  # rhythm guide
            bot = _draw_staff(p, 42, W - 36, sy, line_gap=5.5)
            p.draw_line((42, sy), (42, bot), color=BLACK, width=1.1)
            p.draw_line((W - 36, sy), (W - 36, bot), color=BLACK, width=0.8)
            p.draw_line((42, bot + 20), (W - 36, bot + 20), color=FAINT_GRAY, width=0.5)  # Roman numerals line

        # Takeaways box
        p.draw_rect(pymupdf.Rect(36, 616, W - 36, H - 26), color=MID_GRAY, width=0.7)
        p.insert_text((44, 630), "Verification Notes (why did any note/chord fool my ear?):", fontsize=8, fontname="hebo", color=DARK_GRAY)
        for ly in (648, 666, 684):
            p.draw_line((44, ly), (W - 44, ly), color=LIGHT_GRAY, width=0.5)

    out.parent.mkdir(parents=True, exist_ok=True)
    _flush_links(doc)
    doc.save(out, deflate=True)
    doc.close()


# 7. Lead Sheet & Chord Paper
def make_lead_sheet(out: Path, pages: int = 24) -> None:
    doc = _new_doc()
    for i in range(pages):
        p = _add_page(doc)
        _header(p, "Lead Sheet / Harmony Sketch", f"Page {i + 1}   Key: _____   Tempo: _____")
        for s in range(8):
            sy = 72 + s * 78
            bot = _draw_staff(p, 38, W - 36, sy, line_gap=5.2)
            p.draw_line((38, sy), (38, bot), color=BLACK, width=1.0)
            p.draw_line((W - 36, sy), (W - 36, bot), color=BLACK, width=0.8)
            # Subtle measure ticks (4 bars per line)
            for m in range(1, 4):
                mx = 38 + m * (W - 74) / 4.0
                p.draw_line((mx, sy), (mx, bot), color=LIGHT_GRAY, width=0.45)

    out.parent.mkdir(parents=True, exist_ok=True)
    _flush_links(doc)
    doc.save(out, deflate=True)
    doc.close()


# 8. Circle of Fifths & Music Theory Reference (2-page Color Paper Pro Sheet)
def make_circle_of_fifths(out: Path) -> None:
    doc = _new_doc()

    # Page 1: Vector Circle of Fifths
    p1 = _add_page(doc)
    _header(p1, "Circle of Fifths & Key Signatures", "reMarkable Paper Pro Reference")

    cx, cy = W / 2.0, 295.0
    r_outer, r_mid, r_inner = 188.0, 128.0, 74.0
    p1.draw_circle((cx, cy), r_outer, color=BLACK, fill=(0.98, 0.98, 0.99), width=1.2)
    p1.draw_circle((cx, cy), r_mid, color=BLUE, fill=BLUE_BG, width=0.9)
    p1.draw_circle((cx, cy), r_inner, color=DARK_GRAY, fill=(1, 1, 1), width=0.8)

    majors = [
        ("C", "0"), ("G", "1#"), ("D", "2#"), ("A", "3#"),
        ("E", "4#"), ("B / Cb", "5# / 7b"), ("F# / Gb", "6# / 6b"), ("Db / C#", "5b / 7#"),
        ("Ab", "4b"), ("Eb", "3b"), ("Bb", "2b"), ("F", "1b"),
    ]
    minors = ["a", "e", "b", "f#", "c#", "g#", "eb / d#", "bb", "f", "c", "g", "d"]

    for i in range(12):
        ang_div = math.radians(-90 + i * 30 - 15)
        p1.draw_line(
            (cx + r_inner * math.cos(ang_div), cy + r_inner * math.sin(ang_div)),
            (cx + r_outer * math.cos(ang_div), cy + r_outer * math.sin(ang_div)),
            color=MID_GRAY,
            width=0.6,
        )
        ang = math.radians(-90 + i * 30)
        mx = cx + 158 * math.cos(ang)
        my = cy + 158 * math.sin(ang)
        maj, sig = majors[i]
        tw = pymupdf.get_text_length(maj, fontname="hebo", fontsize=12)
        p1.insert_text((mx - tw / 2, my + 2), maj, fontsize=12, fontname="hebo", color=BLACK)
        sw = pymupdf.get_text_length(sig, fontname="helv", fontsize=8)
        p1.insert_text((mx - sw / 2, my + 13), sig, fontsize=8, fontname="helv", color=RED if "#" in sig else BLUE)

        ix = cx + 101 * math.cos(ang)
        iy = cy + 101 * math.sin(ang)
        mn = minors[i]
        mw = pymupdf.get_text_length(mn, fontname="hebo", fontsize=10)
        p1.insert_text((ix - mw / 2, iy + 4), mn, fontsize=10, fontname="hebo", color=BLUE)

    p1.insert_textbox(
        pymupdf.Rect(cx - 60, cy - 26, cx + 60, cy + 28),
        "Clockwise: +5th (#)\nCounter: +4th (b)\nOuter: Major\nInner: rel. minor",
        fontsize=7.5,
        fontname="helv",
        color=DARK_GRAY,
        align=1,
    )

    # Bottom quick boxes
    boxes = [
        ("Order of Sharps (#)", "F - C - G - D - A - E - B\nLast sharp + half step = Major tonic", RED_BG, RED),
        ("Order of Flats (b)", "B - E - A - D - G - C - F\nSecond-to-last flat = Major tonic", BLUE_BG, BLUE),
        ("Paper Pro Harmony Color Key", "Blue: Tonic (I, vi, iii)   Yellow: Predom (IV, ii)\nRed: Dominant (V, vii°)   Green: NCT / Modulation", GREEN_BG, GREEN),
    ]
    by = 512.0
    for title, body, fill_c, border_c in boxes:
        r = pymupdf.Rect(36, by, W - 36, by + 56)
        p1.draw_rect(r, color=border_c, fill=fill_c, width=0.8)
        p1.insert_text((46, by + 16), title, fontsize=9.5, fontname="hebo", color=border_c)
        p1.insert_textbox(pymupdf.Rect(46, by + 22, W - 46, by + 52), body, fontsize=8.5, fontname="helv", color=BLACK)
        by += 64.0

    # Page 2: Diatonic Chords, Modes & Cadences
    p2 = _add_page(doc)
    _header(p2, "Diatonic Harmony, Church Modes & Cadences", "Page 2 / 2")

    # Diatonic table
    p2.insert_text((36, 60), "Diatonic Triads & Seventh Chords", fontsize=10.5, fontname="hebo", color=BLUE)
    rows = [
        ("Scale Degree", "1", "2", "3", "4", "5", "6", "7"),
        ("Major Triad", "I", "ii", "iii", "IV", "V", "vi", "vii°"),
        ("Major 7th", "Imaj7", "ii7", "iii7", "IVmaj7", "V7", "vi7", "viiø7"),
        ("Nat. Minor", "i", "ii°", "III", "iv", "v", "VI", "VII"),
        ("Harm. Minor", "i", "ii°", "III+", "iv", "V (V7)", "VI", "vii°7"),
        ("Function", "Tonic", "Predom", "Tonic", "Predom", "Dom", "Tonic", "Dom"),
    ]
    col_ws = [96, 53, 53, 53, 53, 53, 53, 54]
    ty = 70.0
    for ri, row in enumerate(rows):
        x = 36.0
        for ci, val in enumerate(row):
            fill = FAINT_GRAY if ri == 0 or ci == 0 else None
            if ri == 5 and ci > 0:
                fill = BLUE_BG if val == "Tonic" else (YELLOW_BG if val == "Predom" else RED_BG)
            p2.draw_rect(pymupdf.Rect(x, ty, x + col_ws[ci], ty + 22), color=MID_GRAY, fill=fill, width=0.5)
            p2.insert_text((x + 5, ty + 14), val, fontsize=8, fontname="hebo" if ri == 0 or ci == 0 else "helv", color=BLACK)
            x += col_ws[ci]
        ty += 22.0

    # 7 Modes table (brightest -> darkest)
    p2.insert_text((36, 224), "The 7 Church Modes (Ordered Brightest -> Darkest)", fontsize=10.5, fontname="hebo", color=BLUE)
    modes = [
        ("Mode", "Relative to Major", "Formula", "Color / Characteristic Note"),
        ("Lydian", "4th degree (F in C)", "1 2 3 #4 5 6 7", "Raised #4 — bright, floating"),
        ("Ionian", "1st degree (C in C)", "1 2 3 4 5 6 7", "Standard Major scale"),
        ("Mixolydian", "5th degree (G in C)", "1 2 3 4 5 6 b7", "Lowered b7 — dominant/bluesy major"),
        ("Dorian", "2nd degree (D in C)", "1 2 b3 4 5 6 b7", "Minor with natural 6 — jazz/folk minor"),
        ("Aeolian", "6th degree (A in C)", "1 2 b3 4 5 b6 b7", "Natural minor scale"),
        ("Phrygian", "3rd degree (E in C)", "1 b2 b3 4 5 b6 b7", "Lowered b2 — Spanish / dark tension"),
        ("Locrian", "7th degree (B in C)", "1 b2 b3 4 b5 b6 b7", "Diminished b5 — unstable tonic"),
    ]
    m_ws = [78, 114, 108, 168]
    my = 234.0
    for ri, row in enumerate(modes):
        x = 36.0
        for ci, val in enumerate(row):
            fill = FAINT_GRAY if ri == 0 else None
            p2.draw_rect(pymupdf.Rect(x, my, x + m_ws[ci], my + 22), color=MID_GRAY, fill=fill, width=0.5)
            p2.insert_text((x + 5, my + 14), val, fontsize=8, fontname="hebo" if ri == 0 or ci == 0 else "helv", color=BLACK)
            x += m_ws[ci]
        my += 22.0

    # Cadences & Intervals summary
    p2.insert_text((36, 434), "Standard Cadences", fontsize=10.5, fontname="hebo", color=RED)
    cads = [
        ("PAC (Perfect Authentic)", "V -> I (both root pos., melody ends on 1) — strongest closure"),
        ("IAC (Imperfect Authentic)", "V -> I (inverted or melody ends on 3/5) — softer closure"),
        ("HC (Half Cadence)", "any -> V — open-ended pause / question mark"),
        ("DC (Deceptive Cadence)", "V -> vi (or VI in minor) — surprise extension"),
        ("PC (Plagal Cadence)", "IV -> I — 'Amen' cadence"),
    ]
    cy2 = 446.0
    for name, desc in cads:
        p2.insert_text((40, cy2 + 12), f"{name}:", fontsize=8.5, fontname="hebo", color=BLACK)
        p2.insert_text((178, cy2 + 12), desc, fontsize=8.5, fontname="helv", color=DARK_GRAY)
        cy2 += 20.0

    p2.insert_text((36, 566), "Interval Semitones Quick Reference", fontsize=10.5, fontname="hebo", color=GREEN)
    ints = "0:P1  |  1:m2  |  2:M2  |  3:m3  |  4:M3  |  5:P4  |  6:TT (A4/d5)\n7:P5  |  8:m6  |  9:M6  |  10:m7 |  11:M7 |  12:P8 (Octave)"
    p2.draw_rect(pymupdf.Rect(36, 574, W - 36, 616), color=GREEN, fill=GREEN_BG, width=0.7)
    p2.insert_textbox(pymupdf.Rect(46, 582, W - 46, 612), ints, fontsize=8.5, fontname="cour", color=BLACK)

    out.parent.mkdir(parents=True, exist_ok=True)
    _flush_links(doc)
    doc.save(out, deflate=True)
    doc.close()


# 9. German Daily Output Journal (Hyperlinked 60 pages with Paper Pro color legend)
def make_german_journal(out: Path, entry_pages: int = 56) -> None:
    doc = _new_doc()
    idx_p = _add_page(doc)
    _header(idx_p, "German Practice — Daily Output Journal", f"{entry_pages} pages")
    # Color legend bar
    leg = pymupdf.Rect(36, 48, W - 36, 68)
    idx_p.draw_rect(leg, color=MID_GRAY, fill=FAINT_GRAY, width=0.6)
    idx_p.insert_text((46, 61), "Color Key:", fontsize=8.5, fontname="hebo", color=BLACK)
    idx_p.insert_text((104, 61), "der = BLUE", fontsize=8.5, fontname="hebo", color=BLUE)
    idx_p.insert_text((176, 61), "die = RED", fontsize=8.5, fontname="hebo", color=RED)
    idx_p.insert_text((244, 61), "das = GREEN", fontsize=8.5, fontname="hebo", color=GREEN)
    idx_p.insert_text((328, 61), "mark guesses with '?' for hub-host grading", fontsize=8, fontname="helv", color=DARK_GRAY)

    cols = 4
    per_col = math.ceil(entry_pages / cols)
    col_w = (W - 72 - 24) / cols
    for n in range(entry_pages):
        c = n // per_col
        r = n % per_col
        x = 36 + c * (col_w + 8)
        y = 82 + r * 42
        if y + 32 > H - 20:
            continue
        box = pymupdf.Rect(x, y, x + col_w, y + 32)
        idx_p.draw_rect(box, color=LIGHT_GRAY, fill=FAINT_GRAY, width=0.5)
        idx_p.insert_text((x + 5, y + 14), f"Day {n + 1:02d}", fontsize=8.5, fontname="hebo", color=BLACK)
        idx_p.insert_text((x + 5, y + 26), "___________", fontsize=7.5, fontname="helv", color=DARK_GRAY)
        _add_index_link(idx_p, box, n + 1)

    for n in range(1, entry_pages + 1):
        p = _add_page(doc)
        _header(p, f"German Practice — Entry #{n:02d}", back_to_index=True)
        # Compact color legend + date/topic
        p.insert_text((36, 56), "Date: ____________   Topic / Prompt: ___________________________________", fontsize=8.5, fontname="helv", color=BLACK)
        p.insert_text((36, 70), "der", fontsize=8, fontname="hebo", color=BLUE)
        p.insert_text((56, 70), "|", fontsize=8, fontname="helv", color=MID_GRAY)
        p.insert_text((64, 70), "die", fontsize=8, fontname="hebo", color=RED)
        p.insert_text((82, 70), "|", fontsize=8, fontname="helv", color=MID_GRAY)
        p.insert_text((90, 70), "das", fontsize=8, fontname="hebo", color=GREEN)
        p.insert_text((116, 70), "|   Write 5-10 sentences; put '?' above uncertain genders/cases.", fontsize=8, fontname="helv", color=DARK_GRAY)

        # Wide writing lines on left, review/vocab margin on right
        split_x = 396.0
        p.draw_line((split_x, 80), (split_x, H - 30), color=MID_GRAY, width=0.7)
        p.insert_text((split_x + 8, 92), "Vocab / Corrections", fontsize=8, fontname="hebo", color=DARK_GRAY)
        y = 104.0
        while y < H - 32:
            p.draw_line((36, y), (split_x - 8, y), color=LIGHT_GRAY, width=0.6)
            p.draw_line((split_x + 8, y), (W - 36, y), color=FAINT_GRAY, width=0.5)
            y += 28.0

    out.parent.mkdir(parents=True, exist_ok=True)
    _flush_links(doc)
    doc.save(out, deflate=True)
    doc.close()


# 10. German Articles, Cases & Word Order Cheat Sheet (2-page Color Reference)
def make_german_reference(out: Path) -> None:
    doc = _new_doc()

    # Page 1: Declensions + Gender Endings
    p1 = _add_page(doc)
    _header(p1, "German Reference — Articles, Cases & Noun Genders", "Page 1 / 2")

    p1.insert_text((36, 58), "Definite Articles (the) & Indefinite Articles (a / no)", fontsize=10, fontname="hebo", color=BLACK)
    headers = ["Case", "Maskulin (der)", "Feminin (die)", "Neutrum (das)", "Plural (die)"]
    col_ws = [92, 94, 94, 94, 94]
    col_fills = [FAINT_GRAY, BLUE_BG, RED_BG, GREEN_BG, FAINT_GRAY]
    col_colors = [BLACK, BLUE, RED, GREEN, BLACK]
    rows = [
        ("Nominativ (Subj)", "der / ein", "die / eine", "das / ein", "die / keine"),
        ("Akkusativ (Obj)", "den / einen", "die / eine", "das / ein", "die / keine"),
        ("Dativ (to/for)", "dem / einem", "der / einer", "dem / einem", "den (+n) / keinen"),
        ("Genitiv (of)", "des (+s) / eines", "der / einer", "des (+s) / eines", "der / keiner"),
    ]
    ty = 66.0
    x = 36.0
    for ci, h in enumerate(headers):
        p1.draw_rect(pymupdf.Rect(x, ty, x + col_ws[ci], ty + 22), color=MID_GRAY, fill=col_fills[ci], width=0.6)
        p1.insert_text((x + 5, ty + 14), h, fontsize=8, fontname="hebo", color=col_colors[ci])
        x += col_ws[ci]
    ty += 22.0
    for row in rows:
        x = 36.0
        for ci, val in enumerate(row):
            p1.draw_rect(pymupdf.Rect(x, ty, x + col_ws[ci], ty + 24), color=MID_GRAY, fill=col_fills[ci] if ci > 0 else None, width=0.5)
            p1.insert_text((x + 5, ty + 15), val, fontsize=8.2, fontname="hebo" if ci == 0 else "helv", color=BLACK)
            x += col_ws[ci]
        ty += 24.0

    # Personal Pronouns
    p1.insert_text((36, 206), "Personal Pronouns by Case", fontsize=10, fontname="hebo", color=BLACK)
    prows = [
        ("Nom", "ich", "du", "er", "sie", "es", "wir", "ihr", "sie / Sie"),
        ("Akk", "mich", "dich", "ihn", "sie", "es", "uns", "euch", "sie / Sie"),
        ("Dat", "mir", "dir", "ihm", "ihr", "ihm", "uns", "euch", "ihnen / Ihnen"),
    ]
    pws = [44, 48, 48, 46, 46, 46, 48, 52, 90]
    py = 214.0
    for ri, row in enumerate(prows):
        x = 36.0
        for ci, val in enumerate(row):
            p1.draw_rect(pymupdf.Rect(x, py, x + pws[ci], py + 22), color=MID_GRAY, fill=FAINT_GRAY if ci == 0 or ri == 0 else None, width=0.5)
            p1.insert_text((x + 5, py + 14), val, fontsize=8, fontname="hebo" if ci == 0 else "helv", color=BLACK)
            x += pws[ci]
        py += 22.0

    # Reliable Gender Rules
    p1.insert_text((36, 304), "High-Reliability Noun Gender Patterns", fontsize=10, fontname="hebo", color=BLACK)
    gboxes = [
        ("der — Maskulin (BLUE)", BLUE, BLUE_BG,
         "Endings: -er (agent/tool), -ig, -ich, -ling, -ismus, -ist, -or, -ant\n"
         "Groups: days, months, seasons, weather (Regen, Schnee), directions, alcohol (except das Bier)"),
        ("die — Feminin (RED)", RED, RED_BG,
         "Endings: -ung, -heit, -keit, -schaft, -tät, -ion, -ik, -anz, -enz, -ei, -in, most -e (90%)\n"
         "Groups: numbers as nouns (die Eins), most trees/flowers/fruits, ships & motorcycles"),
        ("das — Neutrum (GREEN)", GREEN, GREEN_BG,
         "Endings: -chen, -lein (always!), -ment, -um, -tum, -ma, -nis (most)\n"
         "Groups: infinitives as nouns (das Lesen), colors, metals, letters, Ge- collectives (das Gebäude)"),
    ]
    gy = 314.0
    for title, col, bg, body in gboxes:
        r = pymupdf.Rect(36, gy, W - 36, gy + 82)
        p1.draw_rect(r, color=col, fill=bg, width=0.8)
        p1.insert_text((46, gy + 16), title, fontsize=9.5, fontname="hebo", color=col)
        p1.insert_textbox(pymupdf.Rect(46, gy + 24, W - 46, gy + 78), body, fontsize=8.3, fontname="helv", color=BLACK)
        gy += 92.0

    # Page 2: Prepositions, Word Order, Modal Verbs
    p2 = _add_page(doc)
    _header(p2, "German Reference — Prepositions, Word Order & Modals", "Page 2 / 2")

    preps = [
        ("Always Akkusativ (DOGFU)", BLUE, BLUE_BG,
         "durch (through), ohne (without), gegen (against), für (for), um (around/at), bis (until)"),
        ("Always Dativ", RED, RED_BG,
         "aus (out of/from), außer (except), bei (at/near), mit (with), nach (after/to), seit (since), von (from/of), zu (to), gegenüber (opposite)"),
        ("Wechselpräpositionen (2-Way: Wohin? -> Akk | Wo? -> Dat)", GREEN, GREEN_BG,
         "an, auf, hinter, in, neben, über, unter, vor, zwischen\nMotion/direction -> Akkusativ (Ich lege das Buch auf den Tisch) | Static location -> Dativ (Es liegt auf dem Tisch)"),
        ("Common Genitiv", DARK_GRAY, FAINT_GRAY,
         "während (during), wegen (because of), trotz (despite), statt / anstatt (instead of)"),
    ]
    y2 = 54.0
    for title, col, bg, body in preps:
        h = 68 if "\n" in body else 52
        p2.draw_rect(pymupdf.Rect(36, y2, W - 36, y2 + h), color=col, fill=bg, width=0.75)
        p2.insert_text((44, y2 + 15), title, fontsize=9, fontname="hebo", color=col)
        p2.insert_textbox(pymupdf.Rect(44, y2 + 21, W - 44, y2 + h - 4), body, fontsize=8.2, fontname="helv", color=BLACK)
        y2 += h + 10

    # Word order rules
    p2.insert_text((36, y2 + 10), "Core Word Order Rules", fontsize=10, fontname="hebo", color=BLACK)
    wo = (
        "1. V2 Rule (Main Clauses): The conjugated verb is ALWAYS in position 2.\n"
        "   Heute [1] lese [2] ich das Buch.   (If Time/Place moves to pos 1, Subject moves after verb.)\n"
        "2. Verb Bracket (Satzklammer): Modal/Aux in pos 2, Infinitive/Participle/Prefix at the VERY END.\n"
        "   Ich muss [2] heute Abend Deutsch lernen [END].   /   Ich mache [2] das Fenster auf [END].\n"
        "3. Te-Ka-Mo-Lo (Adverb order): Temporal (when) -> Kausal (why) -> Modal (how) -> Lokal (where).\n"
        "4. Subordinate Clauses (weil, dass, obwohl, wenn, ob): Conjugated verb goes to the VERY END.\n"
        "   Ich lerne Deutsch, weil ich bald nach Berlin fahren möchte."
    )
    p2.draw_rect(pymupdf.Rect(36, y2 + 18, W - 36, y2 + 168), color=MID_GRAY, fill=FAINT_GRAY, width=0.7)
    p2.insert_textbox(pymupdf.Rect(44, y2 + 25, W - 44, y2 + 162), wo, fontsize=8.2, fontname="helv", color=BLACK)

    # Modal verbs
    my = y2 + 184
    p2.insert_text((36, my), "Modal Verbs (Present Singular: ich/er/sie/es share the same stem)", fontsize=9.5, fontname="hebo", color=BLACK)
    mrows = [
        ("Infinitive", "ich / er / sie / es", "du", "wir / sie / Sie", "Meaning"),
        ("können", "kann", "kannst", "können", "can / be able to"),
        ("müssen", "muss", "musst", "müssen", "must / have to"),
        ("wollen", "will", "willst", "wollen", "want to"),
        ("sollen", "soll", "sollst", "sollen", "should / supposed to"),
        ("dürfen", "darf", "darfst", "dürfen", "may / be allowed to"),
        ("mögen / möchten", "mag / möchte", "magst / möchtest", "mögen / möchten", "like / would like"),
    ]
    mws = [98, 96, 84, 92, 98]
    my += 8
    for ri, row in enumerate(mrows):
        x = 36.0
        for ci, val in enumerate(row):
            p2.draw_rect(pymupdf.Rect(x, my, x + mws[ci], my + 19), color=MID_GRAY, fill=FAINT_GRAY if ri == 0 else None, width=0.5)
            p2.insert_text((x + 4, my + 13), val, fontsize=7.8, fontname="hebo" if ri == 0 or ci == 0 else "helv", color=BLACK)
            x += mws[ci]
        my += 19.0

    out.parent.mkdir(parents=True, exist_ok=True)
    _flush_links(doc)
    doc.save(out, deflate=True)
    doc.close()


def main() -> None:
    root = Path(__file__).resolve().parent.parent / "staged"
    make_seyes(root / "handwriting" / "seyes-french-ruled.pdf")
    make_italic_practice(root / "handwriting" / "italic-handwriting-practice.pdf")
    make_words_spelling(root / "handwriting" / "words-and-spelling-log.pdf")
    make_feynman_workbook(root / "handwriting" / "feynman-recap-workbook.pdf")
    make_grand_staff(root / "music" / "grand-staff-10stave.pdf")
    make_ear_training_log(root / "music" / "ear-training-transcription-log.pdf")
    make_lead_sheet(root / "music" / "lead-sheet-and-chords.pdf")
    make_circle_of_fifths(root / "music" / "circle-of-fifths-reference.pdf")
    make_german_journal(root / "german" / "german-daily-journal.pdf")
    make_german_reference(root / "german" / "german-article-and-case-reference.pdf")

    for p in sorted(root.rglob("*.pdf")):
        print(f"{p.stat().st_size:8d} bytes  {p.relative_to(root)}")


if __name__ == "__main__":
    main()
