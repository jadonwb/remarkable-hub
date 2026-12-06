"""Daily Morning Newspaper PDF generator (540x720 pt = 3:4 Paper Pro native).

Features:
- Real Unicode TTF typography (Liberation Serif body + Liberation Sans headings)
- Daily Lutheran Devotional, Technical AI (hype-filtered), Embedded/Hardware, Classical Music, Bonus
- Cross-day article deduplication via newspaper_history in rm_hub.db
- Optional daily weather via Open-Meteo (configured in .env or feeds.toml)
- German Corner (graded feedback + SM-2 SRS prompts)
- Writable 9x9 Sudoku + themed 9x9 Mini Crossword + Answer Key
"""

from __future__ import annotations

import datetime as dt
import html
import logging
import os
import re
import textwrap
import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import feedparser
import httpx
import pymupdf

from .config import Settings
from .german import get_due_cards, get_recent_reviews, seed_starter_german_cards
from .puzzles import CrosswordPuzzle, generate_crossword, generate_sudoku
from .store import NotesStore

log = logging.getLogger(__name__)

W, H = 540.0, 720.0
BLACK = (0.10, 0.10, 0.10)
DARK_GRAY = (0.30, 0.30, 0.30)
MID_GRAY = (0.56, 0.56, 0.56)
LIGHT_GRAY = (0.82, 0.82, 0.82)
FAINT_GRAY = (0.94, 0.94, 0.94)
BLUE = (0.15, 0.35, 0.72)
RED = (0.72, 0.16, 0.16)
GREEN = (0.13, 0.50, 0.24)
PURPLE = (0.42, 0.20, 0.55)
BLUE_BG = (0.90, 0.94, 0.99)
RED_BG = (0.99, 0.91, 0.91)
GREEN_BG = (0.90, 0.97, 0.92)
WARM_BG = (0.98, 0.96, 0.91)

_FONT_PATHS = {
    "serif": "/usr/share/fonts/liberation/LiberationSerif-Regular.ttf",
    "serif_b": "/usr/share/fonts/liberation/LiberationSerif-Bold.ttf",
    "serif_i": "/usr/share/fonts/liberation/LiberationSerif-Italic.ttf",
    "sans": "/usr/share/fonts/liberation/LiberationSans-Regular.ttf",
    "sans_b": "/usr/share/fonts/liberation/LiberationSans-Bold.ttf",
}

_SECTION_LABELS = {
    "devotional": ("Morning Devotional", PURPLE),
    "ai": ("Technical AI", BLUE),
    "systems": ("Systems & Embedded", GREEN),
    "music": ("Classical Music", RED),
    "bonus": ("Further Reading", DARK_GRAY),
}

_HYPE_PATTERN = re.compile(
    r"\b("
    r"agi is here|10x|100x|game[\s-]changer|you won['’]t believe|shocking|"
    r"dead forever|replace all programmers|prompt hacks?|mind[\s-]blown|"
    r"insane new|will change everything|end of coding|viral"
    r")\b",
    flags=re.IGNORECASE,
)

_WMO_CODES = {
    0: "Clear",
    1: "Mostly Clear",
    2: "Partly Cloudy",
    3: "Overcast",
    45: "Fog",
    48: "Rime Fog",
    51: "Light Drizzle",
    53: "Drizzle",
    55: "Heavy Drizzle",
    61: "Light Rain",
    63: "Rain",
    65: "Heavy Rain",
    71: "Light Snow",
    73: "Snow",
    75: "Heavy Snow",
    77: "Snow Grains",
    80: "Rain Showers",
    85: "Snow Showers",
    95: "Thunderstorm",
}

_FOCUS_PROMPTS = [
    "Leave your phone outside the room for the first 30 minutes. Read this edition with stylus in hand.",
    "Write 10 uninterrupted minutes by hand before opening any feed, chat, or browser tab.",
    "When an urge to look something up hits, jot it on your Scratch catch page and stay on this page.",
    "Underline claims, argue in the margins, and write a 1-sentence recap every few pages.",
    "Slow down your handwriting today: steady x-height and spacing beat speed.",
    "Write 5 German sentences tonight using der (blue), die (red), and das (green).",
    "After finishing one technical piece, close the tablet and sketch its core idea from memory.",
]


@dataclass(frozen=True)
class Article:
    section: str
    source: str
    title: str
    link: str
    published: str
    paragraphs: tuple[str, ...]


