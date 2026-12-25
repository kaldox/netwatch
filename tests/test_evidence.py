"""Every closed event gets its evidence file, also when another event started in the meantime or
NetWatch was restarted during the outage."""

from __future__ import annotations

import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

import src.main as main_mod
from src.database import Database, EventRow, MeasurementRow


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


def _measure(db, at, target_type, reachable):
    db.insert_measurement(MeasurementRow(
        timestamp=at.isoformat(), target_name=target_type, target_host="x", target_type=target_type,
        reachable=reachable, latency_ms=None, packet_loss_percent=0.0 if reachable else 100.0,
        jitter_ms=None, dns_resolution_ms=None, public_ipv4=None, public_ipv6=None,
        gateway_reachable=reachable if target_type == "gateway" else 1, error_message=None))


def test_evidence_file_after_a_restart_during_the_outage(tmp_path, monkeypatch):
    monkeypatch.setattr(main_mod, "_PROJECT_ROOT", tmp_path)
    nw = main_mod.NetWatch.__new__(main_mod.NetWatch)
    nw.db = Database(tmp_path / "t.db")
    nw._compute_and_store_daily_stats = lambda day: None
    now = datetime.now(timezone.utc)
    isp, router = now - timedelta(hours=5), now - timedelta(hours=2)
    # Two outages were still open when NetWatch stopped. Shortly before the second one the router
    # was gone, so it is no ISP failure.
    for event_id, start, minutes in (("isp", isp, 20), ("router", router, 2)):
        nw.db.upsert_event(_event(event_id, "ISP_FAILURE", start.isoformat()))
        for sec in range(0, minutes * 60, 5):
            _measure(nw.db, start + timedelta(seconds=sec), "icmp", 0)
        _measure(nw.db, start + timedelta(minutes=minutes), "icmp", 1)
    _measure(nw.db, router - timedelta(seconds=20), "gateway", 0)

    nw._settle_open_events()

    saved = {}
    for event_id in ("isp", "router"):
        files = list((tmp_path / "data" / "evidence" / event_id).glob("*.json"))
        assert len(files) == 1, event_id
        saved[event_id] = json.loads(files[0].read_text(encoding="utf-8"))
    assert saved["isp"]["event_type"] == "ISP_FAILURE"
    assert saved["isp"]["ended_at"] == (isp + timedelta(minutes=20)).isoformat()
    assert saved["router"]["event_type"] == "LOCAL_NETWORK_FAILURE"      # the corrected type

    nw._settle_open_events()                                             # next start: nothing new
    assert len(list((tmp_path / "data" / "evidence").glob("*/*.json"))) == 2


def _saved(tmp_path, event_id):
    files = sorted((tmp_path / "data" / "evidence" / event_id).glob("*.json"))
    return json.loads(files[-1].read_text(encoding="utf-8")) if files else None


def test_evidence_file_although_the_statistics_fail(tmp_path, monkeypatch):
    monkeypatch.setattr(main_mod, "_PROJECT_ROOT", tmp_path)
    nw = main_mod.NetWatch.__new__(main_mod.NetWatch)
    nw.db = Database(tmp_path / "t.db")
    tried = []

    def broken(day):
        tried.append(day)
        raise RuntimeError("broken")
    nw._compute_and_store_daily_stats = broken
    now = datetime.now(timezone.utc)
    nw.db.upsert_event(_event("open", "ISP_FAILURE", (now - timedelta(days=2)).isoformat()))

    nw._settle_open_events()

    assert _saved(tmp_path, "open")["ended_at"]
    assert len(tried) >= 3                                   # one broken day does not stop the others


def test_new_evidence_file_when_the_type_is_corrected_later(tmp_path, monkeypatch):
    monkeypatch.setattr(main_mod, "_PROJECT_ROOT", tmp_path)
    nw = main_mod.NetWatch.__new__(main_mod.NetWatch)
    nw.db = Database(tmp_path / "t.db")
    nw._compute_and_store_daily_stats = lambda day: None
    start = datetime.now(timezone.utc) - timedelta(hours=1)
    row = _event("fault", "ISP_FAILURE", start.isoformat(), (start + timedelta(minutes=2)).isoformat())
    row.duration_seconds = 120.0
    nw.db.upsert_event(row)
    nw._save_evidence("fault", start.isoformat())
    assert _saved(tmp_path, "fault")["event_type"] == "ISP_FAILURE"

    _measure(nw.db, start - timedelta(seconds=20), "gateway", 0)
    nw._reclassify_router_faults()

    assert _saved(tmp_path, "fault")["event_type"] == "LOCAL_NETWORK_FAILURE"
