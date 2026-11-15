"""
NetWatch – Anschlussart (DSL oder Glasfaser) erkennen.

Bis 06.11.2026 hing die FritzBox direkt an der DSL-Leitung. Seither steht ein
Glasfaser-Router davor und die FritzBox bekommt ihr Internet über den WAN-Port
(LAN-Kabel). Über TR-064 meldet sie dann weiter Werte, die nach DSL aussehen,
aber nichts mehr über den Anschluss sagen:

  * „Sync“ 1000/1000 Mbit/s = Geschwindigkeit des WAN-Ports zum Glasfaser-Router,
  * SNR-Marge und Dämpfung 0 dB, kein DSL-Linkstatus mehr.

Deshalb wird jede gespeicherte FritzBox-Zeile einzeln eingeordnet. So bleibt die
DSL-Historie bis zum Wechsel richtig auswertbar, und neue Zeilen werden nie als
DSL-Werte ausgegeben.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Optional

DSL = "dsl"
FIBER = "fiber"          # Glasfaser (bzw. allgemein: FritzBox hinter externem Router/Modem)
UNKNOWN = "unknown"

_LABEL = {DSL: "DSL", FIBER: "Glasfaser", UNKNOWN: "unbekannt"}


def _num(v: Any) -> float:
    try:
        return float(v) if v is not None else 0.0
    except (TypeError, ValueError):
        return 0.0


def classify_sample(row: dict[str, Any]) -> str:
    """Einordnung einer fritzbox_status-Zeile (dict aus der Datenbank).

    DSL, sobald die FritzBox einen DSL-Linkstatus meldet (Up/Down/Initializing –
    auch während eines DSL-Ausfalls) oder echte Leitungswerte (SNR, Dämpfung,
    phys. Maximum > 0). Sonst, wenn die Box überhaupt Werte geliefert hat:
    Glasfaser/WAN-Port. Zeilen ohne Werte (Box nicht erreichbar) = unbekannt."""
    if not row:
        return UNKNOWN
    if (row.get("dsl_link_status") or "").strip():
        return DSL
    for key in ("dsl_down_snr_db", "dsl_down_attenuation_db", "dsl_down_max_mbps",
                "dsl_up_snr_db", "dsl_up_attenuation_db", "dsl_up_max_mbps"):
        if _num(row.get(key)) > 0:
            return DSL
    if row.get("downstream_sync_mbps") is not None or (row.get("physical_link_status") or "").strip():
        return FIBER
    return UNKNOWN


def classify_status(fb: Any) -> str:
    """Einordnung eines frisch gelesenen FritzBoxStatus (src/fritzbox.py)."""
    if fb is None or not getattr(fb, "reachable", False):
        return UNKNOWN
    return classify_sample({
        "dsl_link_status": fb.dsl_link_status,
        "dsl_down_snr_db": fb.dsl_downstream_noise_margin_db,
        "dsl_up_snr_db": fb.dsl_upstream_noise_margin_db,
        "dsl_down_attenuation_db": fb.dsl_downstream_attenuation_db,
        "dsl_up_attenuation_db": fb.dsl_upstream_attenuation_db,
        "dsl_down_max_mbps": fb.dsl_downstream_max_mbps,
        "dsl_up_max_mbps": fb.dsl_upstream_max_mbps,
        "downstream_sync_mbps": fb.downstream_sync_mbps,
        "physical_link_status": fb.physical_link_status,
    })


def current_kind(cfg_fritz: Any, latest: Optional[dict[str, Any]]) -> str:
    """Anschlussart jetzt: aus der Konfiguration (access_type dsl/fiber) oder,
    bei "auto", aus der letzten FritzBox-Zeile."""
    forced = (getattr(cfg_fritz, "access_type", "auto") or "auto").lower()
    if forced in (DSL, FIBER):
        return forced
    return classify_sample(latest or {})


def label(kind: str) -> str:
    return _LABEL.get(kind, kind)


def access_since(cfg_fritz: Any) -> Optional[datetime]:
    """Beginn des aktuellen Anschlusses (fritzbox.access_since) als aware UTC-Zeit, sonst None."""
    raw = (getattr(cfg_fritz, "access_since", "") or "").strip()
    if not raw:
        return None
    try:
        dt = datetime.fromisoformat(raw)
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.astimezone()       # naive = Ortszeit des Containers
    return dt.astimezone(timezone.utc)


def split_samples(rows: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    """FritzBox-Zeilen nach Anschlussart gruppieren."""
    out: dict[str, list[dict[str, Any]]] = {DSL: [], FIBER: [], UNKNOWN: []}
    for r in rows:
        out[classify_sample(r)].append(r)
    return out


def speed_reference(contract_mbps: float, local_link_mbps: float) -> tuple[float, bool]:
    """Bezugswert für „kommt genug an?“ bei Glasfaser: der Vertragswert, aber höchstens
    das, was das Messgerät über seine eigene Anbindung überhaupt messen kann
    (100-Mbit-Strecke → rund 94 Mbit/s netto). Gibt (Bezugswert, durch_Heimnetz_begrenzt)."""
    contract = _num(contract_mbps)
    link = _num(local_link_mbps)
    cap = link * 0.94 if link > 0 else 0.0
    if contract > 0 and cap > 0 and cap < contract:
        return cap, True
    if contract > 0:
        return contract, False
    return cap, cap > 0


def looks_capped(downloads: list[float], tolerance: float = 0.12) -> Optional[float]:
    """Hinweis auf eine Messgrenze im Heimnetz: liegen fast alle Downloads knapp unter
    einem harten Deckel (typisch ~88–94 Mbit/s bei 100-Mbit-Strecke, ~900 bei Gigabit)?
    Gibt den vermuteten Deckel in Mbit/s zurück, sonst None."""
    vals = sorted(v for v in downloads if v)
    if len(vals) < 20:
        return None
    top = vals[int(len(vals) * 0.95)]
    for link in (100.0, 1000.0):
        if 0.80 * link <= top <= 0.96 * link:
            near = sum(1 for v in vals if v >= top * (1 - tolerance))
            if near / len(vals) >= 0.5:
                return link
    return None


def speed_assessment(kind: str, download_mbps: Optional[float], sync_down_mbps: Optional[float],
                     contract_mbps: float, local_link_mbps: float,
                     threshold: float) -> tuple[Optional[float], str]:
    """Einordnung eines Speedtests für das Log: (Verhältnis oder None, Text).

    DSL: gemessener Download gegen die DSL-Sync-Rate (wie bisher).
    Glasfaser: die FritzBox meldet nur den WAN-Port (1000) – Bezug ist der Vertragswert,
    höchstens aber die Anbindung des Messgeräts (speed_reference)."""
    if download_mbps is None:
        return None, ""
    if kind == DSL and sync_down_mbps:
        ratio = download_mbps / sync_down_mbps
        pct = ratio * 100
        if ratio < threshold:
            return ratio, (f" — WARNUNG: nur {pct:.0f}% der DSL-Leitung (Sync {sync_down_mbps:.1f} Mbit/s)"
                           f" → Drosselung im Providernetz wahrscheinlich")
        return ratio, f" ({pct:.0f}% der DSL-Leitung, Sync {sync_down_mbps:.1f} Mbit/s)"
    if kind == DSL:
        return None, ""
    ref, capped = speed_reference(contract_mbps, local_link_mbps)
    if not ref:
        return None, " (Glasfaser: kein Vertragswert hinterlegt, kein Vergleich)"
    ratio = download_mbps / ref
    pct = ratio * 100
    what = (f"Messgrenze Heimnetz {local_link_mbps:.0f} Mbit/s ≈ {ref:.0f} netto" if capped
            else f"Vertrag {ref:.0f} Mbit/s")
    if ratio < threshold:
        return ratio, f" — WARNUNG: nur {pct:.0f}% ({what}) → Anschluss liefert deutlich weniger"
    return ratio, f" ({pct:.0f}% – {what})"


def speedtest_has_line_sync(row: dict[str, Any], cfg_fritz: Any) -> bool:
    """Trägt diese Speedtest-Zeile eine echte DSL-Sync-Rate? Nein, wenn sie nach dem
    Anschlusswechsel liegt, wenn die Anschlussart fest auf Glasfaser steht (ohne
    Wechseldatum) oder wenn der „Sync“ 1000/1000 ist – das ist der WAN-Port hinter einem
    Glasfaser-Router, keine DSL-Leitung (gespeichert vom 06.11.2026 bis 1.8.0)."""
    down, up = row.get("fritz_down_sync_mbps"), row.get("fritz_up_sync_mbps")
    if not down:
        return False
    if _num(down) >= 1000 and _num(up) >= 1000:
        return False
    since = access_since(cfg_fritz)
    if since is not None:
        try:
            ts = datetime.fromisoformat(row.get("timestamp") or "")
            if ts.tzinfo is None:
                ts = ts.replace(tzinfo=timezone.utc)
            return ts < since
        except ValueError:
            return True
    return (getattr(cfg_fritz, "access_type", "auto") or "auto").lower() != FIBER
