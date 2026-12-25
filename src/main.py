"""
NetWatch – Main orchestrator.
Starts the monitoring loop, statistics scheduler, web dashboard, and report generator.
"""

from __future__ import annotations

import json
import logging
import os
import platform
import signal
import socket
import sys
import threading
import time
from dataclasses import asdict
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Optional

# Resolve project root so imports work regardless of CWD
_PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_PROJECT_ROOT))

from src import access
from src.classifier import Classifier, EventType
from src.config import AppConfig, TargetConfig, load_config
from src.database import Database, DailyStatRow, EventRow, MeasurementRow, PublicIpRow, SpeedTestRow, TracerouteRow
from src.docker_stats import read_docker_stats_snapshot
from src.fritzbox import read_fritzbox_status, read_fritzbox_log
from src.monitor import NetworkMonitor, get_public_ip
from src.notifier import Notifier
from src.reports import generate_monthly_report
from src.resources import sample_resources
from src.router_fault import reclassify_history, reject_router_fault
from src.speedtest import run_speedtest
from src.statistics import RECOVERY_TARGET_TYPE, compute_daily_stats, compute_monthly_stats, events_by_day, stale_event_end
from src.storage import export_events_csv, setup_logging, write_evidence_file
from src.traceroute import run_diagnostics

logger = logging.getLogger(__name__)

# Timeout per provider for the public-IP lookup (runs in a background thread, see _refresh_public_ip)
_IP_LOOKUP_TIMEOUT = 5
# Marker for the last full VACUUM (the date survives restarts; see _vacuum_if_needed)
_VACUUM_MARKER = _PROJECT_ROOT / "database" / ".last_vacuum"


# ---------------------------------------------------------------------------
# Orchestrator
# ---------------------------------------------------------------------------


