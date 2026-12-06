"""Event-driven Tailscale wake watcher for the reMarkable Paper Pro.

Reads hub-host's local tailscaled state (`tailscale status --json`) with zero network traffic
sent to the sleeping tablet. The moment `remarkable` wakes up and rejoins Tailscale:
1. Flushes any queued Morning Edition / PDFs from `data/outbox/`
2. Triggers an incremental sync + render + OCR pass for offline notes
"""

from __future__ import annotations

import json
import signal
import subprocess
import sys
import time
from typing import Any

from .config import Settings
from .outbox import flush_outbox, list_pending


def parse_peer_online(status_json: dict[str, Any], peer_host: str = "remarkable") -> bool:
    """Return True if the named Tailscale peer is currently marked Online by local tailscaled."""
    target = peer_host.split("@")[-1].lower()
    peers = status_json.get("Peer") or {}
    for peer in peers.values():
        if not isinstance(peer, dict):
            continue
        hostname = str(peer.get("HostName") or "").lower()
        dns_name = str(peer.get("DNSName") or "").lower().rstrip(".")
        ips = [str(ip) for ip in (peer.get("TailscaleIPs") or [])]
        if hostname == target or dns_name.startswith(f"{target}.") or target in ips:
            return bool(peer.get("Online", False))
    return False


def is_tailscale_peer_online(peer_host: str = "remarkable", timeout_s: int = 5) -> bool:
    """Check local tailscaled status without sending packets to the sleeping tablet."""
    try:
        proc = subprocess.run(
            ["tailscale", "status", "--json"],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=timeout_s,
        )
        if proc.returncode != 0:
            return False
        return parse_peer_online(json.loads(proc.stdout), peer_host=peer_host)
    except Exception:
        return False


def _run_index_sync(settings: Settings) -> None:
    subprocess.run(
        [sys.executable, "-m", "rm_hub.cli", "--home", str(settings.hub_home), "index", "--sync"],
        stdin=subprocess.DEVNULL,
        timeout=600,
    )


def watch_loop(
    settings: Settings,
    *,
    poll_s: float = 5.0,
    retry_backoff_s: float = 30.0,
    settle_s: float = 3.0,
) -> int:
    """Run continuously as a systemd user service; flush outbox and sync whenever Paper Pro wakes."""
    running = True

    def _stop(_signum: int, _frame: object) -> None:
        nonlocal running
        running = False

    signal.signal(signal.SIGTERM, _stop)
    signal.signal(signal.SIGINT, _stop)

    peer = settings.rm_host.split("@")[-1]
    prev_online: bool | None = None
    last_outbox_attempt = 0.0

    print(f"rm-hub watch started for Tailscale peer '{peer}' (poll={poll_s}s, backoff={retry_backoff_s}s)", flush=True)

    while running:
        online = is_tailscale_peer_online(peer)
        now = time.monotonic()
        pending = list_pending(settings)

        woke_up = (prev_online is False and online is True)
        startup_flush = (prev_online is None and online is True and bool(pending))
        retry_due = (online is True and bool(pending) and (now - last_outbox_attempt) >= retry_backoff_s)

        if woke_up:
            print(f"Wake detected: '{peer}' transitioned Offline -> Online. Waiting {settle_s}s...", flush=True)
            time.sleep(settle_s)
            if not running:
                break

        if woke_up or startup_flush or retry_due:
            if pending:
                last_outbox_attempt = time.monotonic()
                res = flush_outbox(settings)
                if res.get("pushed"):
                    print(f"Outbox delivered {res['pushed']} item(s): {res.get('items')}", flush=True)
                elif res.get("offline"):
                    print(f"Outbox deferred (SSH not ready yet); will retry in {retry_backoff_s}s.", flush=True)
                elif res.get("errors"):
                    print(f"Outbox errors: {res['errors']}", file=sys.stderr, flush=True)

            if woke_up:
                try:
                    print("Running post-wake incremental sync + OCR...", flush=True)
                    _run_index_sync(settings)
                except Exception as exc:
                    print(f"Post-wake sync error: {exc}", file=sys.stderr, flush=True)

        prev_online = online
        time.sleep(poll_s)

    print("rm-hub watch stopped cleanly.", flush=True)
    return 0
