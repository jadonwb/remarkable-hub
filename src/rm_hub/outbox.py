"""Persistent outbox queue for delivering PDFs to the Paper Pro once awake."""

from __future__ import annotations

import json
import os
import re
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .config import Settings
from .push import push_pdf_to_tablet
from .sync import is_tablet_reachable, sync_xochitl


@dataclass(frozen=True)
class OutboxItem:
    job_path: Path
    pdf_path: Path
    visible_name: str
    folder_name: str
    replace_existing: bool
    created_at: int


def _slug(text: str) -> str:
    return re.sub(r"[^a-zA-Z0-9]+", "-", text.strip()).strip("-").lower()[:64] or "doc"


def enqueue_pdf(
    settings: Settings,
    pdf_path: Path,
    *,
    visible_name: str | None = None,
    folder_name: str = "Newspaper",
    replace_existing: bool = True,
) -> Path:
    """Atomically queue a PDF for delivery to the Paper Pro."""
    pdf = pdf_path.expanduser().resolve()
    if not pdf.is_file():
        raise FileNotFoundError(pdf)

    title = visible_name or pdf.stem
    settings.outbox_dir.mkdir(parents=True, exist_ok=True)
    # Deterministic filename per folder+title so re-enqueuing today's edition updates the pending job cleanly
    job_name = f"{_slug(folder_name)}__{_slug(title)}.json"
    job_path = settings.outbox_dir / job_name
    payload = {
        "pdf_path": str(pdf),
        "visible_name": title,
        "folder_name": folder_name,
        "replace_existing": replace_existing,
        "created_at": int(time.time() * 1000),
    }
    tmp = job_path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    os.replace(tmp, job_path)
    return job_path


def list_pending(settings: Settings) -> list[OutboxItem]:
    if not settings.outbox_dir.is_dir():
        return []
    items: list[OutboxItem] = []
    for jf in sorted(settings.outbox_dir.glob("*.json")):
        try:
            d = json.loads(jf.read_text(encoding="utf-8"))
            items.append(
                OutboxItem(
                    job_path=jf,
                    pdf_path=Path(d["pdf_path"]),
                    visible_name=str(d["visible_name"]),
                    folder_name=str(d["folder_name"]),
                    replace_existing=bool(d.get("replace_existing", True)),
                    created_at=int(d.get("created_at", 0)),
                )
            )
        except Exception:
            continue
    items.sort(key=lambda x: x.created_at)
    return items


def flush_outbox(settings: Settings, *, sync_after: bool = True) -> dict[str, Any]:
    """Deliver all queued PDFs if the Paper Pro is reachable; restarts xochitl at most once."""
    pending = list_pending(settings)
    if not pending:
        return {"ok": True, "offline": False, "pushed": 0, "remaining": 0, "errors": []}

    try:
        reachable = is_tablet_reachable(settings, timeout_s=5)
    except Exception:
        reachable = False

    if not reachable:
        return {
            "ok": True,
            "offline": True,
            "pushed": 0,
            "remaining": len(pending),
            "errors": [],
            "message": f"{settings.rm_host} asleep/offline; {len(pending)} PDF(s) remain queued in outbox",
        }

    # Pull latest metadata first so folder/title deduplication has current UUIDs
    try:
        sync_xochitl(settings)
    except Exception:
        pass

    pushed: list[dict[str, str]] = []
    errors: list[str] = []

    for item in pending:
        if not item.pdf_path.is_file():
            errors.append(f"Missing PDF for queued job {item.visible_name}: {item.pdf_path}")
            item.job_path.unlink(missing_ok=True)
            continue
        try:
            uid = push_pdf_to_tablet(
                settings,
                item.pdf_path,
                visible_name=item.visible_name,
                folder_name=item.folder_name,
                replace_existing=item.replace_existing,
                restart_ui=False,
            )
            item.job_path.unlink(missing_ok=True)
            pushed.append({"title": item.visible_name, "folder": item.folder_name, "uuid": uid})
        except Exception as exc:
            errors.append(f"{item.visible_name}: {exc}")

    ssh_pushed = [item for item in pushed if not str(item.get("uuid", "")).startswith("rmapi:")]
    if ssh_pushed:
        try:
            subprocess.run(
                ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10", settings.rm_host, "systemctl restart xochitl"],
                stdin=subprocess.DEVNULL,
                check=True,
                timeout=30,
            )
        except Exception as exc:
            errors.append(f"xochitl restart failed: {exc}")

        if sync_after:
            # Refresh local xochitl mirror so folder UUIDs & pushed doc UUIDs stay in sync
            try:
                sync_xochitl(settings)
            except Exception:
                pass

    remaining = len(list_pending(settings))
    return {
        "ok": len(errors) == 0,
        "offline": False,
        "pushed": len(pushed),
        "items": pushed,
        "remaining": remaining,
        "errors": errors,
    }
