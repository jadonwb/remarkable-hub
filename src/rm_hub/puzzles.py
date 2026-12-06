"""Deterministic daily puzzle generators (9x9 Sudoku + themed Mini Crossword) for Paper Pro."""

from __future__ import annotations

import datetime as dt
import random
from dataclasses import dataclass


@dataclass(frozen=True)
class SudokuPuzzle:
    difficulty: str
    puzzle: list[list[int]]
    solution: list[list[int]]


def _sudoku_valid(board: list[list[int]], r: int, c: int, v: int) -> bool:
    for i in range(9):
        if board[r][i] == v or board[i][c] == v:
            return False
    br, bc = (r // 3) * 3, (c // 3) * 3
    for dr in range(3):
        for dc in range(3):
            if board[br + dr][bc + dc] == v:
                return False
    return True


def _fill_sudoku(board: list[list[int]], rng: random.Random) -> bool:
    for r in range(9):
        for c in range(9):
            if board[r][c] == 0:
                nums = list(range(1, 10))
                rng.shuffle(nums)
                for v in nums:
                    if _sudoku_valid(board, r, c, v):
                        board[r][c] = v
                        if _fill_sudoku(board, rng):
                            return True
                        board[r][c] = 0
                return False
    return True


def _count_solutions(board: list[list[int]], limit: int = 2) -> int:
    best: tuple[int, int, list[int]] | None = None
    for r in range(9):
        for c in range(9):
            if board[r][c] == 0:
                cands = [v for v in range(1, 10) if _sudoku_valid(board, r, c, v)]
                if not cands:
                    return 0
                if best is None or len(cands) < len(best[2]):
                    best = (r, c, cands)
                    if len(cands) == 1:
                        break
        if best is not None and len(best[2]) == 1:
            break
    if best is None:
        return 1
    r, c, cands = best
    total = 0
    for v in cands:
        board[r][c] = v
        total += _count_solutions(board, limit - total)
        board[r][c] = 0
        if total >= limit:
            return total
    return total


def generate_sudoku(seed_date: dt.date, difficulty: str = "medium") -> SudokuPuzzle:
    """Generate a guaranteed unique-solution 9x9 Sudoku seeded by calendar date."""
    rng = random.Random(f"sudoku-{seed_date.isoformat()}-{difficulty}")
    board = [[0] * 9 for _ in range(9)]
    _fill_sudoku(board, rng)
    solution = [row[:] for row in board]

    target_clues = {"easy": 38, "medium": 31, "hard": 26}.get(difficulty, 31)
    cells = [(r, c) for r in range(9) for c in range(9)]
    rng.shuffle(cells)

    clues = 81
    puzzle = [row[:] for row in solution]
    for r, c in cells:
        if clues <= target_clues:
            break
        saved = puzzle[r][c]
        puzzle[r][c] = 0
        check = [row[:] for row in puzzle]
        if _count_solutions(check, limit=2) == 1:
            clues -= 1
        else:
            puzzle[r][c] = saved

    return SudokuPuzzle(difficulty=difficulty, puzzle=puzzle, solution=solution)


@dataclass(frozen=True)
class CrosswordClue:
    number: int
    direction: str  # "across" | "down"
    row: int
    col: int
    answer: str
    clue: str


@dataclass(frozen=True)
class CrosswordPuzzle:
    size: int
    grid: list[list[str]]  # "#" for black square, uppercase letter for solution
    numbers: dict[tuple[int, int], int]
    across: list[CrosswordClue]
    down: list[CrosswordClue]


# Curated clue bank spanning Music Theory, German, Systems/CS, and General Knowledge
_CLUE_BANK: list[tuple[str, str]] = [
    ("TONIC", "Home pitch or scale degree 1 in a key"),
    ("CHORD", "Three or more pitches sounded together"),
    ("TRIAD", "Three-note chord built in stacked thirds"),
    ("SCALE", "Ordered sequence of pitches within an octave"),
    ("TEMPO", "Speed of the musical pulse"),
    ("MODES", "Dorian, Phrygian, Lydian, and siblings"),
    ("CADENCE", "Harmonic punctuation ending a phrase"),
    ("FORTE", "Musical dynamic marking meaning loud"),
    ("PIANO", "Musical dynamic marking meaning soft"),
    ("SHARP", "Accidental raising a pitch by a semitone"),
    ("FLATS", "B-E-A-D-G-C-F order in key signatures"),
    ("STAFF", "Five horizontal lines for music notation"),
    ("CLEFS", "Treble and bass symbols fixing staff pitches"),
    ("METER", "Recurring pattern of strong and weak beats"),
    ("OCTAVE", "Interval of twelve semitones"),
    ("FUGUE", "Contrapuntal form mastered by J.S. Bach"),
    ("ARPEGGIO", "Notes of a chord played one after another"),
    ("DEUTSCH", "German language (in German)"),
    ("BUCH", "German neuter noun for 'book' (das ___)"),
    ("TISCH", "German masculine noun for 'table' (der ___)"),
    ("ZEIT", "German feminine noun for 'time' (die ___)"),
    ("HEUTE", "German word for 'today'"),
    ("MORGEN", "German word for 'morning' or 'tomorrow'"),
    ("LERNEN", "German verb 'to learn'"),
    ("LESEN", "German verb 'to read'"),
    ("DATIV", "German case always triggered by 'mit' and 'aus'"),
    ("WEIL", "German 'because' that sends the verb to the end"),
    ("MUSIK", "German feminine noun for 'music'"),
    ("KAFFEE", "Morning fuel (der ___)"),
    ("STADT", "German feminine noun for 'city'"),
    ("NACHT", "German feminine noun for 'night'"),
    ("CACHE", "Fast CPU memory hiding RAM latency"),
    ("STACK", "LIFO memory region holding call frames"),
    ("LEXER", "Compiler stage turning source text into tokens"),
    ("PARSE", "Build a syntax tree from a token stream"),
    ("BYTES", "Eight-bit addressable units of memory"),
    ("KERNEL", "Core OS layer managing hardware and processes"),
    ("LINUX", "Operating system running on hub-host and Paper Pro"),
    ("RSYNC", "Delta-transfer utility syncing xochitl over SSH"),
    ("MUTEX", "Lock preventing concurrent access to shared state"),
    ("PIPE", "Unix channel connecting stdout to stdin"),
    ("THREAD", "Lightweight execution context sharing an address space"),
    ("VECTOR", "Embedding array used for semantic search"),
    ("FOCUS", "Sustained single-thread attention"),
    ("HABIT", "Repeated daily routine wired into behavior"),
    ("INK", "What e-paper capsules simulate on screen"),
    ("PROSE", "Written language without metrical verse"),
    ("ETUDE", "Short musical composition designed for practice"),
    ("RHYTHM", "Placement of sounds and silences in time"),
    ("SONATA", "Classical multi-movement instrumental form"),
    ("MINOR", "Scale quality with a lowered third degree"),
    ("MAJOR", "Bright scale quality with formula W-W-H-W-W-W-H"),
    ("KEY", "Tonal center governing a piece of music"),
    ("BASS", "Lowest voice in four-part harmony"),
    ("ALTO", "Inner voice below soprano in SATB harmony"),
    ("TENOR", "Inner voice above bass in SATB harmony"),
    ("NOTE", "Single written pitch symbol"),
    ("REST", "Symbol marking measured silence in music"),
    ("SLUR", "Curved line indicating legato phrasing"),
    ("TIED", "Connected across a barline to extend duration"),
    ("BEAT", "Basic unit of time in a measure"),
    ("VIOLIN", "Four-string bowed instrument tuned G-D-A-E"),
    ("CHOPIN", "Romantic composer of nocturnes and ballades"),
    ("BACH", "Baroque master of the Well-Tempered Clavier"),
    ("MOZART", "Classical-era prodigy born in Salzburg"),
    ("BRAHMS", "German Romantic composer of four symphonies"),
    ("HAYDN", "Father of the symphony and string quartet"),
    ("LEGATO", "Smooth, connected articulation with no gaps"),
    ("BOWING", "Right-hand string technique shaping tone"),
    ("TIMBRE", "Tone color distinguishing violin from piano"),
    ("PEDAL", "Piano sustain mechanism pressed by foot"),
    ("NOCTURNE", "Lyrical evening piece for solo piano"),
    ("PRELUDE", "Introductory piece often paired with a fugue"),
    ("DMA", "Hardware block moving memory without CPU intervention"),
    ("UART", "Asynchronous serial transceiver in embedded systems"),
    ("RTOS", "Deterministic scheduler for microcontroller firmware"),
    ("GPIO", "General-purpose digital pin on a microcontroller"),
    ("SRAM", "Fast volatile on-chip memory needing no refresh"),
    ("IRQ", "Hardware signal preempting normal CPU execution"),
    ("SPI", "Full-duplex four-wire synchronous serial bus"),
    ("CLOCK", "Oscillator pacing synchronous digital logic"),
    ("SQUAT", "Foundational lower-body barbell compound lift"),
    ("BENCH", "Horizontal barbell press for chest and triceps"),
    ("PRESS", "Overhead barbell lift for shoulder strength"),
    ("TEMPO", "Controlled eccentric/concentric speed in lifting or music"),
    ("GHIBLI", "Japanese animation studio behind Spirited Away"),
    ("MANGA", "Japanese graphic novels often adapted into anime"),
    ("MECHA", "Anime genre centered on piloted giant robots"),
    ("GRACE", "Core Lutheran teaching: Sola ___"),
    ("FAITH", "Core Lutheran teaching: Sola Fide"),
    ("PSALM", "Sung Old Testament prayer book"),
    ("KLAVIER", "German neuter noun for 'piano' (das ___)"),
    ("GEIGE", "German feminine noun for 'violin' (die ___)"),
]


def generate_crossword(seed_date: dt.date, size: int = 9) -> CrosswordPuzzle:
    """Build a dense interlocking mini crossword seeded by calendar date."""
    rng = random.Random(f"xword-{seed_date.isoformat()}-{size}")
    words = [(w.upper(), c) for w, c in _CLUE_BANK if 3 <= len(w) <= size]

    best_grid: list[list[str]] = [["#"] * size for _ in range(size)]
    best_placed: list[tuple[int, int, str, str, str]] = []  # (r, c, dir, word, clue)

    for _attempt in range(30):
        grid = [[""] * size for _ in range(size)]
        placed: list[tuple[int, int, str, str, str]] = []
        used: set[str] = set()
        pool = words[:]
        rng.shuffle(pool)

        # Place seed word across near middle
        seed_candidates = [item for item in pool if len(item[0]) >= 5]
        if not seed_candidates:
            continue
        w0, c0 = seed_candidates[0]
        r0 = size // 2
        col0 = (size - len(w0)) // 2
        for i, ch in enumerate(w0):
            grid[r0][col0 + i] = ch
        placed.append((r0, col0, "across", w0, c0))
        used.add(w0)

        def can_place(word: str, r: int, c: int, direction: str) -> int:
            dr, dc = (0, 1) if direction == "across" else (1, 0)
            end_r, end_c = r + dr * (len(word) - 1), c + dc * (len(word) - 1)
            if r < 0 or c < 0 or end_r >= size or end_c >= size:
                return 0
            # Check cell immediately before and after word must be empty/edge
            pr, pc = r - dr, c - dc
            if 0 <= pr < size and 0 <= pc < size and grid[pr][pc] != "":
                return 0
            nr, nc = end_r + dr, end_c + dc
            if 0 <= nr < size and 0 <= nc < size and grid[nr][nc] != "":
                return 0

            intersections = 0
            for i, ch in enumerate(word):
                rr, cc = r + dr * i, c + dc * i
                cur = grid[rr][cc]
                if cur != "":
                    if cur != ch:
                        return 0
                    intersections += 1
                else:
                    # Perpendicular neighbors must be empty to avoid accidental adjacent words
                    for sr, sc in ((rr - dc, cc - dr), (rr + dc, cc + dr)):
                        if 0 <= sr < size and 0 <= sc < size and grid[sr][sc] != "":
                            return 0
            return intersections

        for _pass in range(3):
            for w, clue in pool:
                if w in used:
                    continue
                best_pos: tuple[int, int, int, str] | None = None
                for direction in ("down", "across"):
                    for r in range(size):
                        for c in range(size):
                            hits = can_place(w, r, c, direction)
                            if hits > 0 and (best_pos is None or hits > best_pos[0]):
                                best_pos = (hits, r, c, direction)
                if best_pos:
                    _, r, c, direction = best_pos
                    dr, dc = (0, 1) if direction == "across" else (1, 0)
                    for i, ch in enumerate(w):
                        grid[r + dr * i][c + dc * i] = ch
                    placed.append((r, c, direction, w, clue))
                    used.add(w)

        if len(placed) > len(best_placed):
            best_placed = placed
            best_grid = [[ch if ch else "#" for ch in row] for row in grid]

    # Assign standard crossword numbering
    starts = sorted({(r, c) for r, c, _, _, _ in best_placed})
    numbers: dict[tuple[int, int], int] = {pos: i + 1 for i, pos in enumerate(starts)}
    across: list[CrosswordClue] = []
    down: list[CrosswordClue] = []
    for r, c, direction, w, clue in best_placed:
        item = CrosswordClue(number=numbers[(r, c)], direction=direction, row=r, col=c, answer=w, clue=clue)
        if direction == "across":
            across.append(item)
        else:
            down.append(item)
    across.sort(key=lambda x: x.number)
    down.sort(key=lambda x: x.number)

    return CrosswordPuzzle(size=size, grid=best_grid, numbers=numbers, across=across, down=down)
