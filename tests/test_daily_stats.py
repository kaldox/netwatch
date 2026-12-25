"""The daily statistics are UTC days and are built from the stored events."""

from __future__ import annotations

import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

import src.main as main_mod
from src.database import DailyStatRow, Database, EventRow
from src.statistics import compute_daily_stats, compute_monthly_stats

LOCAL = timezone(timedelta(hours=1))


def _event(event_id, start, end, event_type="ISP_FAILURE"):
    start, end = start.astimezone(timezone.utc), end.astimezone(timezone.utc)
    return EventRow(
        event_id=event_id, event_type=event_type, started_at=start.isoformat(), ended_at=end.isoformat(),
        duration_seconds=(end - start).total_seconds(), confidence_score=0.9, description="",
        public_ipv4_before=None, public_ipv4_during=None, public_ipv4_after=None,
        public_ipv6_before=None, public_ipv6_during=None, public_ipv6_after=None,
        gateway_ip=None, hostname="test", network_interface=None, extra_json=None)


def _run_service(db, monkeypatch, start, end, events):
    """Run the maintenance step every 8 minutes, as the service does, with a clock of our own."""
    clock = {}

    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return clock["now"].astimezone(tz or LOCAL)

    class LocalDate(date):
        @classmethod
        def today(cls):
            t = clock["now"].astimezone(LOCAL)
            return date(t.year, t.month, t.day)

    monkeypatch.setattr(main_mod, "datetime", Clock)
    monkeypatch.setattr(main_mod, "date", LocalDate)
    nw = main_mod.NetWatch.__new__(main_mod.NetWatch)
    nw.db, nw._last_daily_stats = db, ""
    waiting = list(events)
    now = start
    while now <= end:
        clock["now"] = now
        for ev in [e for e in waiting if datetime.fromisoformat(e.ended_at) <= now]:
            db.upsert_event(ev)
            waiting.remove(ev)
        nw._compute_daily_stats_if_needed()
        now += timedelta(minutes=8)
    return nw


def _days(db):
    return {r["date_str"]: r for r in db.get_daily_stats()}


def test_outage_shortly_after_local_midnight_counts(tmp_path, monkeypatch):
    # 00:30 local time is still the previous UTC day, the row of that day must not be closed yet
    db = Database(tmp_path / "t.db")
    outage = _event("a", datetime(2026, 12, 10, 0, 30, tzinfo=LOCAL), datetime(2026, 12, 10, 0, 50, tzinfo=LOCAL))
    _run_service(db, monkeypatch, datetime(2026, 12, 9, 12, tzinfo=LOCAL), datetime(2026, 12, 11, 3, tzinfo=LOCAL), [outage])
    days = _days(db)
    assert days["2026-12-09"]["downtime_seconds"] == 1200 and days["2026-12-09"]["outage_count"] == 1
    assert days["2026-12-10"]["downtime_seconds"] == 0


def test_outage_over_several_days_counts_on_each_day():
    start, end = datetime(2026, 12, 9, 19, tzinfo=timezone.utc), datetime(2026, 12, 11, 7, tzinfo=timezone.utc)
    events = [vars(_event("a", start, end))]
    rows = [vars(compute_daily_stats(events, [], date(2026, 12, d))) for d in (9, 10, 11, 12)]
    assert [r["downtime_seconds"] / 3600 for r in rows] == [5, 24, 7, 0]
    assert [r["outage_count"] for r in rows] == [1, 0, 0, 0]      # counted where it started

    month = compute_monthly_stats(rows, 2026, 12)
    assert month.total_downtime_seconds == 36 * 3600 and month.longest_outage_seconds == 36 * 3600
    assert month.outage_count == 1 and month.days_with_outages == 3


def test_outages_at_the_same_time_count_once():
    t = datetime(2026, 12, 9, 10, tzinfo=timezone.utc)
    events = [vars(_event("a", t, t + timedelta(minutes=30), "ROUTING_FAILURE")),
              vars(_event("b", t + timedelta(minutes=10), t + timedelta(minutes=40), "DNS_FAILURE"))]
    stats = compute_daily_stats(events, [], date(2026, 12, 9))
    assert stats.downtime_seconds == 2400 and stats.outage_count == 2


def test_rows_of_older_versions_are_corrected(tmp_path):
    db = Database(tmp_path / "t.db")
    db.upsert_event(_event("a", datetime(2026, 12, 9, 19, tzinfo=timezone.utc), datetime(2026, 12, 10, 7, tzinfo=timezone.utc)))
    for day, downtime, count in (("2026-12-09", 18000.0, 1), ("2026-12-10", 0.0, 0), ("2026-12-11", 0.0, 0)):
        db.upsert_daily_stat(DailyStatRow(
            date_str=day, availability_percent=100 - downtime / 864, downtime_seconds=downtime, outage_count=count,
            isp_failure_count=count, local_failure_count=0, dns_failure_count=0, packet_loss_events=0,
            latency_events=0, avg_latency_ms=12.5, max_latency_ms=80.0, avg_packet_loss_percent=0.1,
            longest_outage_seconds=downtime))
    nw = main_mod.NetWatch.__new__(main_mod.NetWatch)
    nw.db = db
    nw._correct_old_daily_stats()
    days = _days(db)
    assert days["2026-12-10"]["downtime_seconds"] == 7 * 3600
    assert days["2026-12-10"]["avg_latency_ms"] == 12.5            # the measurements may be gone
    assert days["2026-12-11"]["availability_percent"] == 100.0
