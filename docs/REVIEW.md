# Morning Review Checklist

Everything below is built, tested, and committed on `hub-host`
(`~/c/remarkable-hub/`). Your live Paper Pro was left untouched overnight so
nothing restarted unexpectedly while you slept.

---

## 1. What's Already Running

| Service / Config                                       | Host                    | Status                                        |
| ------------------------------------------------------ | ----------------------- | --------------------------------------------- |
| `flm-ocr.service` (`qwen3vl-it:4b` on XDNA 2 NPU)      | `hub-host:52625`            | Running (~3.5s/page OCR)                      |
| `lemond.service` (`Qwen3-VL-8B-Instruct-GGUF` on iGPU) | `hub-host:13305`            | Running (automatic OCR fallback)              |
| `rm-hub-mcp.service` (Tailscale HTTP MCP)              | `100.64.0.11:8765/mcp` | Running (verified HTTP 200 from `laptop`)     |
| `rm-hub-sync.timer` (incremental sync + OCR every 15m) | `hub-host`                  | Active (18/18 active pages indexed)           |
| `remarkable` remote MCP                                | `laptop`                | Wired via chezmoi into Antigravity & OpenCode |

---

## 2. Things to Inspect Today

1. **Preview today's Morning Edition PDF** (15 pages — configured city weather,
   Lutheran Witness devotional, Hugging Face technical AI, Chips and Cheese
   hardware, Piano Street classical, Stronger By Science, German Corner, 9×9
   Sudoku, 9×9 themed Crossword, Answer Key):
   ```bash
   # From hub-host (or scp to laptop)
   ls -lh ~/c/remarkable-hub/data/newspaper/2026-12-03-morning-edition.pdf
   ```
2. **Inspect staged templates & scores (`~/c/remarkable-hub/staged/`):**
   - `handwriting/`: Seyès ruled, Italic practice, Words & Spelling Log, Feynman
     Recap Workbook
   - `music/`: Grand Staff, Ear-Training Log, Lead Sheet, Circle of Fifths
     Reference, 4 Bach LilyPond scores
   - `german/`: German Daily Journal, Article & Case Cheat Sheet, FreeDict
     `deu-eng` + `eng-deu` StarDict dicts for KOReader
3. **Customize feeds if desired:** Edit `~/c/remarkable-hub/feeds.toml`
   (comments explain each section).

---

## 3. Four Optional Toggles When Ready

1. **Pin `xrt` on `hub-host`** so `pacman -Syu` doesn't bump `xrt` back to `2.25.0`
   before `xrt-plugin-amdxdna` catches up:
   - Uncomment/add `IgnorePkg = xrt` under `[options]` in `/etc/pacman.conf`.
2. **Push today's Morning Edition to your Paper Pro & turn on the 5:30 AM daily
   timer:**
   ```bash
   cd ~/c/remarkable-hub
   uv run rm-hub newspaper --push
   systemctl --user enable --now rm-hub-newspaper.timer
   ```
3. **Push starter templates** (pick only 2–3 to start so the tablet stays
   uncluttered):
   ```bash
   uv run rm-hub push staged/german/german-daily-journal.pdf --folder "Practice"
   uv run rm-hub push staged/german/german-article-and-case-reference.pdf --folder "Practice"
   uv run rm-hub push staged/music/ear-training-transcription-log.pdf --folder "Practice"
   ```
4. **Test live whiteboard capture** (with your Paper Pro awake on a blank
   sheet):
   ```bash
   uv run rm-hub whiteboard --start
   ```
   Or ask any agent on `laptop` to call `capture_live_whiteboard` while you
   sketch!
