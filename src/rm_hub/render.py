"""Render reMarkable Paper Pro .rm v6 pages (with optional PDF background compositing) to PNG."""

from __future__ import annotations

import contextlib
import io
import logging
import subprocess
import tempfile
from collections import defaultdict
from pathlib import Path

import pymupdf
from PIL import Image
from rmc.exporters import writing_tools
from rmc.exporters.svg import rm_to_svg
from rmscene import scene_items

from .xochitl import DocumentEntry, PageEntry

# Patch rmc RM_PALETTE with Paper Pro highlight/shader colors and a safe fallback
_FALLBACK_PALETTE: dict = defaultdict(lambda: (40, 40, 40))
_FALLBACK_PALETTE.update(writing_tools.RM_PALETTE)
_FALLBACK_PALETTE[scene_items.PenColor.HIGHLIGHT] = (255, 240, 120)
writing_tools.RM_PALETTE = _FALLBACK_PALETTE

TARGET_WIDTH = 1620


def _rm_to_rgba_png(rm_path: Path, target_width: int) -> Image.Image:
    """Convert .rm v6 file to an RGBA PIL Image via rmc SVG -> rsvg-convert."""
    rmscene_logger = logging.getLogger("rmscene")
    prev_level = rmscene_logger.level
    rmscene_logger.setLevel(logging.ERROR)

    with tempfile.TemporaryDirectory(prefix="rmhub_svg_") as tmpdir:
        svg_path = Path(tmpdir) / "page.svg"
        png_path = Path(tmpdir) / "page.png"
        try:
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                rm_to_svg(rm_path, svg_path)
        finally:
            rmscene_logger.setLevel(prev_level)

        cmd = [
            "rsvg-convert",
            "--width",
            str(target_width),
            "--keep-aspect-ratio",
            "--output",
            str(png_path),
            str(svg_path),
        ]
        proc = subprocess.run(
            cmd,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=60,
        )
        if proc.returncode != 0:
            raise RuntimeError(f"rsvg-convert failed: {proc.stderr.strip()}")
        with Image.open(png_path) as im:
            return im.convert("RGBA")


def _pdf_page_to_rgba(pdf_path: Path, page_index: int, target_width: int) -> Image.Image | None:
    """Render a 0-based PDF page to RGBA at target_width."""
    with pymupdf.open(pdf_path) as doc:
        if page_index < 0 or page_index >= len(doc):
            return None
        page = doc[page_index]
        scale = target_width / max(page.rect.width, 1.0)
        mat = pymupdf.Matrix(scale, scale)
        pix = page.get_pixmap(matrix=mat, alpha=False)
        return Image.frombytes("RGB", (pix.width, pix.height), pix.samples).convert("RGBA")


def render_page(
    doc: DocumentEntry,
    page: PageEntry,
    output_path: Path,
    *,
    target_width: int = TARGET_WIDTH,
) -> Path:
    """Render an annotated notebook or PDF page to a crisp RGB PNG."""
    if page.rm_path is None:
        raise ValueError(f"Page {page.page_number} of {doc.name} has no .rm stroke file")

    output_path.parent.mkdir(parents=True, exist_ok=True)
    ink = _rm_to_rgba_png(page.rm_path, target_width=target_width)

    bg: Image.Image | None = None
    if doc.pdf_path is not None and page.pdf_page_index is not None:
        bg = _pdf_page_to_rgba(doc.pdf_path, page.pdf_page_index, target_width=target_width)

    if bg is not None:
        # Fit ink overlay cleanly onto the PDF page canvas
        if ink.size != bg.size:
            ink_resized = ink.resize(bg.size, Image.Resampling.LANCZOS)
        else:
            ink_resized = ink
        composed = Image.alpha_composite(bg, ink_resized).convert("RGB")
    else:
        # Standalone notebook page: composite strokes onto clean white canvas with padding
        pad = 36
        canvas_w = ink.width + pad * 2
        canvas_h = ink.height + pad * 2
        canvas = Image.new("RGBA", (canvas_w, canvas_h), (255, 255, 255, 255))
        canvas.alpha_composite(ink, dest=(pad, pad))
        composed = canvas.convert("RGB")

    composed.save(output_path, format="PNG", optimize=True)
    return output_path