class _FontKit:
    """Register Unicode TTF fonts on each PyMuPDF page with clean fallback to built-ins."""

    def __init__(self) -> None:
        self.files: dict[str, str] = {}
        self.objects: dict[str, pymupdf.Font] = {}
        for alias, path in _FONT_PATHS.items():
            if Path(path).is_file():
                self.files[alias] = path
                self.objects[alias] = pymupdf.Font(fontfile=path)

    def bind(self, page: pymupdf.Page) -> None:
        for alias, path in self.files.items():
            page.insert_font(fontname=alias, fontfile=path)

    def name(self, alias: str) -> str:
        if alias in self.files:
            return alias
        return {
            "serif": "tiro",
            "serif_b": "tibo",
            "serif_i": "tiit",
            "sans": "helv",
            "sans_b": "hebo",
        }.get(alias, "helv")

    def width(self, text: str, alias: str, fontsize: float) -> float:
        if alias in self.objects:
            return float(self.objects[alias].text_length(text, fontsize=fontsize))
        return float(pymupdf.get_text_length(text, fontname=self.name(alias), fontsize=fontsize))


def _html_to_paragraphs(raw: str) -> list[str]:
    text = re.sub(r"<(script|style|noscript|figure|figcaption)[^>]*>.*?</\1>", " ", raw, flags=re.I | re.S)
    text = re.sub(r"</?(p|div|li|br|h[1-6]|blockquote)[^>]*>", "\n", text, flags=re.I)
    text = re.sub(r"<[^>]+>", " ", text)
    text = html.unescape(text)
    # Normalize odd unicode spaces
    text = text.replace("\xa0", " ").replace("\u200b", "")
    paras: list[str] = []
    for line in text.splitlines():
        clean = " ".join(line.split()).strip()
        if len(clean) >= 20:
            paras.append(clean)
    return paras


def _fetch_article_fallback_paragraphs(url: str) -> list[str]:
    """If an RSS entry only has a short blurb, try extracting main <article>/<p> blocks."""
    if not url:
        return []
    try:
        r = httpx.get(
            url,
            headers={"User-Agent": "Mozilla/5.0 (compatible; remarkable-hub/0.1)"},
            timeout=10.0,
            follow_redirects=True,
        )
        if r.status_code != 200 or "html" not in r.headers.get("content-type", "").lower():
            return []
        m = re.search(r"<article[^>]*>(.*?)</article>", r.text, flags=re.I | re.S)
        chunk = m.group(1) if m else r.text
        paras = [
            " ".join(html.unescape(re.sub(r"<[^>]+>", " ", p)).split())
            for p in re.findall(r"<p[^>]*>(.*?)</p>", chunk, flags=re.I | re.S)
        ]
        filtered = [
            p
            for p in paras
            if len(p) >= 45
            and not any(bad in p.lower() for bad in ("cookie", "subscribe", "sign up", "all rights reserved", "privacy policy"))
        ]
        return filtered[:14]
    except Exception:
        return []


