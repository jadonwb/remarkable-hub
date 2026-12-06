"""OpenAI-compatible Vision OCR client (NPU FastFlowLM primary, Lemonade iGPU fallback)."""

from __future__ import annotations

import base64
import logging
import os
import time
from datetime import datetime, timezone
from pathlib import Path

import httpx

from .config import Settings
from .xochitl import DocumentEntry, PageEntry

log = logging.getLogger(__name__)


def _prompt_for_document(doc: DocumentEntry, page: PageEntry) -> str:
    name_l = doc.name.lower()
    folder_l = doc.folder_path.lower()

    if "german" in name_l or "deutsch" in name_l or "german" in folder_l:
        return (
            "Transcribe ALL handwritten German and English text on this reMarkable page verbatim "
            "into clean Markdown. Preserve the exact spelling, articles (der/die/das), case endings, "
            "and uncertainty markers like '?' WITHOUT silently correcting grammar or spelling mistakes. "
            "If there is printed exercise text, separate it under '## Printed Context' and put "
            "handwritten answers under '## Handwritten Notes'."
        )
    if "whiteboard" in name_l or "scratch" in name_l or "diagram" in name_l:
        return (
            "Transcribe all handwritten text, labels, and code snippets from this reMarkable page "
            "into clean Markdown. If the page contains a flowchart, architecture diagram, or state "
            "machine, include a concise '## Diagram' section describing nodes, arrows, and relationships "
            "(using Mermaid if helpful)."
        )
    if doc.pdf_path is not None and page.pdf_page_index is not None:
        return (
            "This is an annotated PDF/book page from a reMarkable tablet. Briefly summarize the "
            "highlighted or annotated printed topic in 1-2 lines under '## Context', then faithfully "
            "transcribe all handwritten margin notes, underlined terms, equations, and diagrams under "
            "'## Handwritten Annotations'. Do not transcribe untouched body paragraphs verbatim."
        )
    return (
        "Transcribe all handwritten notes on this reMarkable page faithfully into clean Markdown. "
        "Preserve headings, bullet lists, checkboxes (`- [ ]` / `- [x]`), code, and math equations. "
        "Describe any sketches or diagrams briefly in `[Diagram: ...]`."
    )


def _probe_endpoint(base_url: str, preferred_model: str, api_key: str, timeout_s: float = 3.5) -> str | None:
    try:
        r = httpx.get(
            f"{base_url.rstrip('/')}/models",
            headers={"Authorization": f"Bearer {api_key}"},
            timeout=timeout_s,
        )
        r.raise_for_status()
        data = r.json().get("data") or []
        ids = [str(m["id"]) for m in data if isinstance(m, dict) and m.get("id")]
        if preferred_model and (not ids or preferred_model in ids):
            return preferred_model
        if ids:
            return ids[0]
        return preferred_model or None
    except Exception:
        return None


def resolve_inference_endpoint(settings: Settings, *, model_override: str | None = None) -> tuple[str, str] | None:
    """Resolve an active (base_url, model) pair: try NPU primary first, then Lemonade iGPU fallback."""
    primary_model = model_override or settings.ocr_model
    found = _probe_endpoint(settings.ocr_base_url, primary_model, settings.ocr_api_key)
    if found:
        return settings.ocr_base_url, found

    if settings.ocr_fallback_url and settings.ocr_fallback_url != settings.ocr_base_url:
        fb_model = model_override or settings.ocr_fallback_model
        found_fb = _probe_endpoint(settings.ocr_fallback_url, fb_model, settings.ocr_api_key)
        if found_fb:
            log.warning("Primary inference %s unreachable; falling back to %s (%s)", settings.ocr_base_url, settings.ocr_fallback_url, found_fb)
            return settings.ocr_fallback_url, found_fb

    return None


def discover_model(settings: Settings, timeout_s: float = 4.0) -> str | None:
    pair = resolve_inference_endpoint(settings)
    return pair[1] if pair else None


def ocr_image(
    image_path: Path,
    doc: DocumentEntry,
    page: PageEntry,
    settings: Settings,
    *,
    model: str | None = None,
    timeout_s: float = 180.0,
    retries: int = 2,
) -> tuple[str, str]:
    """Run vision OCR via active OpenAI-compatible server with retry and fallback. Returns (text, model)."""
    resolved = resolve_inference_endpoint(settings, model_override=model)
    if not resolved:
        raise RuntimeError(
            f"No inference server reachable at {settings.ocr_base_url} or {settings.ocr_fallback_url}. "
            "Start flm-ocr.service or lemond.service on hub-host."
        )
    base_url, resolved_model = resolved

    b64 = base64.b64encode(image_path.read_bytes()).decode("ascii")
    payload = {
        "model": resolved_model,
        "temperature": 0.1,
        "messages": [
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": _prompt_for_document(doc, page)},
                    {
                        "type": "image_url",
                        "image_url": {"url": f"data:image/png;base64,{b64}"},
                    },
                ],
            }
        ],
    }

    last_err: Exception | None = None
    for attempt in range(retries + 1):
        try:
            r = httpx.post(
                f"{base_url}/chat/completions",
                headers={
                    "Authorization": f"Bearer {settings.ocr_api_key}",
                    "Content-Type": "application/json",
                },
                json=payload,
                timeout=timeout_s,
            )
            r.raise_for_status()
            content = r.json()["choices"][0]["message"]["content"]
            if isinstance(content, list):
                text = "\n".join(part.get("text", "") for part in content if isinstance(part, dict)).strip()
            else:
                text = str(content).strip()
            # Strip accidental outer ```markdown ... ``` fence returned by some VLMs
            if text.startswith("```markdown") and text.endswith("```"):
                text = text[len("```markdown") : -3].strip()
            elif text.startswith("```") and text.endswith("```") and text.count("```") == 2:
                text = text[3:-3].strip()
            return text, resolved_model
        except Exception as exc:
            last_err = exc
            if attempt < retries:
                time.sleep(1.5 * (attempt + 1))
    assert last_err is not None
    raise last_err


def write_markdown_note(
    notes_dir: Path,
    doc: DocumentEntry,
    page: PageEntry,
    *,
    ocr_text: str,
    ocr_model: str,
    render_path: Path,
) -> Path:
    """Atomically write transcribed page to data/notes/<folder>/<slug>/page-NNNN.md."""
    rel_dir = Path(doc.folder_path) / doc.slug if doc.folder_path else Path(doc.slug)
    out_dir = notes_dir / rel_dir
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / f"page-{page.page_number:04d}.md"

    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    tags_yaml = ", ".join(doc.tags)
    safe_name = doc.name.replace('"', '\\"')
    md = (
        "---\n"
        f"doc_uuid: {doc.doc_uuid}\n"
        f"page_uuid: {page.page_uuid}\n"
        f'notebook: "{safe_name}"\n'
        f'folder: "{doc.folder_path}"\n'
        f"page_number: {page.page_number}\n"
        f"rm_sha256: {page.rm_sha256}\n"
        f"ocr_model: {ocr_model}\n"
        f"updated_at: {now_iso}\n"
        f"render_path: {render_path}\n"
        f"tags: [{tags_yaml}]\n"
        "---\n\n"
        f"{ocr_text}\n"
    )
    tmp_path = out_path.with_suffix(".md.tmp")
    tmp_path.write_text(md, encoding="utf-8")
    os.replace(tmp_path, out_path)
    return out_path
