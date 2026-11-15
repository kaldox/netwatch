"""Glasfaser seit 06.11.2026 (1.8.0): Die FritzBox hängt hinter einem Glasfaser-Router und
meldet über TR-064 „Sync“ 1000/1000 (nur ihr WAN-Port), SNR/Dämpfung 0 und keinen
DSL-Linkstatus mehr. Die Werte stammen aus der echten Datenbank vom 06.11.2026 (UTC):
  16:52:55 letzte DSL-Zeile: 125.5/45.96 Mbit/s, Up, SNR 15 dB, Max 161 Mbit/s
  19:58:55 erste Glasfaser-Zeile: 1000/1000, DSL-Status leer, SNR 0, Dämpfung 0
Die Speedtests liegen seither bei ~84/39 Mbit/s – Deckel einer 100-Mbit-Strecke im Heimnetz
(Dose mit 2 statt 4 Adernpaaren)."""

from __future__ import annotations

import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent))

from src import access, export
from src.classifier import Classifier, EventType
from src.config import AppConfig, FritzBoxConfig, TargetConfig
from src.database import Database, EventRow, MeasurementRow, SpeedTestRow
from src.fritzbox import FritzBoxStatus
from src.monitor import MeasurementResult
from src.router_fault import (
    UPSTREAM_FAULT_DESCRIPTION,
    reclassify_history,
    router_fault_device,
    router_fault_reason,
)

DSL_ROW = {"downstream_sync_mbps": 125.5, "upstream_sync_mbps": 45.96, "physical_link_status": "Up",
           "dsl_link_status": "Up", "connection_status": "Connected", "dsl_down_snr_db": 15.0,
           "dsl_down_max_mbps": 161.02, "dsl_down_attenuation_db": 8.0}
DSL_DOWN_ROW = {"physical_link_status": "Down", "dsl_link_status": "Initializing",
                "connection_status": "Disconnected", "dsl_down_snr_db": 0.0, "dsl_down_attenuation_db": 0.0}
FIBER_ROW = {"downstream_sync_mbps": 1000.0, "upstream_sync_mbps": 1000.0, "physical_link_status": "Up",
             "dsl_link_status": "", "connection_status": "Connected", "dsl_down_snr_db": 0.0,
             "dsl_up_snr_db": 0.0, "dsl_down_max_mbps": None, "dsl_down_attenuation_db": 0.0}


# ---------------------------------------------------------------------------
# Anschlussart erkennen
# ---------------------------------------------------------------------------

def test_samples_are_classified_per_row():
    assert access.classify_sample(DSL_ROW) == access.DSL
    assert access.classify_sample(DSL_DOWN_ROW) == access.DSL      # DSL-Ausfall bleibt DSL
    assert access.classify_sample(FIBER_ROW) == access.FIBER
    assert access.classify_sample({}) == access.UNKNOWN
    assert access.classify_sample({"reachable": 0}) == access.UNKNOWN


def test_live_status_is_fiber():
    fb = FritzBoxStatus(reachable=True, downstream_sync_bps=1_000_000_000, upstream_sync_bps=1_000_000_000,
                        physical_link_status="Up", dsl_link_status=None, connection_status="Connected",
                        dsl_downstream_noise_margin_db=0.0, dsl_downstream_attenuation_db=0.0)
    assert access.classify_status(fb) == access.FIBER
    assert access.classify_status(FritzBoxStatus(reachable=False)) == access.UNKNOWN


def test_configured_access_type_wins():
    assert access.current_kind(FritzBoxConfig(access_type="fiber"), DSL_ROW) == access.FIBER
    assert access.current_kind(FritzBoxConfig(access_type="auto"), FIBER_ROW) == access.FIBER
    assert access.current_kind(FritzBoxConfig(), DSL_ROW) == access.DSL


def test_access_since_parses_local_and_utc():
    t = access.access_since(FritzBoxConfig(access_since="2026-11-06T20:49:00+01:00"))
    assert t == datetime(2026, 11, 6, 19, 49, tzinfo=timezone.utc)
    assert access.access_since(FritzBoxConfig(access_since="")) is None
    assert access.access_since(FritzBoxConfig(access_since="kaputt")) is None


