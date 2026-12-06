"""Live whiteboard frame capture from goMarkableStream on Paper Pro (zero manual sync)."""

from __future__ import annotations

import base64
import os
import subprocess
import time
from datetime import datetime, timezone
from typing import Any

import httpx

from .config import Settings
from .ocr import resolve_inference_endpoint


def start_stream_on_tablet(settings: Settings, *, unsafe_tailscale: bool = True) -> dict[str, Any]:
    """Start goMarkableStream on the Paper Pro (via systemd service or loopback fallback)."""
    port = settings.whiteboard_url.split(":")[-1].split("/")[0] if ":" in settings.whiteboard_url.split("://")[-1] else "2001"
    use_https = settings.whiteboard_url.startswith("https://")
    unsafe_flag = "-unsafe" if unsafe_tailscale else ""
    # Bind 127.0.0.1 so Tailscale userspace networking forwards incoming Tailscale traffic without exposing wlan0.
    remote_cmd = (
        f"if systemctl is-active --quiet gomarkablestream.service 2>/dev/null; then echo already_running; "
        f"elif systemctl cat gomarkablestream.service >/dev/null 2>&1; then systemctl start gomarkablestream.service && echo started; "
        f"elif pgrep -f goMarkableStream >/dev/null 2>&1; then echo already_running; "
        f"else RK_SERVER_BIND_ADDR=127.0.0.1:{port} RK_HTTPS={'true' if use_https else 'false'} "
        f"nohup /home/root/.vellum/bin/goMarkableStream {unsafe_flag} >/tmp/goMarkableStream.log 2>&1 & "
        f"sleep 1; echo started; fi"
    )
    proc = subprocess.run(
        ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=8", settings.rm_host, remote_cmd],
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        timeout=15,
    )
    return {
        "ok": proc.returncode == 0,
        "status": proc.stdout.strip() or proc.stderr.strip(),
        "url": settings.whiteboard_url,
    }


def _fetch_screenshot_bytes(settings: Settings, timeout_s: float) -> tuple[bytes | None, str, str]:
    base = settings.whiteboard_url.rstrip("/")
    # Try configured scheme first, then alternate scheme if connection fails
    urls = [base]
    if base.startswith("https://"):
        urls.append("http://" + base[len("https://") :])
    elif base.startswith("http://"):
        urls.append("https://" + base[len("http://") :])

    last_err = ""
    for root in urls:
        try:
            with httpx.Client(verify=False, timeout=timeout_s, follow_redirects=True) as client:
                r = client.get(f"{root}/screenshot")
                if r.status_code == 401 and settings.whiteboard_user and settings.whiteboard_pass:
                    # Try goMarkableStream v1.3 JWT /login, then Basic Auth
                    login_r = client.post(
                        f"{root}/login",
                        json={"username": settings.whiteboard_user, "password": settings.whiteboard_pass},
                    )
                    if login_r.status_code == 200:
                        r = client.get(f"{root}/screenshot")
                    if r.status_code == 401:
                        r = client.get(
                            f"{root}/screenshot",
                            auth=(settings.whiteboard_user, settings.whiteboard_pass),
                        )
                if r.status_code == 200 and r.content.startswith(b"\x89PNG"):
                    return r.content, f"{root}/screenshot", ""
                last_err = f"{root}/screenshot -> HTTP {r.status_code}"
        except Exception as exc:
            last_err = f"{root}/screenshot -> {exc}"
    return None, "", last_err


def capture_live_frame(
    settings: Settings,
    *,
    describe: bool = True,
    auto_start: bool = False,
    timeout_s: float = 15.0,
) -> dict[str, Any]:
    """Grab a live PNG snapshot from goMarkableStream over Tailscale and optionally summarize via VLM."""
    img_bytes, used_url, last_err = _fetch_screenshot_bytes(settings, timeout_s=timeout_s)

    if img_bytes is None and auto_start:
        st = start_stream_on_tablet(settings)
        if st.get("ok"):
            time.sleep(1.5)
            img_bytes, used_url, last_err = _fetch_screenshot_bytes(settings, timeout_s=timeout_s)

    if img_bytes is None:
        return {
            "ok": False,
            "error": (
                f"Could not capture live PNG from {settings.whiteboard_url} ({last_err}). "
                "Start goMarkableStream on your Paper Pro (or run `rm-hub whiteboard --start`)."
            ),
        }

    settings.whiteboard_dir.mkdir(parents=True, exist_ok=True)
    ts = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    out_path = settings.whiteboard_dir / f"live-{ts}.png"
    tmp_path = out_path.with_suffix(".png.tmp")
    tmp_path.write_bytes(img_bytes)
    os.replace(tmp_path, out_path)

    result: dict[str, Any] = {
        "ok": True,
        "source_url": used_url,
        "image_path": str(out_path),
        "bytes": len(img_bytes),
    }

    if describe:
        resolved = resolve_inference_endpoint(settings)
        if resolved:
            base_url, model = resolved
            b64 = base64.b64encode(img_bytes).decode("ascii")
            try:
                resp = httpx.post(
                    f"{base_url}/chat/completions",
                    headers={"Authorization": f"Bearer {settings.ocr_api_key}"},
                    json={
                        "model": model,
                        "temperature": 0.1,
                        "messages": [
                            {
                                "role": "user",
                                "content": [
                                    {
                                        "type": "text",
                                        "text": (
                                            "Transcribe all labels, text, and code from this live reMarkable "
                                            "whiteboard diagram, and summarize the architecture/flow as concise "
                                            "Markdown + Mermaid."
                                        ),
                                    },
                                    {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{b64}"}},
                                ],
                            }
                        ],
                    },
                    timeout=90.0,
                )
                resp.raise_for_status()
                result["model"] = model
                result["summary"] = str(resp.json()["choices"][0]["message"]["content"]).strip()
            except Exception as exc:
                result["summary_error"] = str(exc)

    return result
