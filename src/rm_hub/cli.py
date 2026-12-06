"""CLI entrypoint for remarkable-hub."""

from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
from pathlib import Path

from .config import Settings, load_settings
from .german import get_due_cards, grade_pending_german_pages, review_card, seed_starter_german_cards
from .newspaper import build_newspaper
from .ocr import discover_model, ocr_image, write_markdown_note
from .outbox import enqueue_pdf, flush_outbox, list_pending
from .pad import run_pad_bridge
from .push import push_pdf_to_tablet
from .puzzle_books import build_puzzle_book
from .watch import watch_loop
from .render import render_page
from .store import NotesStore
from .sync import sync_xochitl
from .whiteboard import capture_live_frame
from .xochitl import DocumentEntry, scan_xochitl


def _filter_docs(docs: list[DocumentEntry], prefix: str | None) -> list[DocumentEntry]:
    if not prefix:
        return docs
    p = prefix.lower()
    return [d for d in docs if d.doc_uuid.lower().startswith(p) or p in d.name.lower()]


def _do_render(settings: Settings, store: NotesStore, *, doc_filter: str | None = None, force: bool = False) -> tuple[int, int]:
    docs = _filter_docs(scan_xochitl(settings.xochitl_dir), doc_filter)
    rendered = 0
    skipped = 0
    for d in docs:
        store.upsert_document(d)
        for p in d.annotated_pages:
            assert p.rm_sha256 is not None
            out = settings.renders_dir / d.doc_uuid / f"page-{p.page_number:04d}_{p.page_uuid[:8]}.png"
            existing = store.get_page_record(d.doc_uuid, p.page_uuid)
            if not force and existing and existing["rm_sha256"] == p.rm_sha256 and out.is_file():
                skipped += 1
                continue
            try:
                render_page(d, p, out)
                store.upsert_page_render(d, p, out)
                rendered += 1
            except Exception as exc:
                print(f"WARN render failed for {d.name} p.{p.page_number}: {exc}", file=sys.stderr, flush=True)
    return rendered, skipped


