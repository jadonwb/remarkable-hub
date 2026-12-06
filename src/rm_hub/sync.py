"""Direct Tailscale SSH rsync mirror from reMarkable Paper Pro to hub-host."""

from __future__ import annotations

import re
import subprocess
import time
from dataclasses import dataclass

from .config import Settings


@dataclass(frozen=True)
class SyncResult:
    ok: bool
    offline: bool
    files_transferred: int
    bytes_received: int
    elapsed_s: float
    message: str


def is_tablet_reachable(settings: Settings, timeout_s: int = 5) -> bool:
    """Quick Tailscale SSH liveness check so scheduled timers skip cleanly when asleep."""
    cmd = [
        "ssh",
        "-o",
        "BatchMode=yes",
        "-o",
        f"ConnectTimeout={timeout_s}",
        settings.rm_host,
        "true",
    ]
    proc = subprocess.run(
        cmd,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        timeout=timeout_s + 3,
    )
    return proc.returncode == 0


def sync_xochitl(settings: Settings, *, timeout_s: int = 300) -> SyncResult:
    """Mirror /home/root/.local/share/remarkable/xochitl/ via rsync over Tailscale SSH."""
    start = time.monotonic()
    settings.xochitl_dir.mkdir(parents=True, exist_ok=True)

    try:
        reachable = is_tablet_reachable(settings)
    except subprocess.TimeoutExpired:
        reachable = False

    if not reachable:
        return SyncResult(
            ok=True,
            offline=True,
            files_transferred=0,
            bytes_received=0,
            elapsed_s=round(time.monotonic() - start, 2),
            message=f"{settings.rm_host} unreachable (tablet likely asleep or offline)",
        )

    remote_src = f"{settings.rm_host}:{settings.rm_remote_xochitl.rstrip('/')}/"
    local_dst = f"{settings.xochitl_dir}/"
    cmd = [
        "rsync",
        "-az",
        "--delete",
        "--stats",
        "-e",
        "ssh -o BatchMode=yes -o ConnectTimeout=10",
        remote_src,
        local_dst,
    ]
    proc = subprocess.run(
        cmd,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        timeout=timeout_s,
    )
    elapsed = round(time.monotonic() - start, 2)
    if proc.returncode != 0:
        return SyncResult(
            ok=False,
            offline=False,
            files_transferred=0,
            bytes_received=0,
            elapsed_s=elapsed,
            message=proc.stderr.strip() or f"rsync exited with status {proc.returncode}",
        )

    files_m = re.search(r"Number of regular files transferred:\s*([\d,]+)", proc.stdout)
    bytes_m = re.search(r"Total bytes received:\s*([\d,]+)", proc.stdout)
    files_tx = int(files_m.group(1).replace(",", "")) if files_m else 0
    bytes_rx = int(bytes_m.group(1).replace(",", "")) if bytes_m else 0

    return SyncResult(
        ok=True,
        offline=False,
        files_transferred=files_tx,
        bytes_received=bytes_rx,
        elapsed_s=elapsed,
        message=f"Synced {files_tx} file(s) ({bytes_rx:,} bytes) in {elapsed:.2f}s",
    )
