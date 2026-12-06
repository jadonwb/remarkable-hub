# System Architecture (`hub-host` ↔ Paper Pro ↔ `laptop`)

## 1. Tailnet Nodes

| Node         | Tailscale IP    | Role                                                                                                                                                          |
| ------------ | --------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `remarkable` | `100.64.0.10` | Paper Pro (`imx8mm-ferrari`, Linux 6.12 aarch64), Tailscale SSH (no keys/passwords), `rsync`, `reManager`, `KOReader`, `bettertoc`, `goMarkableStream v1.3.1` |
| `hub-host`       | `100.64.0.11`  | Ryzen AI Max+ 395 (Strix Halo), 128 GB unified RAM, **XDNA 2 NPU** (`/dev/accel/accel0`), Radeon 8060S iGPU (`/dev/kfd`)                                      |
| `laptop`     | `100.64.0.12`  | Daily laptop running Antigravity & OpenCode connected to `hub-host` MCP over Tailscale                                                                            |

---

## 2. Inference & OCR Pipeline

- **Primary (XDNA 2 NPU):** `flm-ocr.service` (`fastflowlm 1.0.14-1`) serving
  `qwen3vl-it:4b` on `127.0.0.1:52625/v1` (~3.5s/page, ultra-low power).
  - _Arch note:_ `xrt` is downgraded to `1:2.21.75-14` to match
    `xrt-plugin-amdxdna 1:2.21.75-2`. Pin `IgnorePkg = xrt` in
    `/etc/pacman.conf` until Arch rebuilds `xrt-plugin-amdxdna` for `2.25.x`.
- **Automatic Fallback (Radeon 8060S iGPU):** `lemond.service`
  (`lemonade-server 2026.48.3-1`) serving `Qwen3-VL-8B-Instruct-GGUF` on
  `127.0.0.1:13305/api/v1`. If `flm-ocr` is unreachable, `rm_hub` falls back to
  `lemond` automatically.
- **Sync:** Direct `rsync -az --delete` over Tailscale SSH
  (`root@remarkable:/home/root/.local/share/remarkable/xochitl/` →
  `data/xochitl/`). Leaves stock OS untouched and survives firmware updates
  (unlike `rmfakecloud`).
- **Rendering:** Parses OS 3.x `cPages` ordering, filters out trashed
  docs/ancestors and `bettertoc`'s `toc.rm`, patches `rmc` for Paper Pro
  `PenColor.HIGHLIGHT`, and composites `.rm` v6 strokes over `pymupdf`-rendered
  PDF pages via `rsvg-convert`.
- **Search & MCP:** Mirrors `~/c/personal-memory` — SQLite WAL + `FTS5` +
  `sqlite-vec` + `fastembed` (`paraphrase-multilingual-MiniLM-L12-v2`, 384-dim
  for English & German), merged via Reciprocal Rank Fusion. Exposed on
  `http://100.64.0.11:8765/mcp`.

---

## 3. Morning Edition Newspaper (`feeds.toml` → PDF → Paper Pro)

Compiled daily (`540 × 720 pt` = exact 3:4 Paper Pro native ratio) using
Liberation Serif / Sans Unicode TTF fonts, multi-page article pagination,
hype-filtering on AI/tech titles, cross-day URL deduplication
(`newspaper_history` table), and configured city weather (Open-Meteo).

- **Sleep-safe delivery (`data/outbox/` + `rm-hub-watch.service`):** At 5:30 AM,
  `rm-hub-newspaper.timer` builds the PDF and queues it in `data/outbox/`. If
  the Paper Pro is asleep, `rm-hub-watch.service` watches `hub-host`'s local
  `tailscaled` peer state (zero packets sent to the sleeping tablet) and flushes
  `data/outbox/` + runs an incremental sync within seconds of the tablet waking
  up.

### Lutheran Devotional Options Evaluated

| Option                             | Feed / Format                                            | Status in `feeds.toml`                                                     |
| ---------------------------------- | -------------------------------------------------------- | -------------------------------------------------------------------------- |
| **The Lutheran Witness (LCMS)**    | Full-text RSS (`witness.lcms.org/feed/`)                 | **Active (Primary)** — full essays & Gospel reflections                    |
| **Steadfast Lutherans**            | Full-text RSS (`steadfastlutherans.org/feed/`)           | **Active** — seasonal Advent/Lent devotionals & confessional pieces        |
| **Gottesdienst**                   | Full-text RSS (`gottesdienst.org/gottesblog?format=rss`) | **Active** — liturgical/confessional reflections                           |
| **WELS Daily Devotions**           | Short daily verse RSS (`wels.net/feed/`)                 | Available (RSS carries ~360-char snippet; full HTML blocks headless fetch) |
| **Lutheran Hour Ministries (LHM)** | Email / App / Podcast (`lhm.org/dailydevotions`)         | No open full-text RSS (Cloudflare 403 on web scrape)                       |
| **Portals of Prayer (CPH)**        | Print / Paid app                                         | No public RSS                                                              |
| **Higher Things**                  | Podcast / Website (`higherthings.org`)                   | Audio/podcast-focused rather than text RSS                                 |

### Other Active Sections in `feeds.toml`

- **Technical AI (hype-filtered):** Ahead of AI (Sebastian Raschka), Hugging
  Face Blog, Lilian Weng, Simon Willison
- **Systems, Embedded & Hardware:** Computer Enhance (Casey Muratori),
  Embedded.fm, Interrupt (Memfault), Chips and Cheese, LWN.net
- **Classical Music (Piano & Violin):** Violinist.com, Piano Street, The
  Cross-Eyed Pianist, Interlude
- **Rotating Bonus:** Stronger By Science (lifting), DW Deutsch (German news),
  Julia Evans

---

## 4. Live Whiteboard Workflow (Zero Manual Sync)

`goMarkableStream v1.3.1` is installed on the Paper Pro at
`/home/root/.vellum/bin/goMarkableStream`.

- **Start / capture:** `uv run rm-hub whiteboard --start` starts
  `goMarkableStream` bound strictly to your Paper Pro's Tailscale IP
  (`100.64.0.10:2001`), captures `/screenshot` directly to
  `data/whiteboard/live-<timestamp>.png`, and runs NPU VLM transcription into
  Markdown + Mermaid.
- **Desktop live mirror:** Open `https://100.64.0.10:2001` (or `http://` when
  started with `--start`) in a browser tile while sketching.
- **Agent tool:** Call `capture_live_whiteboard` via the `remarkable` MCP server
  during any coding session on `laptop` or `hub-host`.