# ---------------------------------------------------------------------------
# Drosselung / Messgrenze
# ---------------------------------------------------------------------------

def test_fiber_speed_not_compared_with_wan_port():
    # Vorher: 84 von 1000 Mbit/s = 8 % → „Drosselung wahrscheinlich“. Falsch.
    ratio, note = access.speed_assessment(access.FIBER, 84.0, 1000.0, 0, 0, 0.5)
    assert ratio is None and "kein Vertragswert" in note
    ratio, note = access.speed_assessment(access.FIBER, 84.0, 1000.0, 300, 100, 0.5)
    assert ratio == pytest.approx(84 / 94) and "WARNUNG" not in note and "Messgrenze" in note
    ratio, note = access.speed_assessment(access.FIBER, 30.0, 1000.0, 300, 0, 0.5)
    assert ratio == pytest.approx(0.1) and "WARNUNG" in note


def test_dsl_speed_still_against_sync():
    ratio, note = access.speed_assessment(access.DSL, 49.0, 125.5, 50, 0, 0.5)
    assert ratio == pytest.approx(49 / 125.5) and "WARNUNG" in note
    ratio, _ = access.speed_assessment(access.DSL, 100.0, 125.5, 50, 0, 0.5)
    assert ratio == pytest.approx(100 / 125.5)


def test_speed_reference_capped_by_home_link():
    assert access.speed_reference(300, 100) == (pytest.approx(94.0), True)
    assert access.speed_reference(50, 100) == (50, False)
    assert access.speed_reference(0, 0) == (0.0, False)


def test_plateau_of_100_mbit_link_is_detected():
    fiber_week = [87.5, 84.2, 88.1, 79.0, 86.9, 88.4, 83.3, 87.7, 85.0, 88.0] * 3
    assert access.looks_capped(fiber_week) == 100.0
    dsl_week = [50.8, 49.2, 48.0, 50.7, 45.1, 50.1, 49.9, 50.5, 47.3, 50.6] * 3
    assert access.looks_capped(dsl_week) is None
    assert access.looks_capped([88.0] * 5) is None               # zu wenige Messungen


# ---------------------------------------------------------------------------
# Klassifizierung: Glasfaser-Router als Messziel "upstream"
# ---------------------------------------------------------------------------

T0 = datetime(2026, 11, 7, 10, 0, 0, tzinfo=timezone.utc)


def _round(gateway: bool, upstream: bool, external: bool) -> list[MeasurementResult]:
    def r(name, ttype, ok):
        return MeasurementResult(
            timestamp="x", target_name=name, target_host=name, target_type=ttype,
            reachable=ok, latency_ms=2.0 if ok else None,
            packet_loss_percent=0.0 if ok else 100.0, jitter_ms=None,
            dns_resolution_ms=None, gateway_reachable=gateway,
            public_ipv4="1.2.3.4", public_ipv6=None)
    return [r("Gateway", "gateway", gateway),
            r("Glasfaser-Router", "upstream", gateway and upstream),
            r("Cloudflare DNS", "icmp", gateway and external),
            r("Google DNS", "icmp", gateway and external),
            r("Quad9 DNS", "icmp", gateway and external),
            r("Google", "dns", gateway and external)]


def _run(seq):
    c = Classifier(failure_threshold=3, recovery_threshold=3)
    clock = {"sec": 0.0}
    c._clock = lambda: T0 + timedelta(seconds=clock["sec"])
    seen = {}
    for gw, up, ext, n in seq:
        for _ in range(n):
            for e in c.process(_round(gw, up, ext)):
                seen[e.event_id] = e
            clock["sec"] += 5
    assert all(not e.is_open for e in seen.values())
    return list(seen.values())


def test_fiber_router_restart_is_local():
    # Glasfaser-Router startet neu: FritzBox bleibt erreichbar, er selbst antwortet 2 min nicht
    evs = _run([(True, True, True, 5), (True, False, False, 24), (True, True, False, 6), (True, True, True, 5)])
    assert [e.event_type for e in evs] == [EventType.LOCAL_NETWORK_FAILURE]
    assert evs[0].description == UPSTREAM_FAULT_DESCRIPTION
    assert evs[0].extra["router_fault_device"] == "upstream"
    assert evs[0].extra["original_event_type"] == "ISP_FAILURE"


