# remarkable-hub

Local-first sync, XDNA 2 NPU vision OCR, hybrid note search, MCP server, German SRS loop, daily Morning Edition newspaper, live whiteboard bridge, and Linux `uinput` screenless graphics-tablet bridge between a **reMarkable Paper Pro** and a Linux hub host over Tailscale.

> **First time reviewing?** Start with [docs/REVIEW.md](docs/REVIEW.md) and copy [`.env.example`](.env.example) to `.env`.

## Architecture

```text
Paper Pro (100.64.0.10)                        hub-host (100.64.0.11)
  • Tailscale SSH + rsync  ───────────────►  rm-hub-sync.timer (15 min)
  • goMarkableStream :2001 ───────────────►  flm-ocr.service (XDNA 2 NPU, ~3.5s/page)
  • rmfakecloud-proxy      ◄───────────────  rmfakecloud.service + rmapi (zero restart)
  • /dev/input/event2      ───────────────►  rm-hub pad (/dev/uinput graphics tablet)
                                              ├── SQLite (FTS5 + sqlite-vec + SM-2 SRS)
                                              └── rm-hub-mcp.service (:8765)
                                                        ▲
                                                        │ Tailscale HTTP MCP
                                              laptop (100.64.0.12) — Antigravity & OpenCode
```

## Docs

| File | What's inside |
|---|---|
| [docs/REVIEW.md](docs/REVIEW.md) | Morning review checklist, running services, and quick toggles |
| [docs/rmfakecloud-setup.md](docs/rmfakecloud-setup.md) | Zero-restart `rmfakecloud` + `rmapi` + Paper Pro proxy setup |
| [docs/focus-and-learning.md](docs/focus-and-learning.md) | Attention-span recovery protocol & evidence-based learning methods |
| [docs/notebooks-and-keys.md](docs/notebooks-and-keys.md) | Paper Pro color keys, layer stack, and daily notebook templates |
| [docs/architecture.md](docs/architecture.md) | Sync, NPU/iGPU inference, devotional/RSS feeds, MCP, live whiteboard |
| [docs/backlog.md](docs/backlog.md) | Future drills & ideas kept out of the active workflow |
| [staged/SOURCES.md](staged/SOURCES.md) | Catalog of 14 staged PDFs, 2 StarDict dictionaries & open textbook links |

## Quick Commands (`~/c/remarkable-hub`)

```bash
cp .env.example .env                    # Configure local Tailscale hosts & weather
uv run rm-hub sync                      # Pull xochitl over Tailscale SSH
uv run rm-hub index --sync              # Sync -> render -> NPU OCR -> embed
uv run rm-hub search "query"            # Hybrid FTS5 + semantic search (EN & DE)
uv run rm-hub german grade              # Grade German Practice notes -> SRS cards
uv run rm-hub newspaper --push          # Build & push today's Morning Edition
uv run rm-hub puzzles --crosswords 1 --sudokus 1 --push  # Build & push puzzle book
uv run rm-hub push <file.pdf> --folder "Practice" --queue   # Delivers now or on next wake
uv run rm-hub outbox [list|flush]       # Inspect/flush queued PDFs
uv run rm-hub watch                     # Tailscale wake watcher (runs via rm-hub-watch.service)
uv run rm-hub whiteboard --start        # Grab live goMarkableStream frame + VLM summary
uv run rm-hub pad                       # Basic SSH uinput bridge (for full Pad Mode + Hyprland window lock, see rmpad below)
uv run pytest -v                        # Run test suite
```

## Companion Apps

| Repo | Purpose |
|---|---|
| [jadonwb/rmpad](https://github.com/jadonwb/rmpad) | Native reMarkable **Pad Mode** AppLoad/Vellum app (blank/dot/grid canvas, stylus-only `EVIOCGRAB`, Marker Plus eraser) + Linux `/dev/uinput` graphics-tablet bridge with live Hyprland window locking |
| [jadonwb/rmhub](https://github.com/jadonwb/rmhub) | Native Omarchy Qt Quick desktop client for `rmfakecloud` (library browser, drag-and-drop upload, in-app PDF/EPUB viewer) and `goMarkableStream` Live Mirror |
| [jadonwb/sketch](https://github.com/jadonwb/sketch) | Standalone Omarchy Qt Quick canvas, image, and PDF annotator supporting Wayland `wp_tablet_v2` styluses (pressure & eraser), custom colors, and PNG export |