class NetWatch:
    def __init__(self, config_path: Optional[Path] = None) -> None:
        self.cfg = load_config(config_path)

        # Setup directories
        for d in ("logs", "data", "database", "reports", "data/evidence"):
            (_PROJECT_ROOT / d).mkdir(parents=True, exist_ok=True)

        # Setup logging
        setup_logging(
            _PROJECT_ROOT / "logs",
            level=self.cfg.logging.level,
            max_bytes=self.cfg.logging.max_bytes,
            backup_count=self.cfg.logging.backup_count,
        )

        self.db = Database(
            db_path=_PROJECT_ROOT / self.cfg.database.path,
            wal_mode=self.cfg.database.wal_mode,
        )
        self.monitor = NetworkMonitor(
            ping_count=self.cfg.monitoring.ping_count,
            ping_timeout=self.cfg.monitoring.ping_timeout_seconds,
            dns_timeout=float(self.cfg.monitoring.dns_timeout_seconds),
        )
        self.classifier = Classifier(
            failure_threshold=self.cfg.monitoring.failure_threshold,
            recovery_threshold=self.cfg.monitoring.recovery_threshold,
            latency_critical_ms=self.cfg.thresholds.latency_critical_ms,
            packet_loss_critical_percent=self.cfg.thresholds.packet_loss_critical_percent,
            min_affected_targets=self.cfg.thresholds.min_affected_targets,
        )
        self.notifier = Notifier(self.cfg.notifications)

        self._stop_event = threading.Event()
        self._last_public_ip_check = 0.0
        self._ip_thread: Optional[threading.Thread] = None
        self._last_daily_stats = ""   # date string of last computed stats
        self._last_report_date = ""   # date string of last auto-generated report
        self._last_traceroute_time: dict[str, float] = {}
        self._last_vacuum_date = ""

        # Persist current config snapshot
        self.db.save_config_snapshot(
            json.dumps(
                {
                    "interval_seconds": self.cfg.monitoring.interval_seconds,
                    "targets": len(self.cfg.all_targets),
                    "hostname": socket.gethostname(),
                }
            )
        )

        logger.info("NetWatch initialised – hostname=%s, targets=%d",
                    socket.gethostname(), len(self.cfg.all_targets))

    # ------------------------------------------------------------------
    # Public IP
    # ------------------------------------------------------------------

    def _refresh_public_ip(self, force: bool = False) -> None:
        """Start the public-IP lookup without blocking the measurement loop.

        The lookup talks to external services (several providers × timeout). Run inline, a slow or
        unreachable provider stalled the whole loop for up to a minute – leaving a gap in the
        measurements exactly when the network misbehaves. Only the very first lookup at startup
        (force=True) runs inline, so the first measurements already carry the IP."""
        now = time.monotonic()
        if not force and now - self._last_public_ip_check < self.cfg.public_ip.check_interval_seconds:
            return
        if self._ip_thread is not None and self._ip_thread.is_alive():
            return  # previous lookup still running – don't pile up threads
        self._last_public_ip_check = now
        if force:
            self._check_public_ip()
            return
        self._ip_thread = threading.Thread(target=self._check_public_ip, daemon=True, name="public-ip")
        self._ip_thread.start()

    def _check_public_ip(self) -> None:
        """Look up the public IP and record a change.

        A failed lookup (None, e.g. during an outage or when the lookup service hiccups) is *unknown*,
        not a change: the last known address is kept. Before 2026-09-24 every failed lookup was stored
        as a change and the recovery as a second one – the monthly report counted ~169 "IP changes"
        where only 15 real ones happened."""
        try:
            ipv4 = get_public_ip(self.cfg.public_ip.providers, timeout=_IP_LOOKUP_TIMEOUT)
            ipv6 = get_public_ip(self.cfg.public_ip.ipv6_providers, timeout=_IP_LOOKUP_TIMEOUT, version=6)
            latest = self.db.get_latest_public_ip()   # latest *known* address
            if ipv4 is None and ipv6 is None:
                logger.info("Public IP lookup failed – keeping last known address")
                return
            prev4 = latest.get("ipv4") if latest else None
            prev6 = latest.get("ipv6") if latest else None
            new4 = ipv4 if ipv4 is not None else prev4   # one family unknown → keep its last value
            new6 = ipv6 if ipv6 is not None else prev6
            changed = latest is not None and (new4 != prev4 or new6 != prev6)

            if changed or latest is None:
                self.db.insert_public_ip(
                    PublicIpRow(
                        timestamp=datetime.now(timezone.utc).isoformat(),
                        ipv4=new4,
                        ipv6=new6,
                        changed=1 if changed else 0,
                    )
                )
                if changed:
                    logger.warning("Public IP changed! was=%s now=%s (v6: %s→%s)", prev4, new4, prev6, new6)
                else:
                    logger.debug("Public IP: %s / %s", new4, new6)
            self.monitor.set_public_ips(new4, new6)
        except Exception as exc:  # never let the lookup thread die silently
            logger.error("Public IP check failed: %s", exc)

    # ------------------------------------------------------------------
    # Measurement loop
    # ------------------------------------------------------------------

    def _build_target_list(self) -> list[tuple[str, str, str, Optional[str]]]:
        result: list[tuple[str, str, str, Optional[str]]] = []
        gw = self.monitor.gateway
        for t in self.cfg.all_targets:
            host = gw if t.host == "auto" and gw else t.host
            if not host:
                continue
            result.append((t.name, host, t.type, t.nameserver))
        return result

    def _run_measurement_cycle(self) -> None:
        cycle_start = time.monotonic()

        self.monitor.refresh_gateway()
        self.classifier.set_gateway(self.monitor.gateway, self.monitor.interface)
        self._refresh_public_ip()

        targets = self._build_target_list()
        results = self.monitor.measure_all(targets)

        cycle_seconds = round(time.monotonic() - cycle_start, 2)
        if cycle_seconds > self.cfg.monitoring.interval_seconds:
            logger.warning(
                "Measurement cycle took %.2fs, longer than the configured "
                "%ss interval — host may be under load, which can produce "
                "false-positive timeouts that look like network outages.",
                cycle_seconds, self.cfg.monitoring.interval_seconds,
            )

        # Resource snapshot for this cycle (used for diagnosing whether the
        # host itself was under load when a measurement looked like a failure)
        resources = sample_resources()
        now_iso = datetime.now(timezone.utc).isoformat()
        self.db.insert_system_resource(
            timestamp=now_iso,
            cpu_percent=resources.cpu_percent,
            ram_percent=resources.ram_percent,
            ram_used_mb=resources.ram_used_mb,
            load_avg_1m=resources.load_avg_1m,
            load_avg_5m=resources.load_avg_5m,
            load_avg_15m=resources.load_avg_15m,
            cpu_temp_celsius=resources.cpu_temp_celsius,
            measurement_cycle_seconds=cycle_seconds,
            network_interface=self.monitor.interface,
        )

        # Persist measurements
        for r in results:
            self.db.insert_measurement(
                MeasurementRow(
                    timestamp=r.timestamp,
                    target_name=r.target_name,
                    target_host=r.target_host,
                    target_type=r.target_type,
                    reachable=1 if r.reachable else 0,
                    latency_ms=r.latency_ms,
                    packet_loss_percent=r.packet_loss_percent,
                    jitter_ms=r.jitter_ms,
                    dns_resolution_ms=r.dns_resolution_ms,
                    public_ipv4=r.public_ipv4,
                    public_ipv6=r.public_ipv6,
                    gateway_reachable=1 if r.gateway_reachable else 0,
                    error_message=r.error_message,
                )
            )

        # Classify
        changed_events = self.classifier.process(results)

        for ev in changed_events:
            logger.info(
                "EVENT %s %s confidence=%.0f%% %s",
                "OPENED" if ev.is_open else "CLOSED",
                ev.event_type.value,
                ev.confidence_score * 100,
                ev.description,
            )

            # Resource fields only set at event creation (the moment that
            # matters for diagnosing the cause); upsert_event ignores them
            # on the UPDATE path so closing an event won't overwrite them.
            self.db.upsert_event(
                EventRow(
                    event_id=ev.event_id,
                    event_type=ev.event_type.value,
                    started_at=ev.started_at,
                    ended_at=ev.ended_at,
                    duration_seconds=ev.duration_seconds,
                    confidence_score=ev.confidence_score,
                    description=ev.description,
                    public_ipv4_before=ev.public_ipv4_before,
                    public_ipv4_during=ev.public_ipv4_during,
                    public_ipv4_after=ev.public_ipv4_after,
                    public_ipv6_before=ev.public_ipv6_before,
                    public_ipv6_during=ev.public_ipv6_during,
                    public_ipv6_after=ev.public_ipv6_after,
                    gateway_ip=ev.gateway_ip,
                    hostname=ev.hostname,
                    network_interface=ev.network_interface,
                    extra_json=ev.extra_json(),
                    cpu_percent=resources.cpu_percent,
                    ram_percent=resources.ram_percent,
                    load_avg_1m=resources.load_avg_1m,
                    cpu_temp_celsius=resources.cpu_temp_celsius,
                    measurement_cycle_seconds=cycle_seconds,
                )
            )

            # Tag this cycle's resource sample with the event it triggered,
            # so the system_resources table is directly queryable per-event.
            if ev.is_open:
                self.db.insert_system_resource(
                    timestamp=now_iso,
                    cpu_percent=resources.cpu_percent,
                    ram_percent=resources.ram_percent,
                    ram_used_mb=resources.ram_used_mb,
                    load_avg_1m=resources.load_avg_1m,
                    load_avg_5m=resources.load_avg_5m,
                    load_avg_15m=resources.load_avg_15m,
                    cpu_temp_celsius=resources.cpu_temp_celsius,
                    measurement_cycle_seconds=cycle_seconds,
                    event_id=ev.event_id,
                    network_interface=self.monitor.interface,
                )

                # Capture FritzBox line state at the moment the event fired.
                # If the FritzBox shows the WAN connection dropped (low uptime
                # / status not Connected / physical link Down), that's strong
                # independent evidence the fault is on the ISP line, not the
                # Pi. If the line is healthy but external targets are gone,
                # the fault is upstream of the FritzBox in the ISP's network.
                if self.cfg.fritzbox.enabled:
                    try:
                        fb = read_fritzbox_status(
                            self.cfg.fritzbox.host,
                            timeout=self.cfg.fritzbox.timeout_seconds,
                            username=self.cfg.fritzbox.username or None,
                            password=self.cfg.fritzbox.password or None,
                        )
                        self.db.insert_fritzbox_status(
                            timestamp=now_iso,
                            reachable=1 if fb.reachable else 0,
                            downstream_sync_mbps=fb.downstream_sync_mbps,
                            upstream_sync_mbps=fb.upstream_sync_mbps,
                            physical_link_status=fb.physical_link_status,
                            dsl_link_status=fb.dsl_link_status,
                            connection_status=fb.connection_status,
                            last_connection_error=fb.last_connection_error,
                            wan_uptime_seconds=fb.wan_uptime_seconds,
                            dsl_down_max_mbps=fb.dsl_downstream_max_mbps,
                            dsl_up_max_mbps=fb.dsl_upstream_max_mbps,
                            dsl_down_snr_db=fb.dsl_downstream_noise_margin_db,
                            dsl_up_snr_db=fb.dsl_upstream_noise_margin_db,
                            dsl_down_attenuation_db=fb.dsl_downstream_attenuation_db,
                            dsl_up_attenuation_db=fb.dsl_upstream_attenuation_db,
                            event_id=ev.event_id,
                        )
                        if fb.reachable:
                            logger.info(
                                "FritzBox @ event %s: link=%s conn=%s uptime=%ss lasterr=%s sync=%.1f/%.1f Mbit",
                                ev.event_id[:8],
                                fb.physical_link_status, fb.connection_status,
                                fb.wan_uptime_seconds, fb.last_connection_error,
                                fb.downstream_sync_mbps or 0.0,
                                fb.upstream_sync_mbps or 0.0,
                            )
                    except Exception as exc:
                        logger.debug("FritzBox read at event failed: %s", exc)

                # Per-container resource snapshot at the moment the event
                # fired, if a host-side snapshotter is set up (see
                # netwatch-docker-stats.sh). Rules out "some other
                # container was hogging the Pi" at the same granularity the
                # host-wide CPU/RAM snapshot already rules out the Pi as a
                # whole. Best-effort: silently absent on non-Docker setups.
                snapshot = read_docker_stats_snapshot(_PROJECT_ROOT / "data")
                if snapshot:
                    write_evidence_file(
                        _PROJECT_ROOT / "data", ev.event_id, snapshot,
                        suffix="docker_stats.txt",
                    )

            # Notifications
            if ev.is_open:
                self.notifier.notify_event_opened(ev)
                # Launch diagnostics in background thread
                if self.cfg.monitoring.traceroute_on_failure:
                    diag_targets = [h for _, h, t, _ns in targets if t == "icmp"]
                    if diag_targets:
                        threading.Thread(
                            target=self._run_diagnostics_bg,
                            args=(ev.event_id, diag_targets[0]),
                            daemon=True,
                        ).start()
            else:
                self.notifier.notify_event_closed(ev)
                # Save evidence file
                self._save_evidence(ev.event_id, ev.started_at)

        # Repeated traceroutes during active outage
        active = self.classifier.get_active_events()
        for ev in active:
            if ev.event_type in (EventType.ISP_FAILURE, EventType.ROUTING_FAILURE):
                last_tr = self._last_traceroute_time.get(ev.event_id, 0)
                if time.monotonic() - last_tr > self.cfg.monitoring.traceroute_repeat_interval:
                    diag_targets = [h for _, h, t, _ns in targets if t == "icmp"]
                    if diag_targets:
                        self._last_traceroute_time[ev.event_id] = time.monotonic()
                        threading.Thread(
                            target=self._run_diagnostics_bg,
                            args=(ev.event_id, diag_targets[0]),
                            daemon=True,
                        ).start()

    def _run_diagnostics_bg(self, event_id: str, host: str) -> None:
        try:
            tr_results = run_diagnostics(
                host,
                run_traceroute_flag=self.cfg.monitoring.traceroute_on_failure,
                run_mtr_flag=self.cfg.monitoring.mtr_on_failure,
            )
            for tr in tr_results:
                self.db.insert_traceroute(
                    TracerouteRow(
                        event_id=event_id,
                        timestamp=tr.timestamp,
                        target_host=tr.target_host,
                        tool=tr.tool,
                        output=tr.output,
                        duration_seconds=tr.duration_seconds,
                    )
                )
                # Also write evidence file
                write_evidence_file(
                    _PROJECT_ROOT / "data",
                    event_id,
                    tr.output,
                    suffix=f"{tr.tool}.txt",
                )
        except Exception as exc:
            logger.error("Diagnostics thread error: %s", exc)

    def _save_evidence(self, event_id: str, started_at: str) -> None:
        """Save a JSON snapshot of the event for the evidence archive."""
        try:
            events = self.db.get_events(start=started_at, end=started_at)
            ev_list = [e for e in events if e.get("event_id") == event_id]
            if ev_list:
                content = json.dumps(ev_list[0], indent=2, default=str)
                write_evidence_file(
                    _PROJECT_ROOT / "data",
                    event_id,
                    content,
                    suffix="json",
                )
        except Exception as exc:
            logger.error("Evidence save error: %s", exc)

    # ------------------------------------------------------------------
    # Daily statistics
    # ------------------------------------------------------------------

    def _settle_open_events(self) -> None:
        """Before the first measurement: close the events a previous run left open and correct
        router faults."""
        changed: list[tuple[str, str]] = []
        days: set[date] = set()
        try:
            changed, days = self._close_stale_events(datetime.now(timezone.utc))
        except Exception as exc:
            logger.error("Closing stale events failed: %s", exc, exc_info=True)
        try:
            changed += reclassify_history(self.db)
        except Exception as exc:
            logger.error("Router-fault reclassification failed: %s", exc, exc_info=True)
        self._store_corrections(changed, days)

    def _close_stale_events(self, boot: datetime) -> tuple[list[tuple[str, str]], set[date]]:
        """Events still open at startup were left behind by a restart: the
        classifier keeps open events only in memory, so nothing would ever close
        them and the daily statistics would count them as downtime until
        midnight. End each at the last measurement before the restart gap.
        Returns (event_id, started_at) of the closed events and the days whose
        statistics have to be recomputed."""
        days: set[date] = set()
        closed: list[tuple[str, str]] = []
        for ev in self.db.get_open_events():
            try:
                start = datetime.fromisoformat(ev["started_at"])
                router_fault = "router_fault" in (ev.get("extra_json") or "")
                # Preferably the first measurement that shows the outage is over
                # (gateway / external IPs / DNS reachable again) …
                end_s, how = None, "erste Messung mit Verbindung"
                ttype = RECOVERY_TARGET_TYPE.get(ev["event_type"])
                if router_fault:
                    ttype = "icmp"     # Router-Störung: vorbei, wenn das Internet wieder da ist
                if ttype:
                    end_s = self.db.first_recovery(ev["started_at"], boot.isoformat(), ttype)
                # … otherwise the last measurement before the restart gap.
                if end_s is None:
                    stamps = self.db.get_measurement_timestamps(ev["started_at"], boot.isoformat())
                    end_s, how = stale_event_end(ev["started_at"], stamps), "letzte Messung vor der Lücke"
                duration = (datetime.fromisoformat(end_s) - start).total_seconds()
                if router_fault:
                    extra = json.loads(ev["extra_json"])
                    if reject_router_fault(extra, duration):
                        self.db.reclassify_event(
                            ev["event_id"], "ISP_FAILURE",
                            extra.get("original_description") or ev["description"],
                            json.dumps(extra, ensure_ascii=False))
                self.db.close_stale_event(
                    ev["event_id"], end_s, duration,
                    "beim Start %s geschlossen (%s)" % (boot.isoformat(timespec="seconds"), how))
                closed.append((ev["event_id"], ev["started_at"]))
                logger.warning("Stale %s from %s closed at %s (%.0fs) after restart",
                               ev["event_type"], ev["started_at"], end_s, duration)
                d = start.astimezone(timezone.utc).date()
                while d <= datetime.now(timezone.utc).date():
                    days.add(d)
                    d += timedelta(days=1)
            except Exception as exc:
                logger.error("Could not close stale event %s: %s", ev.get("event_id"), exc)
        return closed, days

    def _reclassify_router_faults(self) -> None:
        """Correct old ISP_FAILURE events that were really router faults
        (router restarted / bumped)."""
        self._store_corrections(reclassify_history(self.db), set())

    def _store_corrections(self, events: list[tuple[str, str]], days: set[date]) -> None:
        """Write the evidence files of events that were closed or corrected
        afterwards, then recompute the statistics of `days` and of the days on
        which these events started. The files come first: the statistics take
        longer and may fail."""
        for event_id, started_at in dict(events).items():
            self._save_evidence(event_id, started_at)
        days = days | {datetime.fromisoformat(started_at).astimezone(timezone.utc).date()
                       for _, started_at in events}
        for d in sorted(days):
            try:
                self._compute_and_store_daily_stats(d)
            except Exception as exc:
                logger.error("Daily stats for %s failed: %s", d, exc, exc_info=True)

    def _compute_daily_stats_if_needed(self) -> None:
        # The rows are UTC days. With the local date yesterday's row was finalised
        # one or two hours early and missed every outage in that time.
        today = datetime.now(timezone.utc).date()
        yesterday = today - timedelta(days=1)

        # Finalise yesterday's stats once, right after the day rolls over.
        if self._last_daily_stats != yesterday.isoformat():
            self._last_daily_stats = yesterday.isoformat()
            self._compute_and_store_daily_stats(yesterday)

        # Always refresh *today* on every maintenance tick. The previous logic
        # only ever aggregated yesterday, so outages from the current day —
        # and on the 1st of a month the entire month — were missing from the
        # daily_statistics table, and therefore from the monthly rollup, the
        # dashboard overview cards and the provider report, until the next
        # midnight.
        self._compute_and_store_daily_stats(today)

    def _correct_old_daily_stats(self) -> None:
        """Rows of older versions miss outages in the first one or two hours after local midnight
        and the part of an outage after midnight UTC. Recompute what comes from the events; latency
        and packet loss stay, their measurements may be deleted already."""
        kept = ("avg_latency_ms", "max_latency_ms", "avg_packet_loss_percent")
        corrected = 0
        now = datetime.now(timezone.utc)
        rows = self.db.get_daily_stats()
        first = min((r["date_str"] for r in rows), default="")
        events = events_by_day(self.db.get_event_spans(first, now.isoformat()), now)
        for row in rows:
            day = date.fromisoformat(row["date_str"])
            stats = asdict(compute_daily_stats(events.get(day, []), [], day, now=now))
            stats.update({k: row[k] for k in kept})
            if any(row[k] != v for k, v in stats.items()):
                self.db.upsert_daily_stat(DailyStatRow(**stats))
                corrected += 1
        if corrected:
            logger.info("Daily statistics of %d days corrected from the stored events", corrected)

    def _compute_and_store_daily_stats(self, target_date: date) -> None:
        day = target_date.isoformat()
        start, end = f"{day}T00:00:00", f"{target_date + timedelta(days=1)}T00:00:00"
        stats = compute_daily_stats(self.db.get_event_spans(start, end),
                                    self.db.get_measurements_range(start=start, end=end),
                                    target_date, now=datetime.now(timezone.utc))
        self.db.upsert_daily_stat(DailyStatRow(**asdict(stats)))
        logger.info(
            "Daily stats computed for %s: availability=%.3f%% downtime=%ss outages=%d",
            day, stats.availability_percent, stats.downtime_seconds, stats.outage_count,
        )

    # ------------------------------------------------------------------
    # Vacuum
    # ------------------------------------------------------------------

    def _vacuum_if_needed(self) -> None:
        today = date.today().isoformat()
        if self._last_vacuum_date != today:
            self._last_vacuum_date = today
            try:
                retention = self.cfg.database.measurement_retention_days
                cutoff = (datetime.now(timezone.utc) - timedelta(days=retention)).isoformat()
                deleted = self.db.prune_measurements(cutoff)
                if deleted:
                    logger.info("Pruned %d old measurement rows (>%d days)", deleted, retention)
            except Exception as exc:
                logger.error("measurements pruning failed: %s", exc)
            try:
                cutoff = (datetime.now(timezone.utc) - timedelta(days=14)).isoformat()
                deleted = self.db.prune_system_resources(cutoff)
                if deleted:
                    logger.info("Pruned %d old system_resources rows (>14 days)", deleted)
            except Exception as exc:
                logger.error("system_resources pruning failed: %s", exc)
            try:
                cutoff = (datetime.now(timezone.utc) - timedelta(days=90)).isoformat()
                deleted = self.db.prune_fritzbox_status(cutoff)
                if deleted:
                    logger.info("Pruned %d old fritzbox_status rows (>90 days)", deleted)
            except Exception as exc:
                logger.error("fritzbox_status pruning failed: %s", exc)
            # VACUUM only every `vacuum_interval_days` (config). It rewrites the whole file (~1 GB) and
            # holds the DB lock meanwhile; until 2026-09-24 it ran daily although the config said 7 days.
            # In between, pages freed by the prunes are simply reused by new rows.
            try:
                if self._vacuum_due(today):
                    self.db.vacuum()
                    _VACUUM_MARKER.write_text(today)
            except Exception as exc:
                logger.error("Vacuum failed: %s", exc)

    def _vacuum_due(self, today: str) -> bool:
        interval = self.cfg.database.vacuum_interval_days
        if interval <= 0:
            return False
        try:
            last = date.fromisoformat(_VACUUM_MARKER.read_text().strip())
        except (OSError, ValueError):
            return True  # never vacuumed (or marker unreadable) → do it once now
        return (date.fromisoformat(today) - last).days >= interval

    # ------------------------------------------------------------------
    # PDF report generation
    # ------------------------------------------------------------------

    def _generate_monthly_report(
        self, year: int, month: int
    ) -> None:
        import calendar

        start = f"{year}-{month:02d}-01"
        last_day = calendar.monthrange(year, month)[1]
        end = f"{year}-{month:02d}-{last_day:02d}"

        all_events = self.db.get_events(start=start + "T00:00:00", end=end + "T23:59:59", limit=2000)
        isp_events = [e for e in all_events if e["event_type"] == "ISP_FAILURE"]
        traceroutes = self.db.get_traceroutes(limit=20)
        daily_stats = self.db.get_daily_stats(start=start, end=end)

        monthly = compute_monthly_stats(daily_stats, year, month)

        # Everything up to the end of the month (earlier rows are needed to know the address at the
        # start of the month); the report itself only counts changes within the month.
        ip_history = self.db.get_public_ip_history(limit=5000, until=end + "T23:59:59")

        out_path = generate_monthly_report(
            output_dir=_PROJECT_ROOT / self.cfg.reports.output_dir,
            hostname=socket.gethostname(),
            year=year,
            month=month,
            monthly_stats=monthly,
            all_events=all_events,
            isp_events=isp_events,
            traceroutes=traceroutes,
            daily_stats=daily_stats,
            ip_history=ip_history,
        )
        logger.info("Monthly report generated: %s", out_path)

    # ------------------------------------------------------------------
    # Automatic report scheduling
    # ------------------------------------------------------------------

    def _maybe_generate_report(self) -> None:
        """Generate the monthly PDF report once per day, at or after the
        configured generate_time. Reads reports.auto_generate / generate_time
        from the config (previously these settings were ignored)."""
        if not self.cfg.reports.auto_generate:
            return
        now = datetime.now()
        today_str = now.date().isoformat()
        if self._last_report_date == today_str:
            return
        try:
            hh, mm = (int(x) for x in self.cfg.reports.generate_time.split(":"))
        except Exception:
            hh, mm = 6, 0
        if (now.hour, now.minute) < (hh, mm):
            return
        self._last_report_date = today_str
        try:
            self._finalize_previous_month_report(now.date())
        except Exception as exc:
            logger.error("Final report of the previous month failed: %s", exc, exc_info=True)
        try:
            self._generate_monthly_report(now.year, now.month)
        except Exception as exc:
            logger.error("Auto report generation failed: %s", exc, exc_info=True)

    def _finalize_previous_month_report(self, today: date) -> bool:
        """The daily run only ever rewrote the *current* month's report, so the
        last version of a month was the one from 06:00 on its last day — the
        rest of that day (and any later correction) never made it into the PDF.
        Rewrite the previous month's report once after the month has ended:
        only if it exists (NetWatch was running that month) and was last
        written before the 1st. Returns True if it was regenerated."""
        first = today.replace(day=1)
        prev = first - timedelta(days=1)
        path = (_PROJECT_ROOT / self.cfg.reports.output_dir
                / f"netwatch_report_{prev.year}_{prev.month:02d}.pdf")
        if not path.exists():
            return False
        if date.fromtimestamp(path.stat().st_mtime) >= first:
            return False
        logger.info("Abschlussbericht für %d-%02d wird nach Monatsende neu erzeugt",
                    prev.year, prev.month)
        self._generate_monthly_report(prev.year, prev.month)
        return True

    # ------------------------------------------------------------------
    # Dashboard
    # ------------------------------------------------------------------

    def _start_dashboard(self) -> threading.Thread:
        from src.dashboard import create_app

        app = create_app(self.db, self.cfg)

        def _run():
            import logging as _l
            _l.getLogger("werkzeug").setLevel(_l.WARNING)
            app.run(
                host=self.cfg.dashboard.host,
                port=self.cfg.dashboard.port,
                debug=False,
                use_reloader=False,
            )

        t = threading.Thread(target=_run, daemon=True, name="dashboard")
        t.start()
        logger.info(
            "Dashboard started: http://%s:%d",
            self.cfg.dashboard.host,
            self.cfg.dashboard.port,
        )
        return t

    # ------------------------------------------------------------------
    # Speed test (download/upload throughput, separate slow timer)
    # ------------------------------------------------------------------

    def _run_speedtest_once(self) -> None:
        try:
            result = run_speedtest(timeout=self.cfg.speedtest.timeout_seconds)

            # Read FritzBox line data at the same moment, so each speed
            # measurement carries its own independent line-capacity baseline.
            fb = None
            if self.cfg.fritzbox.enabled:
                try:
                    fb = read_fritzbox_status(
                        self.cfg.fritzbox.host,
                        timeout=self.cfg.fritzbox.timeout_seconds,
                        username=self.cfg.fritzbox.username or None,
                        password=self.cfg.fritzbox.password or None,
                    )
                except Exception as exc:
                    logger.debug("FritzBox read failed: %s", exc)
            line_kind = access.classify_status(fb)
            if line_kind != access.UNKNOWN and self.cfg.fritzbox.access_type in (access.DSL, access.FIBER):
                line_kind = self.cfg.fritzbox.access_type

            self.db.insert_speedtest(
                SpeedTestRow(
                    timestamp=result.timestamp,
                    download_mbps=result.download_mbps,
                    upload_mbps=result.upload_mbps,
                    latency_ms=result.latency_ms,
                    jitter_ms=result.jitter_ms,
                    server=result.server,
                    success=1 if result.success else 0,
                    error_message=result.error,
                    # Only a DSL sync is a line capacity. Behind a Glasfaser-Router the
                    # FritzBox reports its WAN port (1000) – no reference for the speedtest.
                    fritz_down_sync_mbps=fb.downstream_sync_mbps if line_kind == access.DSL else None,
                    fritz_up_sync_mbps=fb.upstream_sync_mbps if line_kind == access.DSL else None,
                    fritz_wan_uptime_seconds=fb.wan_uptime_seconds if fb and fb.reachable else None,
                    fritz_connection_status=fb.connection_status if fb and fb.reachable else None,
                    fritz_physical_link_status=fb.physical_link_status if fb and fb.reachable else None,
                )
            )

            # Also store a standalone FritzBox status sample
            if fb is not None:
                self.db.insert_fritzbox_status(
                    timestamp=result.timestamp,
                    reachable=1 if fb.reachable else 0,
                    downstream_sync_mbps=fb.downstream_sync_mbps,
                    upstream_sync_mbps=fb.upstream_sync_mbps,
                    physical_link_status=fb.physical_link_status,
                    dsl_link_status=fb.dsl_link_status,
                    connection_status=fb.connection_status,
                    last_connection_error=fb.last_connection_error,
                    wan_uptime_seconds=fb.wan_uptime_seconds,
                    dsl_down_max_mbps=fb.dsl_downstream_max_mbps,
                    dsl_up_max_mbps=fb.dsl_upstream_max_mbps,
                    dsl_down_snr_db=fb.dsl_downstream_noise_margin_db,
                    dsl_up_snr_db=fb.dsl_upstream_noise_margin_db,
                    dsl_down_attenuation_db=fb.dsl_downstream_attenuation_db,
                    dsl_up_attenuation_db=fb.dsl_upstream_attenuation_db,
                )

            if result.success:
                # Throttling assessment. DSL: measured throughput vs. the
                # FritzBox-negotiated sync rate (low throughput on a healthy,
                # high-sync line points upstream of the FritzBox, i.e. the ISP).
                # Glasfaser: vs. the contract, capped by the measuring device's
                # own link (see access.speed_assessment).
                throttle_note = ""
                if fb and fb.reachable:
                    _ratio, throttle_note = access.speed_assessment(
                        line_kind, result.download_mbps, fb.downstream_sync_mbps,
                        self.cfg.fritzbox.contract_download_mbps,
                        self.cfg.speedtest.local_link_mbps,
                        self.cfg.fritzbox.throttle_ratio_threshold,
                    )

                logger.info(
                    "Speedtest: down=%.1f Mbit/s up=%.1f Mbit/s latency=%.0fms%s",
                    result.download_mbps or 0.0,
                    result.upload_mbps or 0.0,
                    result.latency_ms or 0.0,
                    throttle_note,
                )
            else:
                logger.warning("Speedtest failed: %s", result.error)

            # Poll the FritzBox event log (sync changes, disconnects, cabling
            # defects). Requires credentials; runs on the same slow timer as
            # the speed test since the login adds overhead.
            if (self.cfg.fritzbox.enabled and self.cfg.fritzbox.password
                    and self.cfg.fritzbox.username):
                try:
                    log_result = read_fritzbox_log(
                        self.cfg.fritzbox.host,
                        self.cfg.fritzbox.username,
                        self.cfg.fritzbox.password,
                        timeout=self.cfg.fritzbox.timeout_seconds,
                    )
                    if log_result.reachable:
                        new_count = 0
                        cabling = 0
                        disconnects = 0
                        for e in log_result.entries:
                            inserted = self.db.insert_fritzbox_log_entry(
                                event_timestamp=e.timestamp,
                                message=e.message,
                                raw_date=e.raw_date,
                                raw_time=e.raw_time,
                                grp=e.group,
                                message_id=e.message_id,
                                category=e.category,
                                sync_down_kbps=e.sync_down_kbps,
                                sync_up_kbps=e.sync_up_kbps,
                                cabling_cost_kbps=e.cabling_cost_kbps,
                            )
                            if inserted:
                                new_count += 1
                                if e.category == "cabling_issue":
                                    cabling += 1
                                elif e.category == "disconnect":
                                    disconnects += 1
                        if new_count:
                            logger.info(
                                "FritzBox log: %d neue Einträge (%d Verkabelung, %d Abbrüche)",
                                new_count, cabling, disconnects,
                            )
                except Exception as exc:
                    logger.debug("FritzBox log poll failed: %s", exc)
        except Exception as exc:
            logger.error("Speedtest run error: %s", exc, exc_info=True)

    def _start_speedtest_loop(self) -> Optional[threading.Thread]:
        """
        Runs run_speedtest() on its own timer, independent of the main 5s
        monitoring loop — speed tests consume real bandwidth and take
        several seconds, so they must not block or skew the lightweight
        reachability measurements.
        """
        if not self.cfg.speedtest.enabled:
            logger.info("Speedtest disabled in config")
            return None

        interval = self.cfg.speedtest.interval_seconds

        def _loop():
            # Run one shortly after startup so the dashboard has data
            # quickly, then on the configured interval.
            self._stop_event.wait(15)
            while not self._stop_event.is_set():
                self._run_speedtest_once()
                self._stop_event.wait(interval)

        t = threading.Thread(target=_loop, daemon=True, name="speedtest")
        t.start()
        logger.info("Speedtest loop started – interval=%ds", interval)
        return t

    # ------------------------------------------------------------------
    # Run
    # ------------------------------------------------------------------

    def run(self) -> None:
        def _handle_signal(sig, frame):
            logger.info("Shutdown signal received (%s)", sig)
            self._stop_event.set()

        signal.signal(signal.SIGTERM, _handle_signal)
        signal.signal(signal.SIGINT, _handle_signal)

        self._settle_open_events()
        self._start_dashboard()
        self._start_speedtest_loop()
        self._refresh_public_ip(force=True)

        # Bring daily_statistics current on boot so the dashboard/monthly
        # rollup are right immediately instead of after the first ~100 cycles.
        try:
            self._correct_old_daily_stats()
            self._compute_daily_stats_if_needed()
        except Exception as exc:
            logger.error("Initial daily stats computation failed: %s", exc, exc_info=True)

        logger.info(
            "Monitoring started – interval=%ds targets=%d",
            self.cfg.monitoring.interval_seconds,
            len(self.cfg.all_targets),
        )

        cycle = 0
        while not self._stop_event.is_set():
            t_start = time.monotonic()
            try:
                self._run_measurement_cycle()
                cycle += 1

                # Every ~100 cycles: maintenance tasks
                if cycle % 100 == 0:
                    self._reclassify_router_faults()
                    self._compute_daily_stats_if_needed()
                    self._maybe_generate_report()

                # Once per day: vacuum
                if cycle % (86400 // max(1, self.cfg.monitoring.interval_seconds)) == 0:
                    self._vacuum_if_needed()

            except Exception as exc:
                logger.error("Measurement cycle error: %s", exc, exc_info=True)

            elapsed = time.monotonic() - t_start
            sleep_time = max(0.0, self.cfg.monitoring.interval_seconds - elapsed)
            self._stop_event.wait(sleep_time)

        logger.info("NetWatch stopped.")


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------


def main() -> None:
    nw = NetWatch()
    nw.run()


if __name__ == "__main__":
    main()