def fetch_section_articles(
    feeds_cfg: list[dict[str, Any]],
    section_counts: dict[str, int],
    *,
    seen_urls: set[str],
    issue_date: dt.date,
) -> list[Article]:
    """Fetch curated unread articles per section, rotating feed order by calendar day."""
    by_section: dict[str, list[dict[str, Any]]] = {}
    for f in feeds_cfg:
        sec = str(f.get("section") or "bonus").lower()
        by_section.setdefault(sec, []).append(f)

    order = ["devotional", "ai", "systems", "music", "bonus"]
    picked: list[Article] = []
    day_idx = issue_date.toordinal()

    for sec in order:
        want = int(section_counts.get(sec, 0))
        if want <= 0:
            continue
        sec_feeds = by_section.get(sec, [])
        if not sec_feeds:
            continue
        # Rotate starting feed by day so each morning varies smoothly across sources
        rot = day_idx % len(sec_feeds)
        rotated = sec_feeds[rot:] + sec_feeds[:rot]

        got = 0
        for feed in rotated:
            if got >= want:
                break
            name = str(feed.get("name") or sec.title())
            url = str(feed.get("url") or "")
            if not url:
                continue
            try:
                r = httpx.get(
                    url,
                    headers={"User-Agent": "Mozilla/5.0 (compatible; remarkable-hub/0.1)"},
                    timeout=12.0,
                    follow_redirects=True,
                )
                r.raise_for_status()
                fp = feedparser.parse(r.text)
            except Exception as exc:
                log.warning("Feed fetch failed for %s (%s): %s", name, url, exc)
                continue

            for entry in fp.entries[:8]:
                title = " ".join(html.unescape(str(entry.get("title") or "")).split()).strip()
                link = str(entry.get("link") or "").strip()
                if not title:
                    continue
                if link and link in seen_urls:
                    continue
                if sec in ("ai", "systems") and _HYPE_PATTERN.search(title):
                    continue

                raw_html = ""
                if entry.get("content") and isinstance(entry["content"], list):
                    raw_html = str(entry["content"][0].get("value") or "")
                if not raw_html:
                    raw_html = str(entry.get("summary") or "")

                paras = _html_to_paragraphs(raw_html)
                total_chars = sum(len(p) for p in paras)
                if total_chars < 400 and link:
                    fetched = _fetch_article_fallback_paragraphs(link)
                    if sum(len(p) for p in fetched) > total_chars:
                        paras = fetched

                if not paras:
                    continue

                pub = str(entry.get("published") or entry.get("updated") or "")[:16]
                picked.append(
                    Article(
                        section=sec,
                        source=name,
                        title=title,
                        link=link,
                        published=pub,
                        paragraphs=tuple(paras[:16]),
                    )
                )
                if link:
                    seen_urls.add(link)
                got += 1
                break

    return picked


def _fetch_weather(lat: str, lon: str, label: str) -> str:
    if not lat or not lon:
        return ""
    try:
        r = httpx.get(
            "https://api.open-meteo.com/v1/forecast",
            params={
                "latitude": lat,
                "longitude": lon,
                "daily": "weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max,wind_speed_10m_max",
                "temperature_unit": "fahrenheit",
                "wind_speed_unit": "mph",
                "forecast_days": 1,
                "timezone": "auto",
            },
            timeout=10.0,
        )
        r.raise_for_status()
        d = r.json()["daily"]
        code = int(d["weather_code"][0])
        cond = _WMO_CODES.get(code, "")
        hi = round(d["temperature_2m_max"][0])
        lo = round(d["temperature_2m_min"][0])
        rain = d["precipitation_probability_max"][0]
        wind = round(d["wind_speed_10m_max"][0])
        prefix = f"{label}: " if label else ""
        cond_s = f"{cond}  |  " if cond else ""
        return f"{prefix}{cond_s}High {hi}°F / Low {lo}°F  |  Precip {rain}%  |  Wind {wind} mph"
    except Exception:
        return ""


def _page_header(
    page: pymupdf.Page,
    fonts: _FontKit,
    left: str,
    accent: tuple[float, float, float],
    back_links: list[tuple[int, pymupdf.Rect, int]],
) -> None:
    fonts.bind(page)
    page.insert_text((36, 30), left, fontsize=9.2, fontname=fonts.name("sans_b"), color=accent)
    btn = pymupdf.Rect(W - 92, 16, W - 36, 33)
    page.draw_rect(btn, color=MID_GRAY, fill=FAINT_GRAY, width=0.5)
    page.insert_textbox(btn, "Front", fontsize=8, fontname=fonts.name("sans_b"), color=BLACK, align=1)
    back_links.append((page.number, btn, 0))
    page.draw_line((36, 38), (W - 36, 38), color=accent, width=1.0)


def _page_footer(page: pymupdf.Page, fonts: _FontKit, page_num: int, total_pages: int, source_url: str = "") -> None:
    if source_url:
        page.insert_text((36, H - 20), source_url[:74], fontsize=7.2, fontname=fonts.name("sans"), color=MID_GRAY)
    label = f"{page_num} / {total_pages}"
    tw = fonts.width(label, "sans", 8.0)
    page.insert_text((W - 36 - tw, H - 20), label, fontsize=8.0, fontname=fonts.name("sans"), color=DARK_GRAY)


def _wrap_lines(text: str, fonts: _FontKit, alias: str, fontsize: float, max_w: float) -> list[str]:
    words = text.split()
    if not words:
        return []
    lines: list[str] = []
    cur = words[0]
    for w in words[1:]:
        cand = f"{cur} {w}"
        if fonts.width(cand, alias, fontsize) <= max_w:
            cur = cand
        else:
            lines.append(cur)
            cur = w
    lines.append(cur)
    return lines


