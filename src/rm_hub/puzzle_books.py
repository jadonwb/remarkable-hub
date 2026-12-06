"""Classic 15x15 newspaper crossword archive fetcher & multi-puzzle Paper Pro PDF book builder."""

from __future__ import annotations

import datetime as dt
import html
import json
import os
import random
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx
import pymupdf

from .config import Settings
from .newspaper import (
    BLACK,
    BLUE,
    BLUE_BG,
    DARK_GRAY,
    FAINT_GRAY,
    GREEN,
    H,
    LIGHT_GRAY,
    MID_GRAY,
    RED,
    W,
    _FontKit,
    _draw_sudoku_grid,
    _page_footer,
    _page_header,
    _wrap_lines,
)
from .puzzles import generate_sudoku
from .store import NotesStore

ARCHIVE_RAW_BASE = "https://raw.githubusercontent.com/doshea/nyt_crosswords/master"


@dataclass(frozen=True)
class ClassicCrossword:
    puzzle_id: str
    title: str
    author: str
    date_str: str
    dow: str
    rows: int
    cols: int
    grid: tuple[str, ...]  # length rows*cols, "." = black square
    gridnums: tuple[int, ...]
    across: tuple[str, ...]
    down: tuple[str, ...]
    circles: tuple[int, ...] = ()


def parse_doshea_json(data: dict[str, Any], puzzle_id: str) -> ClassicCrossword | None:
    size = data.get("size") or {}
    rows = int(size.get("rows") or 0)
    cols = int(size.get("cols") or 0)
    grid = data.get("grid") or []
    gridnums = data.get("gridnums") or []
    clues = data.get("clues") or {}
    across = clues.get("across") or []
    down = clues.get("down") or []
    if rows != 15 or cols != 15 or len(grid) != 225 or len(gridnums) != 225 or not across or not down:
        return None
    circles_raw = data.get("circles") or []
    circles = tuple(int(c) for c in circles_raw) if len(circles_raw) == 225 else ()
    return ClassicCrossword(
        puzzle_id=puzzle_id,
        title=html.unescape(str(data.get("title") or puzzle_id)),
        author=html.unescape(str(data.get("author") or "")),
        date_str=str(data.get("date") or ""),
        dow=str(data.get("dow") or ""),
        rows=rows,
        cols=cols,
        grid=tuple(str(c) for c in grid),
        gridnums=tuple(int(n) for n in gridnums),
        across=tuple(html.unescape(str(c)) for c in across),
        down=tuple(html.unescape(str(c)) for c in down),
        circles=circles,
    )


def fetch_classic_crosswords(
    settings: Settings,
    *,
    count: int = 5,
    days_of_week: tuple[str, ...] = ("Monday", "Tuesday", "Wednesday", "Thursday"),
    year_range: tuple[int, int] = (1994, 2016),
    seen_ids: set[str] | None = None,
    seed: int | None = None,
) -> list[ClassicCrossword]:
    """Fetch classic 15x15 crosswords from doshea/nyt_crosswords (cached locally in data/puzzles/cache/)."""
    cache_dir = settings.data_dir / "puzzles" / "cache"
    cache_dir.mkdir(parents=True, exist_ok=True)
    seen = seen_ids or set()
    allowed_dows = {d.strip().lower() for d in days_of_week}
    rng = random.Random(seed if seed is not None else int(dt.datetime.now().timestamp()))

    # Build candidate dates matching requested weekdays
    start_d = dt.date(year_range[0], 1, 1)
    end_d = dt.date(year_range[1], 12, 31)
    total_days = (end_d - start_d).days

    picked: list[ClassicCrossword] = []
    tried: set[str] = set()
    attempts = 0
    max_attempts = max(count * 12, 40)

    with httpx.Client(headers={"User-Agent": "remarkable-hub/0.1"}, timeout=10.0) as client:
        while len(picked) < count and attempts < max_attempts:
            attempts += 1
            cand_date = start_d + dt.timedelta(days=rng.randint(0, total_days))
            if cand_date.strftime("%A").lower() not in allowed_dows:
                continue
            pid = f"nyt-{cand_date.isoformat()}"
            if pid in seen or pid in tried:
                continue
            tried.add(pid)

            cache_file = cache_dir / f"{pid}.json"
            data: dict[str, Any] | None = None
            if cache_file.is_file():
                try:
                    data = json.loads(cache_file.read_text(encoding="utf-8"))
                except Exception:
                    data = None
            else:
                url = f"{ARCHIVE_RAW_BASE}/{cand_date.year}/{cand_date.month:02d}/{cand_date.day:02d}.json"
                try:
                    r = client.get(url)
                    if r.status_code == 200:
                        data = r.json()
                        tmp = cache_file.with_suffix(".json.tmp")
                        tmp.write_text(r.text, encoding="utf-8")
                        os.replace(tmp, cache_file)
                except Exception:
                    continue

            if not data:
                continue
            xw = parse_doshea_json(data, pid)
            if xw is not None:
                picked.append(xw)
                seen.add(pid)

    return picked