def test_provider_outage_with_fiber_router_reachable_stays_isp():
    # Faser oder Anbieternetz weg: der Glasfaser-Router im Heimnetz antwortet weiter
    evs = _run([(True, True, True, 5), (True, True, False, 60), (True, True, True, 5)])
    assert [e.event_type for e in evs] == [EventType.ISP_FAILURE]
    assert "router_fault" not in evs[0].extra


def test_long_fiber_router_outage_counts_as_provider():
    # Glasfaser-Router 10 min weg: zu lang für einen Neustart → Provider-Ausfall
    evs = _run([(True, True, True, 5), (True, False, False, 120), (True, True, True, 5)])
    assert evs[-1].event_type == EventType.ISP_FAILURE
    assert "router_fault_rejected" in evs[-1].extra


def test_single_lost_ping_to_fiber_router_does_not_count():
    evs = _run([(True, True, True, 5), (True, False, True, 1), (True, True, True, 2),
                (True, True, False, 20), (True, True, True, 5)])
    assert [e.event_type for e in evs] == [EventType.ISP_FAILURE]


def test_rule_with_upstream_failures():
    t = lambda s: (T0 + timedelta(seconds=s)).isoformat()
    reason = router_fault_reason(t(15), 120, [], [], upstream_failures=[t(0), t(5), t(10), t(15)])
    assert reason and router_fault_device(reason) == "upstream"
    assert router_fault_reason(t(15), 120, [], [], upstream_failures=[t(10)]) is None
    assert router_fault_reason(t(15), 900, [], [], upstream_failures=[t(0), t(5)]) is None
    assert router_fault_device(router_fault_reason(t(15), 60, [t(5)], [])) == "router"


def _m(db, sec, name, ttype, ok):
    db.insert_measurement(MeasurementRow(
        timestamp=(T0 + timedelta(seconds=sec)).isoformat(), target_name=name, target_host=name,
        target_type=ttype, reachable=ok, latency_ms=None, packet_loss_percent=0.0, jitter_ms=None,
        dns_resolution_ms=None, public_ipv4=None, public_ipv6=None, gateway_reachable=1,
        error_message=None))


def _isp(db, eid, start, end):
    db.upsert_event(EventRow(
        event_id=eid, event_type="ISP_FAILURE", started_at=(T0 + timedelta(seconds=start)).isoformat(),
        ended_at=(T0 + timedelta(seconds=end)).isoformat(), duration_seconds=end - start,
        confidence_score=0.9, description="Gateway erreichbar, aber …", public_ipv4_before=None,
        public_ipv4_during=None, public_ipv4_after=None, public_ipv6_before=None,
        public_ipv6_during=None, public_ipv6_after=None, gateway_ip="192.168.178.1",
        hostname="t", network_interface="eth0", extra_json="{}"))


def test_history_reclassifies_fiber_router_restarts(tmp_path):
    db = Database(tmp_path / "t.db")
    for s in range(0, 400, 5):
        _m(db, s, "Gateway", "gateway", 1)
        _m(db, s, "Glasfaser-Router", "upstream", 0 if 50 <= s <= 150 else 1)
    _isp(db, "restart", 65, 170)            # Glasfaser-Router war weg → lokal
    for s in range(1000, 1500, 5):
        _m(db, s, "Gateway", "gateway", 1)
        _m(db, s, "Glasfaser-Router", "upstream", 1)
    _isp(db, "real", 1050, 1300)            # Glasfaser-Router erreichbar → Provider
    reclassify_history(db)
    by_id = {e["event_id"]: e for e in db.get_events(limit=10)}
    assert by_id["restart"]["event_type"] == "LOCAL_NETWORK_FAILURE"
    assert by_id["restart"]["description"] == UPSTREAM_FAULT_DESCRIPTION
    assert by_id["real"]["event_type"] == "ISP_FAILURE"


# ---------------------------------------------------------------------------
# Provider-Nachweis über den Wechsel hinweg
# ---------------------------------------------------------------------------

