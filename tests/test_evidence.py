"""Every closed event gets its evidence file, also when another event started in the meantime."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

import src.main as main_mod
from src.database import Database, EventRow


def _event(event_id, event_type, started_at, ended_at=None):
    return EventRow(
        event_id=event_id, event_type=event_type, started_at=started_at, ended_at=ended_at,
        duration_seconds=600.0 if ended_at else None, confidence_score=0.9, description="",
        public_ipv4_before=None, public_ipv4_during=None, public_ipv4_after=None,
        public_ipv6_before=None, public_ipv6_during=None, public_ipv6_after=None,
        gateway_ip="192.168.178.1", hostname="test", network_interface="eth0", extra_json=None)


def test_evidence_file_for_an_older_event(tmp_path, monkeypatch):
    monkeypatch.setattr(main_mod, "_PROJECT_ROOT", tmp_path)
    nw = main_mod.NetWatch.__new__(main_mod.NetWatch)
    nw.db = Database(tmp_path / "t.db")
    start = "2026-12-01T12:00:00+00:00"
    nw.db.upsert_event(_event("outage", "ISP_FAILURE", start))
    nw.db.upsert_event(_event("later", "PACKET_LOSS", "2026-12-01T12:05:00+00:00"))
    nw.db.upsert_event(_event("outage", "ISP_FAILURE", start, "2026-12-01T12:10:00+00:00"))

    nw._save_evidence("outage", start)

    files = list((tmp_path / "data" / "evidence" / "outage").glob("*.json"))
    assert len(files) == 1
    saved = json.loads(files[0].read_text(encoding="utf-8"))
    assert saved["event_id"] == "outage" and saved["ended_at"] == "2026-12-01T12:10:00+00:00"