def _do_ocr(
    settings: Settings,
    store: NotesStore,
    *,
    doc_filter: str | None = None,
    model: str | None = None,
    force: bool = False,
) -> tuple[int, int]:
    docs = _filter_docs(scan_xochitl(settings.xochitl_dir), doc_filter)
    transcribed = 0
    skipped = 0
    for d in docs:
        for p in d.annotated_pages:
            assert p.rm_sha256 is not None
            rec = store.get_page_record(d.doc_uuid, p.page_uuid)
            if not rec or not rec.get("render_path") or not Path(rec["render_path"]).is_file():
                continue
            if not force and rec.get("ocr_sha256") == p.rm_sha256 and rec.get("ocr_text"):
                skipped += 1
                continue
            render_path = Path(rec["render_path"])
            try:
                text, used_model = ocr_image(render_path, d, p, settings, model=model)
            except Exception as exc:
                print(f"WARN OCR failed for {d.name} p.{p.page_number}: {exc}", file=sys.stderr, flush=True)
                continue
            md_path = write_markdown_note(
                settings.notes_dir,
                d,
                p,
                ocr_text=text,
                ocr_model=used_model,
                render_path=render_path,
            )
            store.save_page_ocr(
                d.doc_uuid,
                p.page_uuid,
                rm_sha256=p.rm_sha256,
                ocr_text=text,
                ocr_model=used_model,
                markdown_path=md_path,
                embed=True,
            )
            transcribed += 1
            print(f"OCR [{used_model}] {d.name} p.{p.page_number} -> {md_path}", flush=True)
    return transcribed, skipped


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="rm-hub", description="reMarkable Paper Pro local hub")
    parser.add_argument("--home", default=None, help="Override RM_HUB_HOME")
    sub = parser.add_subparsers(dest="cmd", required=True)

    sub.add_parser("sync", help="Mirror xochitl from reMarkable over Tailscale SSH")

    p_list = sub.add_parser("list", help="List active documents in mirrored xochitl")
    p_list.add_argument("--annotated", action="store_true", help="Only show annotated documents")

    p_render = sub.add_parser("render", help="Render changed .rm pages (+ PDF backgrounds) to PNG")
    p_render.add_argument("--doc", default=None, help="Filter by document UUID prefix or name")
    p_render.add_argument("--force", action="store_true", help="Re-render even if unchanged")

    p_ocr = sub.add_parser("ocr", help="Transcribe rendered pages via local VLM server")
    p_ocr.add_argument("--doc", default=None, help="Filter by document UUID prefix or name")
    p_ocr.add_argument("--model", default=None, help="Override OCR model name")
    p_ocr.add_argument("--base-url", default=None, help="Override OpenAI-compatible API base URL")
    p_ocr.add_argument("--force", action="store_true", help="Re-OCR even if unchanged")

    p_idx = sub.add_parser("index", help="Run full incremental pipeline: sync -> render -> OCR -> embed")
    p_idx.add_argument("--sync", action="store_true", help="Run rsync from tablet first")
    p_idx.add_argument("--no-ocr", action="store_true", help="Skip OCR step (render + catalog only)")
    p_idx.add_argument("--model", default=None, help="Override OCR model name")

    p_search = sub.add_parser("search", help="Hybrid FTS5 + semantic search across transcribed notes")
    p_search.add_argument("query", help="Search query")
    p_search.add_argument("--notebook", default=None)
    p_search.add_argument("--folder", default=None)
    p_search.add_argument("--limit", type=int, default=8)

    p_page = sub.add_parser("page", help="Show one indexed page")
    p_page.add_argument("doc", help="Document UUID or prefix")
    p_page.add_argument("page_number", type=int)

    p_ger = sub.add_parser("german", help="German notebook grading & SM-2 flashcards")
    ger_sub = p_ger.add_subparsers(dest="ger_cmd", required=True)
    p_gg = ger_sub.add_parser("grade", help="Grade ungraded German notebook pages")
    p_gg.add_argument("--notebook", default="german")
    p_gg.add_argument("--model", default=None)
    p_gg.add_argument("--force", action="store_true")
    p_gd = ger_sub.add_parser("due", help="List due German SRS cards")
    p_gd.add_argument("--limit", type=int, default=10)
    p_gr = ger_sub.add_parser("review", help="Record SM-2 review score (0..5) for a card")
    p_gr.add_argument("card_id")
    p_gr.add_argument("quality", type=int)

    p_news = sub.add_parser("newspaper", help="Build today's Morning Newspaper PDF (and optionally push to Paper Pro)")
    p_news.add_argument("--date", default=None, help="YYYY-MM-DD (default: today)")
    p_news.add_argument("--skip-feeds", action="store_true", help="Skip RSS fetch (offline test)")
    p_news.add_argument("--push", action="store_true", help="Push generated PDF to Paper Pro")
    p_news.add_argument("--folder", default="Newspaper")
    p_news.add_argument("--no-history", action="store_true", help="Do not record printed URLs in deduplication history")

    p_puz = sub.add_parser("puzzles", help="Build a multi-puzzle Paper Pro book (classic 15x15 crosswords + Sudokus)")
    p_puz.add_argument("--crosswords", type=int, default=5, help="Number of classic 15x15 crosswords")
    p_puz.add_argument("--sudokus", type=int, default=5, help="Number of 9x9 Sudokus")
    p_puz.add_argument("--days", default="Monday,Tuesday,Wednesday,Thursday", help="Comma-separated weekday difficulties")
    p_puz.add_argument("--folder", default="Puzzles", help="Target folder on Paper Pro")
    p_puz.add_argument("--push", action="store_true", help="Queue/push book to Paper Pro")
    p_puz.add_argument("--no-history", action="store_true", help="Do not record puzzle IDs in history")

    p_push = sub.add_parser("push", help="Push any local PDF onto Paper Pro over Tailscale SSH")
    p_push.add_argument("pdf", help="Path to PDF file")
    p_push.add_argument("--folder", default="Reading")
    p_push.add_argument("--name", default=None, help="Visible name on Paper Pro")
    p_push.add_argument("--no-restart", action="store_true", help="Do not restart xochitl")
    p_push.add_argument("--queue", action="store_true", help="Queue in outbox and deliver immediately if awake (or on next wake)")

    p_out = sub.add_parser("outbox", help="Inspect or flush queued PDFs waiting for tablet wake-up")
    p_out.add_argument("action", nargs="?", default="list", choices=["list", "flush"])

    p_watch = sub.add_parser("watch", help="Watch Tailscale peer state and deliver outbox + sync on tablet wake")
    p_watch.add_argument("--interval", type=float, default=5.0, help="Local tailscaled poll interval in seconds")
    p_watch.add_argument("--backoff", type=float, default=30.0, help="Retry interval when outbox pending & peer online")

    p_wb = sub.add_parser("whiteboard", help="Capture live frame from goMarkableStream on Paper Pro")
    p_wb.add_argument("--no-describe", action="store_true", help="Capture PNG without VLM summary")
    p_wb.add_argument("--start", action="store_true", help="Auto-start goMarkableStream on Paper Pro over Tailscale SSH if offline")

    p_pad = sub.add_parser("pad", help="Use Paper Pro as a screenless Linux uinput graphics tablet over SSH")
    p_pad.add_argument("--host", default=None, help="SSH target (default: RM_HOST, e.g. root@remarkable or root@10.11.99.1)")
    p_pad.add_argument("--device", default="/dev/input/event2", help="Remote stylus evdev path (default: /dev/input/event2)")
    p_pad.add_argument("--orientation", choices=["landscape", "landscape-cw", "portrait"], default="landscape")
    p_pad.add_argument("--verbose", action="store_true", help="Log stylus events to stdout")

    sub.add_parser("stats", help="Show database statistics")

    p_mcp = sub.add_parser("mcp", help="Run MCP server (stdio by default, or --http)")
    p_mcp.add_argument("--http", action="store_true", help="Serve Streamable HTTP instead of stdio")
    p_mcp.add_argument("--host", default="127.0.0.1")
    p_mcp.add_argument("--port", type=int, default=8765)

    args = parser.parse_args(argv)
    settings = load_settings(args.home)

    if args.cmd == "sync":
        res = sync_xochitl(settings)
        print(res.message)
        return 0 if res.ok else 1

    if args.cmd == "whiteboard":
        res = capture_live_frame(settings, describe=not args.no_describe, auto_start=args.start)
        print(json.dumps(res, indent=2))
        return 0 if res.get("ok") else 1

    if args.cmd == "pad":
        return run_pad_bridge(
            rm_host=args.host or settings.rm_host,
            device=args.device,
            orientation=args.orientation,
            verbose=args.verbose,
        )

    if args.cmd == "outbox":
        if args.action == "list":
            items = list_pending(settings)
            if not items:
                print("Outbox is empty.")
            for it in items:
                print(f"[{it.folder_name}] {it.visible_name} <- {it.pdf_path}")
            return 0
        res = flush_outbox(settings)
        print(json.dumps(res, indent=2))
        return 0 if res.get("ok") else 1

    if args.cmd == "watch":
        return watch_loop(settings, poll_s=args.interval, retry_backoff_s=args.backoff)

    if args.cmd == "push":
        if args.queue:
            job = enqueue_pdf(settings, Path(args.pdf).expanduser(), visible_name=args.name, folder_name=args.folder)
            res = flush_outbox(settings)
            if res.get("pushed"):
                print(f"Delivered {args.pdf} -> folder '{args.folder}'")
            else:
                print(f"Tablet asleep; queued {args.pdf} in outbox ({job.name}) for next wake.")
            return 0 if res.get("ok") else 1
        uid = push_pdf_to_tablet(
            settings,
            Path(args.pdf).expanduser(),
            visible_name=args.name,
            folder_name=args.folder,
            restart_ui=not args.no_restart,
        )
        print(f"Pushed {args.pdf} -> folder '{args.folder}' (uuid={uid})")
        return 0

    if args.cmd == "mcp":
        from .mcp_server import build_mcp_server

        server = build_mcp_server(db_path=settings.db_path)
        if args.http:
            import uvicorn
            from mcp.server.transport_security import TransportSecuritySettings

            app = server.streamable_http_app(
                host=args.host,
                transport_security=TransportSecuritySettings(
                    enable_dns_rebinding_protection=True,
                    allowed_hosts=[
                        f"{args.host}:*",
                        "hub-host:*",
                        "127.0.0.1:*",
                        "localhost:*",
                    ],
                ),
            )
            uvicorn.run(app, host=args.host, port=args.port)
        else:
            server.run(transport="stdio")
        return 0

    store = NotesStore(db_path=settings.db_path)
    try:
        if args.cmd == "list":
            docs = scan_xochitl(settings.xochitl_dir)
            for d in docs:
                store.upsert_document(d)
                if args.annotated and not d.annotated_pages:
                    continue
                folder = f"[{d.folder_path}] " if d.folder_path else ""
                print(f"{d.doc_uuid[:8]}  {d.doc_type:8s}  pages={len(d.annotated_pages):2d}/{len(d.pages):<4d}  {folder}{d.name}")
            return 0

        if args.cmd == "render":
            rendered, skipped = _do_render(settings, store, doc_filter=args.doc, force=args.force)
            print(f"Rendered {rendered} page(s), skipped {skipped} unchanged.")
            return 0

        if args.cmd == "ocr":
            if args.base_url:
                from dataclasses import replace
                settings = replace(
                    settings,
                    ocr_base_url=args.base_url.rstrip("/"),
                    ocr_model=args.model or settings.ocr_model,
                )
            transcribed, skipped = _do_ocr(settings, store, doc_filter=args.doc, model=args.model, force=args.force)
            print(f"Transcribed {transcribed} page(s), skipped {skipped} unchanged.")
            return 0

        if args.cmd == "index":
            if args.sync:
                res = sync_xochitl(settings)
                print(res.message)
                if not res.ok:
                    return 1
            rendered, skipped = _do_render(settings, store)
            print(f"Render: {rendered} updated, {skipped} unchanged.")
            if not args.no_ocr:
                model = args.model or discover_model(settings)
                if not model:
                    print(f"OCR skipped: inference server not running at {settings.ocr_base_url}")
                else:
                    tx, oskip = _do_ocr(settings, store, model=model)
                    print(f"OCR ({model}): {tx} transcribed, {oskip} unchanged.")
            embedded = store.embed_pending()
            if embedded:
                print(f"Embedded {embedded} page(s).")
            return 0

        if args.cmd == "german":
            if args.ger_cmd == "grade":
                res = grade_pending_german_pages(settings, store, notebook_filter=args.notebook, model=args.model, force=args.force)
                print(json.dumps(res, indent=2, ensure_ascii=False))
            elif args.ger_cmd == "due":
                seed_starter_german_cards(store)
                cards = get_due_cards(store, limit=args.limit)
                for c in cards:
                    print(f"[{c['id'][:8]}] {c['front']}  ->  {c['back']}")
            elif args.ger_cmd == "review":
                out = review_card(store, args.card_id, args.quality)
                print(json.dumps(out, indent=2, ensure_ascii=False))
            return 0

        if args.cmd == "puzzles":
            days = tuple(d.strip() for d in args.days.split(",") if d.strip())
            out_pdf, n_xw, n_su = build_puzzle_book(
                settings,
                store,
                crosswords=args.crosswords,
                sudokus=args.sudokus,
                days_of_week=days,
                record_history=not args.no_history,
            )
            print(f"Built puzzle book ({n_xw} crosswords, {n_su} Sudokus): {out_pdf} ({out_pdf.stat().st_size:,} bytes)")
            if args.push:
                title = f"Puzzle Book — {dt.date.today().strftime('%b %d')}"
                enqueue_pdf(settings, out_pdf, visible_name=title, folder_name=args.folder)
                res = flush_outbox(settings)
                if res.get("pushed"):
                    print(f"Delivered '{title}' to Paper Pro '{args.folder}'")
                elif res.get("offline"):
                    print(f"Paper Pro asleep; queued '{title}' in outbox for next wake.")
            return 0

        if args.cmd == "newspaper":
            issue_dt = dt.date.fromisoformat(args.date) if args.date else dt.date.today()
            out_pdf = build_newspaper(settings, store, issue_date=issue_dt, skip_feeds=args.skip_feeds, record_history=not args.no_history)
            print(f"Built morning newspaper: {out_pdf} ({out_pdf.stat().st_size:,} bytes)")
            if args.push:
                title = f"Morning Edition — {issue_dt.strftime('%b %d')}"
                enqueue_pdf(settings, out_pdf, visible_name=title, folder_name=args.folder)
                res = flush_outbox(settings)
                if res.get("pushed"):
                    print(f"Delivered '{title}' to Paper Pro '{args.folder}'")
                elif res.get("offline"):
                    print(f"Paper Pro asleep; queued '{title}' in outbox for automatic delivery on wake.")
                else:
                    print(f"Outbox flush warning: {res.get('errors')}", file=sys.stderr)
                    return 1
            return 0

        if args.cmd == "search":
            hits = store.search(args.query, notebook=args.notebook, folder=args.folder, limit=args.limit)
            if not hits:
                print("No matching notes found.")
                return 0
            for h in hits:
                print(f"[{h['score']:.4f}] {h['notebook_name']} p.{h['page_number']} ({h['doc_uuid'][:8]})")
                preview = " ".join(h["ocr_text"].split())[:200]
                print(f"  {preview}")
            return 0

        if args.cmd == "page":
            page = store.get_page(args.doc, args.page_number)
            if not page:
                print("Page not found.", file=sys.stderr)
                return 1
            print(json.dumps(page, indent=2))
            return 0

        if args.cmd == "stats":
            print(json.dumps(store.stats(), indent=2))
            return 0
    finally:
        store.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