def _draw_15x15_grid(
    page: pymupdf.Page,
    fonts: _FontKit,
    xw: ClassicCrossword,
    x0: float,
    y0: float,
    cell: float,
    *,
    show_answers: bool = False,
) -> None:
    for r in range(xw.rows):
        for c in range(xw.cols):
            idx = r * xw.cols + c
            rect = pymupdf.Rect(x0 + c * cell, y0 + r * cell, x0 + (c + 1) * cell, y0 + (r + 1) * cell)
            ch = xw.grid[idx]
            if ch == ".":
                page.draw_rect(rect, color=BLACK, fill=(0.12, 0.12, 0.12), width=0.55)
            else:
                page.draw_rect(rect, color=BLACK, fill=(1, 1, 1), width=0.55)
                if xw.circles and xw.circles[idx]:
                    page.draw_circle(
                        ((rect.x0 + rect.x1) / 2.0, (rect.y0 + rect.y1) / 2.0),
                        cell * 0.44,
                        color=MID_GRAY,
                        width=0.55,
                    )
                num = xw.gridnums[idx]
                if num > 0 and cell >= 16.0:
                    num_fs = max(5.2, min(7.0, cell * 0.23))
                    page.insert_text((rect.x0 + 1.8, rect.y0 + num_fs + 1.2), str(num), fontsize=num_fs, fontname=fonts.name("sans_b"), color=DARK_GRAY)
                if show_answers:
                    ans = ch[:2]
                    fs = cell * (0.48 if len(ans) == 1 else 0.34)
                    tw = fonts.width(ans, "sans_b", fs)
                    page.insert_text((rect.x0 + (cell - tw) / 2.0, rect.y0 + cell * 0.78), ans, fontsize=fs, fontname=fonts.name("sans_b"), color=BLUE)