def _render_article_pages(
    doc: pymupdf.Document,
    fonts: _FontKit,
    art: Article,
    links: list[tuple[int, pymupdf.Rect, int]],
    page_sources: dict[int, str],
    *,
    max_pages: int = 2,
) -> int:
    """Paginate an article cleanly across 1..max_pages with broadsheet serif typography."""
    sec_label, accent = _SECTION_LABELS.get(art.section, (art.section.title(), DARK_GRAY))
    first_page = doc.new_page(width=W, height=H)
    start_pno = first_page.number
    page_sources[start_pno] = art.link
    _page_header(first_page, fonts, f"{sec_label.upper()}  —  {art.source}", accent, links)

    # Title block
    title_lines = _wrap_lines(art.title, fonts, "serif_b", 16.5, W - 72)
    y = 60.0
    for tl in title_lines[:3]:
        first_page.insert_text((36, y), tl, fontsize=16.5, fontname=fonts.name("serif_b"), color=BLACK)
        y += 20.5
    if art.published:
        first_page.insert_text((36, y - 4), art.published, fontsize=8.5, fontname=fonts.name("sans"), color=MID_GRAY)
        y += 10.0
    first_page.draw_line((36, y), (W - 36, y), color=LIGHT_GRAY, width=0.6)
    y += 18.0

    page = first_page
    pages_used = 1
    body_size = 10.4
    line_step = 15.2
    para_gap = 7.5
    bottom_y = H - 42.0
    max_w = W - 72.0
    truncated = False

    for para in art.paragraphs:
        lines = _wrap_lines(para, fonts, "serif", body_size, max_w)
        for line in lines:
            if y > bottom_y:
                if pages_used >= max_pages:
                    truncated = True
                    break
                page = doc.new_page(width=W, height=H)
                pages_used += 1
                page_sources[page.number] = art.link
                _page_header(page, fonts, f"{sec_label.upper()}  —  {art.source} (cont.)", accent, links)
                y = 58.0
            page.insert_text((36, y), line, fontsize=body_size, fontname=fonts.name("serif"), color=BLACK)
            y += line_step
        if truncated:
            break
        y += para_gap

    if truncated:
        page.insert_text((36, min(y + 4, H - 32)), "[Continued online — see source URL below]", fontsize=8.2, fontname=fonts.name("serif_i"), color=MID_GRAY)

    return start_pno


def _draw_sudoku_grid(page: pymupdf.Page, fonts: _FontKit, puzzle: list[list[int]], x0: float, y0: float, cell: float, *, show_all: bool = False) -> None:
    size = cell * 9
    for i in range(10):
        w = 1.8 if i % 3 == 0 else 0.5
        c = BLACK if i % 3 == 0 else MID_GRAY
        page.draw_line((x0 + i * cell, y0), (x0 + i * cell, y0 + size), color=c, width=w)
        page.draw_line((x0, y0 + i * cell), (x0 + size, y0 + i * cell), color=c, width=w)

    fs = cell * 0.56
    for r in range(9):
        for c in range(9):
            v = puzzle[r][c]
            if v:
                s = str(v)
                tw = fonts.width(s, "sans_b", fs)
                tx = x0 + c * cell + (cell - tw) / 2.0
                ty = y0 + r * cell + cell * 0.72
                page.insert_text((tx, ty), s, fontsize=fs, fontname=fonts.name("sans_b"), color=BLACK if not show_all else BLUE)


def _draw_crossword_grid(page: pymupdf.Page, fonts: _FontKit, xw: CrosswordPuzzle, x0: float, y0: float, cell: float, *, show_answers: bool = False) -> None:
    for r in range(xw.size):
        for c in range(xw.size):
            rect = pymupdf.Rect(x0 + c * cell, y0 + r * cell, x0 + (c + 1) * cell, y0 + (r + 1) * cell)
            ch = xw.grid[r][c]
            if ch == "#":
                page.draw_rect(rect, color=BLACK, fill=(0.15, 0.15, 0.15), width=0.6)
            else:
                page.draw_rect(rect, color=BLACK, fill=(1, 1, 1), width=0.6)
                num = xw.numbers.get((r, c))
                if num is not None:
                    page.insert_text((rect.x0 + 2.5, rect.y0 + 8.5), str(num), fontsize=6.8, fontname=fonts.name("sans_b"), color=DARK_GRAY)
                if show_answers:
                    fs = cell * 0.55
                    tw = fonts.width(ch, "sans_b", fs)
                    page.insert_text((rect.x0 + (cell - tw) / 2, rect.y0 + cell * 0.76), ch, fontsize=fs, fontname=fonts.name("sans_b"), color=BLUE)


