"""Tests for outbox queuing/flushing and Tailscale peer-online wake detection."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

from rm_hub.config import load_settings
from rm_hub.outbox import enqueue_pdf, flush_outbox, list_pending
from rm_hub.watch import parse_peer_online


def test_outbox_enqueue_and_offline_defer(tmp_path: Path) -> None:
    settings = load_settings(tmp_path)
    pdf = tmp_path / "issue.pdf"
    pdf.write_bytes(b"%PDF-1.4\n%%EOF\n")

    job = enqueue_pdf(settings, pdf, visible_name="Morning Edition — Dec 04", folder_name="00 Daily Newspaper")
    assert job.is_file()
    pending = list_pending(settings)
    assert len(pending) == 1
    assert pending[0].visible_name == "Morning Edition — Dec 04"

    # Re-enqueuing same title overwrites cleanly instead of duplicating
    enqueue_pdf(settings, pdf, visible_name="Morning Edition — Dec 04", folder_name="00 Daily Newspaper")
    assert len(list_pending(settings)) == 1

    # When tablet is asleep/offline, flush leaves item queued cleanly with ok=True
    with patch("rm_hub.outbox.is_tablet_reachable", return_value=False):
        res = flush_outbox(settings)
        assert res["ok"] is True
        assert res["offline"] is True
        assert res["pushed"] == 0
        assert res["remaining"] == 1
    assert len(list_pending(settings)) == 1


def test_outbox_batch_flush_restarts_xochitl_once(tmp_path: Path) -> None:
    settings = load_settings(tmp_path)
    p1 = tmp_path / "a.pdf"
    p2 = tmp_path / "b.pdf"
    p1.write_bytes(b"%PDF-1.4\n")
    p2.write_bytes(b"%PDF-1.4\n")
    enqueue_pdf(settings, p1, visible_name="Doc A", folder_name="00 Daily Newspaper")
    enqueue_pdf(settings, p2, visible_name="Doc B", folder_name="02 Practice")

    with (
        patch("rm_hub.outbox.is_tablet_reachable", return_value=True),
        patch("rm_hub.outbox.sync_xochitl"),
        patch("rm_hub.outbox.push_pdf_to_tablet", side_effect=["uuid-1", "uuid-2"]) as mock_push,
        patch("rm_hub.outbox.subprocess.run") as mock_ssh_restart,
    ):
        res = flush_outbox(settings)
        assert res["ok"] is True
        assert res["pushed"] == 2
        assert res["remaining"] == 0
        assert mock_push.call_count == 2
        # Every individual push sets restart_ui=False, and xochitl restarts exactly once
        for call in mock_push.call_args_list:
            assert call.kwargs["restart_ui"] is False
        assert mock_ssh_restart.call_count == 1
        assert "systemctl restart xochitl" in mock_ssh_restart.call_args[0][0]
    assert list_pending(settings) == []


def test_parse_peer_online_by_hostname_and_ip() -> None:
    sample = {
        "Peer": {
            "k1": {
                "HostName": "remarkable",
                "DNSName": "remarkable.tail123.ts.net.",
                "TailscaleIPs": ["100.64.0.10"],
                "Online": True,
            },
            "k2": {
                "HostName": "phone",
                "TailscaleIPs": ["100.64.0.20"],
                "Online": False,
            },
        }
    }
    assert parse_peer_online(sample, "remarkable") is True
    assert parse_peer_online(sample, "root@remarkable") is True
    assert parse_peer_online(sample, "100.64.0.10") is True
    assert parse_peer_online(sample, "phone") is False
    assert parse_peer_online(sample, "missing") is False