def _fb(db, ts, row):
    db.insert_fritzbox_status(timestamp=ts.isoformat(), reachable=1,
                              downstream_sync_mbps=row.get("downstream_sync_mbps"),
                              upstream_sync_mbps=row.get("upstream_sync_mbps"),
                              physical_link_status=row.get("physical_link_status"),
                              dsl_link_status=row.get("dsl_link_status"),
                              connection_status=row.get("connection_status"),
                              dsl_down_max_mbps=row.get("dsl_down_max_mbps"),
                              dsl_down_snr_db=row.get("dsl_down_snr_db"),
                              dsl_down_attenuation_db=row.get("dsl_down_attenuation_db"))


def _speed(db, ts, down, up, sync=None):
    db.insert_speedtest(SpeedTestRow(timestamp=ts.isoformat(), download_mbps=down, upload_mbps=up,
                                     latency_ms=10.0, jitter_ms=1.0, server="cf", success=1,
                                     fritz_down_sync_mbps=sync))


@pytest.fixture
def switched_db(tmp_path):
    """10 Tage DSL (~49 Mbit/s, Sync 125), dann 7 Tage Glasfaser (~85 Mbit/s, WAN-Port 1000)."""
    db = Database(tmp_path / "t.db")
    now = datetime.now(timezone.utc).replace(microsecond=0)
    switch = now - timedelta(days=7)
    for h in range(0, 17 * 24, 3):
        ts = now - timedelta(days=17) + timedelta(hours=h)
        if ts < switch:
            _fb(db, ts, DSL_ROW)
            _speed(db, ts, 49.0 + (h % 2), 26.0, sync=125.5)
        else:
            _fb(db, ts, FIBER_ROW)
            _speed(db, ts, 84.0 + (h % 5), 38.0)
    return db, switch


def _cfg(switch, contract=0.0, link=0.0):
    cfg = AppConfig()
    cfg.fritzbox.access_type = "fiber"
    cfg.fritzbox.access_since = switch.isoformat()
    cfg.fritzbox.contract_download_mbps = contract
    cfg.speedtest.local_link_mbps = link
    cfg.targets_local = [TargetConfig("Gateway", "auto", "gateway"),
                         TargetConfig("Glasfaser-Router", "192.168.1.1", "upstream")]
    return cfg


def test_analysis_keeps_dsl_history_but_no_dsl_values_as_current(switched_db):
    db, switch = switched_db
    a = export._analyse(db, _cfg(switch), 30)
    assert a["kind"] == access.FIBER
    assert a["fb_dsl_latest"] == {}                      # SNR 0 / Sync 1000 nicht als „aktuell“
    assert a["sync_down_avg"] is None                    # kein 1000-Mbit-„Sync“ im Mittel
    assert a["former_dsl"]["sync_down_avg"] == pytest.approx(125.5)
    assert a["former_dsl"]["snr_down"] == 15.0
    assert a["down_avg"] > 80                            # nur Messungen seit dem Wechsel
    assert a["former_speed"]["down_avg"] == pytest.approx(49.5, abs=0.6)
    assert a["local_link"] == 100.0 and a["link_detected"]


def test_contract_above_home_link_is_not_a_deviation(switched_db):
    db, switch = switched_db
    cfg = _cfg(switch, contract=300.0, link=100.0)
    a = export._analyse(db, cfg, 30)
    ev = export._evaluate_contract(a, 300.0, 0, 0)
    assert ev["unmeasurable"] and not ev["deviation"]
    summary = export._summarise(db, cfg, a, ev, export._chapters(True))
    assert summary["severity"] != "red"
    assert summary["throttle_pct"] is None
    assert any("nur mit 100 Mbit/s angebunden" in f for f in summary["findings"])
    assert not any("DSL" in f for f in summary["findings"])


def test_report_builds_across_the_switch(switched_db, tmp_path):
    db, switch = switched_db
    files = export.generate_provider_report(db, _cfg(switch, contract=85.0), tmp_path / "out", days=30)
    assert files["pdf"].stat().st_size > 1000
    header = files["fritzbox"].read_text(encoding="utf-8").splitlines()
    assert header[0].startswith("timestamp,line_type,")
    kinds = {line.split(",")[1] for line in header[1:]}
    assert kinds == {"dsl", "fiber"}