def build_newspaper(
    settings: Settings,
    store: NotesStore,
    *,
    issue_date: dt.date | None = None,
    skip_feeds: bool = False,
    record_history: bool = True,
) -> Path:
    """Compile today's Morning Edition PDF (540x720 pt) atomically and return its path."""
    today = issue_date or dt.date.today()
    cfg: dict[str, Any] = {}
    if settings.feeds_config_path.is_file():
        cfg = tomllib.loads(settings.feeds_config_path.read_text(encoding="utf-8"))

    np_cfg = cfg.get("newspaper", {})
    title = str(np_cfg.get("title") or "Morning Edition")
    sudoku_diff = str(np_cfg.get("sudoku_difficulty") or "medium")
    xword_size = int(np_cfg.get("crossword_size", 9))
    max_pages_per_article = int(np_cfg.get("max_pages_per_article", 2))
    section_counts = cfg.get("sections", {"devotional": 1, "ai": 1, "systems": 1, "music": 1, "bonus": 1})

    seen = store.seen_article_urls()
    articles = (
        []
        if skip_feeds
        else fetch_section_articles(
            cfg.get("feeds", []),
            section_counts,
            seen_urls=seen,
            issue_date=today,
        )
    )
    weather = (
        ""
        if skip_feeds
        else _fetch_weather(
            os.environ.get("RM_WEATHER_LAT") or str(np_cfg.get("weather_lat") or ""),
            os.environ.get("RM_WEATHER_LON") or str(np_cfg.get("weather_lon") or ""),
            os.environ.get("RM_WEATHER_LABEL") or str(np_cfg.get("weather_label") or ""),
        )
    )

    seed_starter_german_cards(store)
    due_cards = get_due_cards(store, deck="german", limit=6)
    recent_reviews = get_recent_reviews(store, limit=2)
    sudoku = generate_sudoku(today, difficulty=sudoku_diff)
    xword = generate_crossword(today, size=xword_size)

    fonts = _FontKit()
    doc = pymupdf.open()
    links: list[tuple[int, pymupdf.Rect, int]] = []
    toc_entries: list[tuple[str, tuple[float, float, float], str, int]] = []
    page_sources: dict[int, str] = {}

    # Reserve Page 0 for Front Page
    doc.new_page(width=W, height=H)

    # Curated Articles (Devotional -> Technical AI -> Systems/Embedded -> Classical Music -> Bonus)
    for art in articles:
        sec_label, accent = _SECTION_LABELS.get(art.section, (art.section.title(), DARK_GRAY))
        pno = _render_article_pages(doc, fonts, art, links, page_sources, max_pages=max_pages_per_article)
        toc_entries.append((f"{sec_label} · {art.source}", accent, art.title, pno))

    # German Corner Page
    gp = doc.new_page(width=W, height=H)
    toc_entries.append(("German Corner", GREEN, "Graded Feedback & Daily SRS Drill", gp.number))
    _page_header(gp, fonts, "GERMAN CORNER  —  Review & Output", GREEN, links)
    y = 54.0

    if recent_reviews:
        gp.insert_text((36, y), "Recent Graded Corrections", fontsize=10.5, fontname=fonts.name("sans_b"), color=RED)
        y += 12
        rev = recent_reviews[0]
        box = pymupdf.Rect(36, y, W - 36, y + 124)
        gp.draw_rect(box, color=RED, fill=RED_BG, width=0.7)
        summary_lines = [f"{rev['notebook_name']} p.{rev['page_number']}: {rev['summary']}"]
        for err in rev.get("errors", [])[:4]:
            summary_lines.append(
                f"• [{err.get('type', '')}] {err.get('written', '')} → {err.get('corrected', '')} ({err.get('explanation', '')})"
            )
        gp.insert_textbox(
            pymupdf.Rect(44, y + 6, W - 44, y + 120),
            "\n".join(summary_lines),
            fontsize=8.5,
            fontname=fonts.name("sans"),
            color=BLACK,
        )
        y += 136

    gp.insert_text((36, y), "Today's Spaced-Repetition Drill", fontsize=10.5, fontname=fonts.name("sans_b"), color=BLUE)
    gp.insert_text((216, y), "(blue = der  |  red = die  |  green = das)", fontsize=8.5, fontname=fonts.name("sans"), color=DARK_GRAY)
    y += 18
    for i, card in enumerate(due_cards, start=1):
        gp.insert_text((36, y + 10), f"{i}. {card['front']}", fontsize=9.8, fontname=fonts.name("sans_b"), color=BLACK)
        gp.draw_line((44, y + 36), (W - 36, y + 36), color=MID_GRAY, width=0.6)
        gp.draw_line((44, y + 58), (W - 36, y + 58), color=LIGHT_GRAY, width=0.5)
        y += 72
        if y > H - 90:
            break

    # Sudoku Page
    sp = doc.new_page(width=W, height=H)
    toc_entries.append(("Daily Puzzle", BLUE, f"9×9 Sudoku ({sudoku.difficulty.title()})", sp.number))
    _page_header(sp, fonts, f"DAILY SUDOKU  —  {sudoku.difficulty.title()}", BLUE, links)
    cell = 48.0
    gx0 = (W - cell * 9) / 2.0
    _draw_sudoku_grid(sp, fonts, sudoku.puzzle, gx0, 72.0, cell)
    sp.insert_text((36, 536), "Scratch / Pencil Marks:", fontsize=9, fontname=fonts.name("sans_b"), color=DARK_GRAY)
    sp.draw_rect(pymupdf.Rect(36, 544, W - 36, H - 36), color=LIGHT_GRAY, width=0.6)

    # Crossword Page
    xp = doc.new_page(width=W, height=H)
    toc_entries.append(("Daily Puzzle", BLUE, f"Themed Crossword ({xword.size}×{xword.size})", xp.number))
    _page_header(xp, fonts, "DAILY CROSSWORD  —  Music, German, Embedded & More", BLUE, links)
    xcell = 33.0
    xx0 = (W - xcell * xword.size) / 2.0
    _draw_crossword_grid(xp, fonts, xword, xx0, 52.0, xcell, show_answers=False)

    cy = 52.0 + xcell * xword.size + 20.0
    xp.insert_text((36, cy), "ACROSS", fontsize=9.5, fontname=fonts.name("sans_b"), color=BLUE)
    xp.insert_text((W / 2 + 8, cy), "DOWN", fontsize=9.5, fontname=fonts.name("sans_b"), color=RED)
    ay = cy + 12
    for cl in xword.across:
        xp.insert_textbox(
            pymupdf.Rect(36, ay, W / 2 - 8, ay + 28),
            f"{cl.number}. {cl.clue} ({len(cl.answer)})",
            fontsize=8.1,
            fontname=fonts.name("sans"),
            color=BLACK,
        )
        ay += 24
    dy = cy + 12
    for cl in xword.down:
        xp.insert_textbox(
            pymupdf.Rect(W / 2 + 8, dy, W - 36, dy + 28),
            f"{cl.number}. {cl.clue} ({len(cl.answer)})",
            fontsize=8.1,
            fontname=fonts.name("sans"),
            color=BLACK,
        )
        dy += 24

    # Final Page: Answer Key
    ap = doc.new_page(width=W, height=H)
    toc_entries.append(("Answer Key", DARK_GRAY, "Sudoku, Crossword & German SRS Answers", ap.number))
    _page_header(ap, fonts, "ANSWER KEY", DARK_GRAY, links)
    ap.insert_text((36, 56), "Sudoku Solution", fontsize=9.5, fontname=fonts.name("sans_b"), color=BLUE)
    _draw_sudoku_grid(ap, fonts, sudoku.solution, 36.0, 64.0, 22.0, show_all=True)

    ap.insert_text((274, 56), "Crossword Solution", fontsize=9.5, fontname=fonts.name("sans_b"), color=BLUE)
    _draw_crossword_grid(ap, fonts, xword, 274.0, 64.0, 22.0, show_answers=True)

    ap.insert_text((36, 296), "German SRS Answers", fontsize=10, fontname=fonts.name("sans_b"), color=GREEN)
    ay2 = 314.0
    for i, card in enumerate(due_cards, start=1):
        line = f"{i}. {card['back']}" + (f"  —  {card['notes']}" if card.get("notes") else "")
        ap.insert_textbox(pymupdf.Rect(36, ay2, W - 36, ay2 + 34), line, fontsize=9, fontname=fonts.name("sans"), color=BLACK)
        ay2 += 32

    # Populate Front Page (Page 0)
    front_p = doc[0]
    fonts.bind(front_p)
    front_p.draw_line((36, 34), (W - 36, 34), color=BLACK, width=2.4)
    front_p.draw_line((36, 38), (W - 36, 38), color=BLACK, width=0.6)
    front_p.insert_text((36, 72), title.upper(), fontsize=26, fontname=fonts.name("serif_b"), color=BLACK)
    date_str = today.strftime("%A, %B %d, %Y")
    front_p.insert_text((36, 92), date_str, fontsize=10.5, fontname=fonts.name("sans"), color=DARK_GRAY)
    if weather:
        front_p.insert_text((36, 108), weather, fontsize=9.0, fontname=fonts.name("sans_b"), color=BLUE)
        line_y = 120.0
    else:
        line_y = 104.0
    front_p.draw_line((36, line_y), (W - 36, line_y), color=BLACK, width=1.0)

    # Focus protocol card
    prompt_txt = _FOCUS_PROMPTS[today.toordinal() % len(_FOCUS_PROMPTS)]
    pbox = pymupdf.Rect(36, line_y + 12, W - 36, line_y + 62)
    front_p.draw_rect(pbox, color=BLUE, fill=WARM_BG, width=0.75)
    front_p.insert_text((46, line_y + 27), "DAILY FOCUS PROTOCOL", fontsize=8.0, fontname=fonts.name("sans_b"), color=BLUE)
    front_p.insert_textbox(pymupdf.Rect(46, line_y + 32, W - 46, line_y + 58), prompt_txt, fontsize=9.2, fontname=fonts.name("serif_i"), color=BLACK)

    # Hyperlinked Table of Contents
    toc_y = line_y + 82
    front_p.insert_text((36, toc_y), "TODAY'S EDITION (Tap any row to jump)", fontsize=9.0, fontname=fonts.name("sans_b"), color=DARK_GRAY)
    ty = toc_y + 12
    row_h = 42.0
    gap = 7.0
    for section_str, accent, item_title, target_pno in toc_entries:
        if ty + row_h > H - 30:
            break
        row_rect = pymupdf.Rect(36, ty, W - 36, ty + row_h)
        front_p.draw_rect(row_rect, color=LIGHT_GRAY, fill=FAINT_GRAY, width=0.5)
        front_p.draw_rect(pymupdf.Rect(36, ty, 40, ty + row_h), color=accent, fill=accent, width=0)
        front_p.insert_text((48, ty + 14), section_str.upper()[:58], fontsize=7.5, fontname=fonts.name("sans_b"), color=accent)
        short_title = textwrap.shorten(item_title, width=66, placeholder="…")
        front_p.insert_text((48, ty + 31), short_title, fontsize=10.0, fontname=fonts.name("serif_b"), color=BLACK)
        pnum = f"p.{target_pno + 1}"
        pw = fonts.width(pnum, "sans_b", 9.0)
        front_p.insert_text((W - 44 - pw, ty + 25), pnum, fontsize=9.0, fontname=fonts.name("sans_b"), color=DARK_GRAY)
        links.append((0, row_rect, target_pno))
        ty += row_h + gap

    # Footers & hyperlinks
    total_pages = len(doc)
    for pno in range(1, total_pages):
        _page_footer(doc[pno], fonts, pno + 1, total_pages, page_sources.get(pno, ""))

    for pno, rect, target_page in links:
        doc[pno].insert_link({"kind": pymupdf.LINK_GOTO, "from": rect, "page": target_page})

    settings.newspaper_dir.mkdir(parents=True, exist_ok=True)
    out_path = settings.newspaper_dir / f"{today.isoformat()}-morning-edition.pdf"
    tmp_path = out_path.with_suffix(".pdf.tmp")
    doc.save(tmp_path, deflate=True)
    doc.close()
    os.replace(tmp_path, out_path)

    if record_history and articles:
        store.record_newspaper_articles(
            today.isoformat(),
            [(a.link, a.title, a.source) for a in articles if a.link],
        )
    return out_path
