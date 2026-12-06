"""Push PDFs onto the reMarkable Paper Pro via rmapi/rmfakecloud (zero xochitl restart) or SSH."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
import time
import uuid
from pathlib import Path

import pymupdf

from .config import Settings


def rmapi_configured() -> bool:
    """Return True if rmapi binary is installed and paired (~/.rmapi or ~/.config/rmapi/rmapi.conf)."""
    binary = shutil.which("rmapi") or str(Path.home() / ".local/bin/rmapi")
    if not Path(binary).is_file():
        return False
    return (Path.home() / ".rmapi").is_file() or (Path.home() / ".config/rmapi/rmapi.conf").is_file()


def push_pdf_via_rmapi(
    pdf_path: Path,
    *,
    visible_name: str | None = None,
    folder_name: str = "Puzzles",
    rmapi_host: str | None = None,
) -> str:
    """Upload PDF via ddvk/rmapi to rmfakecloud (or official cloud) with ZERO xochitl restart."""
    binary = shutil.which("rmapi") or str(Path.home() / ".local/bin/rmapi")
    if not Path(binary).is_file():
        raise FileNotFoundError("rmapi binary not found in PATH or ~/.local/bin/rmapi")

    env = os.environ.copy()
    host = rmapi_host or env.get("RMAPI_HOST") or "http://127.0.0.1:3000"
    env["RMAPI_HOST"] = host

    remote_folder = f"/{folder_name.strip('/')}" if folder_name.strip("/") else "/"
    if remote_folder != "/":
        subprocess.run(
            [binary, "mkdir", remote_folder],
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=30,
        )

    with tempfile.TemporaryDirectory(prefix="rmhub_rmapi_") as tmp:
        target_name = f"{visible_name}.pdf" if visible_name else pdf_path.name
        staged_pdf = Path(tmp) / target_name
        staged_pdf.write_bytes(pdf_path.read_bytes())

        # Remove existing same-name doc in folder if present so put updates cleanly
        stem = staged_pdf.stem
        subprocess.run(
            [binary, "rm", f"{remote_folder.rstrip('/')}/{stem}"],
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=30,
        )

        proc = subprocess.run(
            [binary, "put", str(staged_pdf), remote_folder],
            env=env,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=120,
        )
        if proc.returncode != 0:
            raise RuntimeError(f"rmapi put failed: {proc.stderr.strip() or proc.stdout.strip()}")

    return f"rmapi:{remote_folder.rstrip('/')}/{stem}"


def _find_folder_and_existing_doc(
    settings: Settings,
    folder_name: str,
    visible_name: str,
) -> tuple[str, bool, str | None]:
    folder_uuid: str | None = None
    existing_doc: str | None = None
    if settings.xochitl_dir.is_dir():
        metas: dict[str, dict] = {}
        for m in settings.xochitl_dir.glob("*.metadata"):
            try:
                metas[m.stem] = json.loads(m.read_text(encoding="utf-8"))
            except Exception:
                continue
        for uid, d in metas.items():
            if (
                d.get("type") == "CollectionType"
                and not d.get("deleted")
                and (d.get("parent") or "") == ""
                and d.get("visibleName") == folder_name
            ):
                folder_uuid = uid
                break
        if folder_uuid:
            for uid, d in metas.items():
                if (
                    d.get("type") == "DocumentType"
                    and not d.get("deleted")
                    and d.get("parent") == folder_uuid
                    and d.get("visibleName") == visible_name
                ):
                    existing_doc = uid
                    break
    if folder_uuid is None:
        return str(uuid.uuid4()), True, None
    return folder_uuid, False, existing_doc


def push_pdf_to_tablet(
    settings: Settings,
    pdf_path: Path,
    *,
    visible_name: str | None = None,
    folder_name: str = "Newspaper",
    replace_existing: bool = True,
    restart_ui: bool = True,
) -> str:
    """Upload PDF via rmapi (if configured, zero xochitl restart) or direct Tailscale SSH fallback."""
    if not pdf_path.is_file():
        raise FileNotFoundError(pdf_path)

    backend = os.environ.get("RM_UPLOAD_BACKEND", "auto").lower()
    if backend == "rmapi" or (backend == "auto" and rmapi_configured()):
        return push_pdf_via_rmapi(pdf_path, visible_name=visible_name, folder_name=folder_name)

    with pymupdf.open(pdf_path) as d:
        page_count = len(d)

    now_ms = str(int(time.time() * 1000))
    title = visible_name or pdf_path.stem
    folder_uuid, create_folder, existing_doc = _find_folder_and_existing_doc(settings, folder_name, title)
    doc_uuid = existing_doc if (replace_existing and existing_doc) else str(uuid.uuid4())

    with tempfile.TemporaryDirectory(prefix="rmhub_push_") as tmp:
        stage = Path(tmp)
        if create_folder:
            folder_meta = {
                "createdTime": now_ms,
                "lastModified": now_ms,
                "new": False,
                "parent": "",
                "pinned": False,
                "source": "",
                "type": "CollectionType",
                "visibleName": folder_name,
            }
            (stage / f"{folder_uuid}.metadata").write_text(json.dumps(folder_meta, indent=4), encoding="utf-8")
            (stage / f"{folder_uuid}.content").write_text("{}", encoding="utf-8")

        doc_meta = {
            "createdTime": now_ms,
            "lastModified": now_ms,
            "lastOpened": "0",
            "lastOpenedPage": 0,
            "new": True,
            "parent": folder_uuid,
            "pinned": False,
            "source": "",
            "type": "DocumentType",
            "visibleName": title,
        }
        doc_content = {
            "coverPageNumber": 0,
            "documentMetadata": {},
            "extraMetadata": {},
            "fileType": "pdf",
            "fontName": "",
            "formatVersion": 2,
            "lineHeight": -1,
            "orientation": "portrait",
            "pageCount": page_count,
            "pageTags": [],
            "sizeInBytes": str(pdf_path.stat().st_size),
            "tags": [],
            "textAlignment": "justify",
            "textScale": 1,
        }
        (stage / f"{doc_uuid}.metadata").write_text(json.dumps(doc_meta, indent=4), encoding="utf-8")
        (stage / f"{doc_uuid}.content").write_text(json.dumps(doc_content, indent=4), encoding="utf-8")
        (stage / f"{doc_uuid}.pagedata").write_text("\n" * page_count, encoding="utf-8")
        (stage / f"{doc_uuid}.pdf").write_bytes(pdf_path.read_bytes())

        remote_dst = f"{settings.rm_host}:{settings.rm_remote_xochitl.rstrip('/')}/"
        proc = subprocess.run(
            ["rsync", "-az", "-e", "ssh -o BatchMode=yes -o ConnectTimeout=10", f"{stage}/", remote_dst],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=120,
        )
        if proc.returncode != 0:
            raise RuntimeError(f"rsync push failed: {proc.stderr.strip()}")

    if restart_ui:
        subprocess.run(
            ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10", settings.rm_host, "systemctl restart xochitl"],
            stdin=subprocess.DEVNULL,
            check=True,
            timeout=30,
        )
    return doc_uuid
