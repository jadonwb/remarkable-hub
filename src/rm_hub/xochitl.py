"""Parse mirrored reMarkable xochitl metadata, folder hierarchy, and page manifests."""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field
from pathlib import Path


@dataclass(frozen=True)
class PageEntry:
    doc_uuid: str
    page_uuid: str
    page_number: int  # 1-based page position in document
    rm_path: Path | None
    rm_sha256: str | None
    pdf_page_index: int | None  # 0-based index into attached PDF if any
    template: str | None


@dataclass(frozen=True)
class DocumentEntry:
    doc_uuid: str
    name: str
    folder_path: str
    doc_type: str  # "notebook", "pdf", "epub"
    last_modified_ms: int
    pdf_path: Path | None
    tags: tuple[str, ...] = field(default_factory=tuple)
    pages: tuple[PageEntry, ...] = field(default_factory=tuple)

    @property
    def slug(self) -> str:
        clean = re.sub(r"[^a-zA-Z0-9]+", "-", self.name.strip()).strip("-").lower()
        return clean[:64] or self.doc_uuid[:8]

    @property
    def annotated_pages(self) -> tuple[PageEntry, ...]:
        return tuple(p for p in self.pages if p.rm_path is not None)


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _resolve_folder(parent_id: str, folders: dict[str, tuple[str, str]]) -> str:
    parts: list[str] = []
    seen: set[str] = set()
    cur = parent_id
    while cur and cur not in ("", "trash") and cur not in seen:
        seen.add(cur)
        entry = folders.get(cur)
        if not entry:
            break
        name, nxt = entry
        parts.append(name)
        cur = nxt
    parts.reverse()
    return "/".join(parts)


def _parse_pages(doc_uuid: str, content: dict, rm_dir: Path) -> list[PageEntry]:
    raw_pages: list[tuple[str, str, int | None, str | None]] = []

    cpages = content.get("cPages", {})
    if isinstance(cpages, dict) and isinstance(cpages.get("pages"), list):
        items = []
        for idx_fallback, p in enumerate(cpages["pages"]):
            if not isinstance(p, dict):
                continue
            deleted = p.get("deleted")
            if isinstance(deleted, dict) and deleted.get("value") == 1:
                continue
            page_id = p.get("id")
            if not page_id:
                continue
            sort_key = ""
            if isinstance(p.get("idx"), dict) and isinstance(p["idx"].get("value"), str):
                sort_key = p["idx"]["value"]
            else:
                sort_key = f"{idx_fallback:06d}"
            redir_val: int | None = None
            if isinstance(p.get("redir"), dict) and isinstance(p["redir"].get("value"), int):
                redir_val = p["redir"]["value"]
            tmpl: str | None = None
            if isinstance(p.get("template"), dict) and isinstance(p["template"].get("value"), str):
                tmpl = p["template"]["value"]
            items.append((sort_key, page_id, redir_val, tmpl))
        items.sort(key=lambda x: x[0])
        raw_pages = items
    elif isinstance(content.get("pages"), list):
        for i, page_id in enumerate(content["pages"]):
            if isinstance(page_id, str):
                raw_pages.append((f"{i:06d}", page_id, i, None))

    out: list[PageEntry] = []
    for num, (_, page_id, redir_val, tmpl) in enumerate(raw_pages, start=1):
        rm_file = rm_dir / f"{page_id}.rm"
        if rm_file.is_file():
            rm_path: Path | None = rm_file
            rm_hash: str | None = _sha256_file(rm_file)
        else:
            rm_path = None
            rm_hash = None
        out.append(
            PageEntry(
                doc_uuid=doc_uuid,
                page_uuid=page_id,
                page_number=num,
                rm_path=rm_path,
                rm_sha256=rm_hash,
                pdf_page_index=redir_val,
                template=tmpl,
            )
        )
    return out


def scan_xochitl(xochitl_dir: Path) -> list[DocumentEntry]:
    """Scan mirrored xochitl directory and return all active documents."""
    if not xochitl_dir.is_dir():
        return []

    raw_meta: dict[str, dict] = {}
    folders: dict[str, tuple[str, str]] = {}

    for meta_file in xochitl_dir.glob("*.metadata"):
        try:
            data = json.loads(meta_file.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        uid = meta_file.stem
        raw_meta[uid] = data
        if data.get("type") == "CollectionType":
            folders[uid] = (data.get("visibleName") or uid[:8], data.get("parent") or "")

    def is_trashed(meta: dict) -> bool:
        if meta.get("deleted"):
            return True
        cur = meta.get("parent") or ""
        seen: set[str] = set()
        while cur and cur not in seen:
            if cur == "trash":
                return True
            seen.add(cur)
            parent_meta = raw_meta.get(cur)
            if not parent_meta:
                break
            if parent_meta.get("deleted"):
                return True
            cur = parent_meta.get("parent") or ""
        return False

    docs: list[DocumentEntry] = []
    for uid, meta in raw_meta.items():
        if meta.get("type") != "DocumentType" or is_trashed(meta):
            continue

        content_file = xochitl_dir / f"{uid}.content"
        content: dict = {}
        if content_file.is_file():
            try:
                content = json.loads(content_file.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                content = {}

        file_type = content.get("fileType") or "notebook"
        pdf_candidate = xochitl_dir / f"{uid}.pdf"
        pdf_path = pdf_candidate if pdf_candidate.is_file() else None
        if file_type == "" and pdf_path is not None:
            file_type = "pdf"
        elif file_type == "":
            file_type = "notebook"

        tags_raw = content.get("tags") or []
        tags = tuple(
            sorted(
                {
                    t["name"].strip()
                    for t in tags_raw
                    if isinstance(t, dict) and isinstance(t.get("name"), str) and t["name"].strip()
                }
            )
        )

        try:
            last_mod = int(meta.get("lastModified") or 0)
        except (TypeError, ValueError):
            last_mod = 0

        folder_path = _resolve_folder(meta.get("parent") or "", folders)
        pages = tuple(_parse_pages(uid, content, xochitl_dir / uid))

        docs.append(
            DocumentEntry(
                doc_uuid=uid,
                name=meta.get("visibleName") or uid[:8],
                folder_path=folder_path,
                doc_type=file_type,
                last_modified_ms=last_mod,
                pdf_path=pdf_path,
                tags=tags,
                pages=pages,
            )
        )

    docs.sort(key=lambda d: (-d.last_modified_ms, d.name.lower()))
    return docs