def build_puzzle_book(
    settings: Settings,
    store: NotesStore,
    *,
    crosswords: int = 5,
    sudokus: int = 5,
    days_of_week: tuple[str, ...] = ("Monday", "Tuesday", "Wednesday", "Thursday"),
    sudoku_difficulties: tuple[str, ...] = ("easy", "medium", "medium", "hard", "hard"),
    book_title: str | None = None,
    record_history: bool = True,
) -> tuple[Path, int, int]:
    """Build a multi-puzzle hyperlinked Paper Pro PDF book (15x15 crosswords + Sudokus + Answer Keys)."""
    today = dt.date.today()
    title = book_title or f"Puzzle Book — {today.strftime('%b %d, %Y')}"
    seen = store.seen_puzzle_ids()
    xw_list = fetch_classic_crosswords(settings, count=crosswords, days_of_week=days_of_week, seen_ids=seen) if crosswords > 0 else []

    fonts = _FontKit()
    doc = pymupdf.open()
    links: list[tuple[int, pymupdf.Rect, int]] = []
    toc_entries: list[tuple[str, tuple[float, float, float], str, int]] = []

    # Reserve Page 0 for Index
    doc.new_page(width=W, height=H)

    # 1. Classic 15x15 Crosswords (2-page spread per puzzle: Page A = Grid, Page B = Across/Down Clues)
    for i, xw in enumerate(xw_list, start=1):
        p_grid = doc.new_page(width=W, height=H)
        grid_pno = p_grid.number
        clues_pno = grid_pno + 1
        toc_entries.append((f"Crossword #{i} · {xw.dow}", BLUE, f"{xw.title} ({xw.author or 'Classic 15×15'})", grid_pno))

        # Page A: Giant 15x15 Stylus Grid
        _page_header(p_grid, fonts, f"CROSSWORD #{i}  —  {xw.dow.upper()} ({xw.date_str})", BLUE, links)
        p_grid.insert_text((36, 54), f"{xw.title}" + (f"  |  By {xw.author}" if xw.author else ""), fontsize=9.5, fontname=fonts.name("serif_b"), color=BLACK)

        # Quick Jump-to-Clues button
        cbtn = pymupdf.Rect(W - 156, 16, W - 98, 33)
        p_grid.draw_rect(cbtn, color=BLUE, fill=BLUE_BG, width=0.6)
        p_grid.insert_textbox(cbtn, "Clues →", fontsize=8, fontname=fonts.name("sans_b"), color=BLUE, align=1)
        links.append((grid_pno, cbtn, clues_pno))

        cell = 31.2  # 15 * 31.2 = 468 pt (full width with 36 pt margins!)
        gx0 = (W - cell * 15) / 2.0
        _draw_15x15_grid(p_grid, fonts, xw, gx0, 64.0, cell, show_answers=False)

        # Scratch notes area under the 15x15 grid
        p_grid.insert_text((36, 550), "Scratch / Anagrams:", fontsize=8.5, fontname=fonts.name("sans_b"), color=DARK_GRAY)
        p_grid.draw_rect(pymupdf.Rect(36, 556, W - 36, H - 34), color=LIGHT_GRAY, width=0.6)

        # Page B: Full 2-Column Across & Down Clues
        p_clues = doc.new_page(width=W, height=H)
        _page_header(p_clues, fonts, f"CROSSWORD #{i} CLUES  —  {xw.dow.upper()}", BLUE, links)
        gbtn = pymupdf.Rect(W - 156, 16, W - 98, 33)
        p_clues.draw_rect(gbtn, color=BLUE, fill=BLUE_BG, width=0.6)
        p_clues.insert_textbox(gbtn, "← Grid", fontsize=8, fontname=fonts.name("sans_b"), color=BLUE, align=1)
        links.append((clues_pno, gbtn, grid_pno))

        col_w = (W - 72 - 16) / 2.0
        p_clues.insert_text((36, 54), f"ACROSS ({len(xw.across)})", fontsize=9.5, fontname=fonts.name("sans_b"), color=BLUE)
        p_clues.insert_text((36 + col_w + 16, 54), f"DOWN ({len(xw.down)})", fontsize=9.5, fontname=fonts.name("sans_b"), color=RED)

        # Dynamically size clue font so all 35-45 clues per column fit cleanly without clipping
        max_col = max(len(xw.across), len(xw.down))
        clue_fs = 7.8 if max_col <= 38 else (7.3 if max_col <= 44 else 6.8)
        line_h = clue_fs * 1.24

        for col_idx, clue_seq in enumerate((xw.across, xw.down)):
            cx = 36.0 if col_idx == 0 else (36.0 + col_w + 16.0)
            cy = 66.0
            for cl in clue_seq:
                wrapped = _wrap_lines(cl, fonts, "sans", clue_fs, col_w)
                for wl in wrapped:
                    if cy > H - 34:
                        break
                    p_clues.insert_text((cx, cy), wl, fontsize=clue_fs, fontname=fonts.name("sans"), color=BLACK)
                    cy += line_h
                cy += 2.0

    # 2. Sudokus
    sudoku_list = []
    for i in range(sudokus):
        diff = sudoku_difficulties[i % len(sudoku_difficulties)]
        s_date = today + dt.timedelta(days=i * 7 + 100)
        s = generate_sudoku(s_date, difficulty=diff)
        sudoku_list.append(s)

        sp = doc.new_page(width=W, height=H)
        toc_entries.append((f"Sudoku #{i + 1}", GREEN, f"9×9 Sudoku ({diff.title()})", sp.number))
        _page_header(sp, fonts, f"SUDOKU #{i + 1}  —  {diff.title().upper()}", GREEN, links)
        scell = 48.0
        _draw_sudoku_grid(sp, fonts, s.puzzle, (W - scell * 9) / 2.0, 72.0, scell)
        sp.insert_text((36, 536), "Scratch / Pencil Marks:", fontsize=9, fontname=fonts.name("sans_b"), color=DARK_GRAY)
        sp.draw_rect(pymupdf.Rect(36, 544, W - 36, H - 36), color=LIGHT_GRAY, width=0.6)

    # 3. Answer Keys (Crosswords 4-per-page, Sudokus 4-per-page)
    if xw_list:
        ans_start = doc.page_count
        toc_entries.append(("Answer Keys", DARK_GRAY, "Crossword & Sudoku Solutions", ans_start))
        for batch_start in range(0, len(xw_list), 4):
            ap = doc.new_page(width=W, height=H)
            _page_header(ap, fonts, "CROSSWORD SOLUTIONS", DARK_GRAY, links)
            for slot, xw in enumerate(xw_list[batch_start : batch_start + 4]):
                col = slot % 2
                row = slot // 2
                ax = 36.0 + col * 244.0
                ay = 64.0 + row * 314.0
                ap.insert_text((ax, ay - 6), f"#{batch_start + slot + 1} — {xw.dow} ({xw.date_str})", fontsize=8.5, fontname=fonts.name("sans_b"), color=BLUE)
                _draw_15x15_grid(ap, fonts, xw, ax, ay, 14.8, show_answers=True)

    if sudoku_list:
        if not xw_list:
            toc_entries.append(("Answer Keys", DARK_GRAY, "Sudoku Solutions", doc.page_count))
        for batch_start in range(0, len(sudoku_list), 4):
            ap = doc.new_page(width=W, height=H)
            _page_header(ap, fonts, "SUDOKU SOLUTIONS", DARK_GRAY, links)
            for slot, s in enumerate(sudoku_list[batch_start : batch_start + 4]):
                col = slot % 2
                row = slot // 2
                ax = 46.0 + col * 244.0
                ay = 72.0 + row * 280.0
                ap.insert_text((ax, ay - 8), f"Sudoku #{batch_start + slot + 1} ({s.difficulty.title()})", fontsize=9, fontname=fonts.name("sans_b"), color=GREEN)
                _draw_sudoku_grid(ap, fonts, s.solution, ax, ay, 22.0, show_all=True)

    # 4. Populate Front Page Index
    fp = doc[0]
    fonts.bind(fp)
    fp.draw_line((36, 34), (W - 36, 34), color=BLACK, width=2.4)
    fp.draw_line((36, 38), (W - 36, 38), color=BLACK, width=0.6)
    fp.insert_text((36, 72), "PUZZLE BOOK", fontsize=26, fontname=fonts.name("serif_b"), color=BLACK)
    fp.insert_text((36, 92), f"{title}  ·  {len(xw_list)} Classic 15×15 Crosswords & {len(sudoku_list)} Sudokus", fontsize=10, fontname=fonts.name("sans"), color=DARK_GRAY)
    fp.draw_line((36, 106), (W - 36, 106), color=BLACK, width=1.0)

    ty = 122.0
    row_h = 38.0
    gap = 6.0
    for sec, accent, item_title, target_pno in toc_entries:
        if ty + row_h > H - 28:
            break
        rect = pymupdf.Rect(36, ty, W - 36, ty + row_h)
        fp.draw_rect(rect, color=LIGHT_GRAY, fill=FAINT_GRAY, width=0.5)
        fp.draw_rect(pymupdf.Rect(36, ty, 40, ty + row_h), color=accent, fill=accent, width=0)
        fp.insert_text((48, ty + 13), sec.upper(), fontsize=7.5, fontname=fonts.name("sans_b"), color=accent)
        fp.insert_text((48, ty + 28), item_title[:66], fontsize=9.5, fontname=fonts.name("serif_b"), color=BLACK)
        pnum = f"p.{target_pno + 1}"
        pw = fonts.width(pnum, "sans_b", 9.0)
        fp.insert_text((W - 44 - pw, ty + 23), pnum, fontsize=9.0, fontname=fonts.name("sans_b"), color=DARK_GRAY)
        links.append((0, rect, target_pno))
        ty += row_h + gap

    total_pages = len(doc)
    for pno in range(1, total_pages):
        _page_footer(doc[pno], fonts, pno + 1, total_pages)
    for pno, rect, target_page in links:
        doc[pno].insert_link({"kind": pymupdf.LINK_GOTO, "from": rect, "page": target_page})

    out_dir = settings.data_dir / "puzzles"
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / f"{today.isoformat()}-puzzle-book.pdf"
    tmp_path = out_path.with_suffix(".pdf.tmp")
    doc.save(tmp_path, deflate=True)
    doc.close()
    os.replace(tmp_path, out_path)

    if record_history and xw_list:
        store.record_puzzles([(x.puzzle_id, x.title, "doshea/nyt_crosswords") for x in xw_list])

    return out_path, len(xw_list), len(sudoku_list)
