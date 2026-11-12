"""Monthly report finalised after month end (2026-11-12): the daily 06:00 run only rewrote the
current month, so the September report stopped on 30.09. at 06:04 and missed six provider
outages of that day, including the longest of the month (22m 43s)."""

from __future__ import annotations

import os
import sys
import types
from datetime import date, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

import src.main as main_mod


def _watch(tmp_path, monkeypatch):
    monkeypatch.setattr(main_mod, "_PROJECT_ROOT", tmp_path)
    (tmp_path / "reports").mkdir()
    nw = main_mod.NetWatch.__new__(main_mod.NetWatch)
    nw.cfg = types.SimpleNamespace(reports=types.SimpleNamespace(output_dir="reports"))
    nw.generated = []
    nw._generate_monthly_report = lambda y, m: nw.generated.append((y, m))
    return nw


def _report(tmp_path, name, written: datetime):
    p = tmp_path / "reports" / name
    p.write_bytes(b"%PDF")
    ts = written.timestamp()
    os.utime(p, (ts, ts))
    return p


def test_previous_month_is_rewritten_once_after_month_end(tmp_path, monkeypatch):
    nw = _watch(tmp_path, monkeypatch)
    p = _report(tmp_path, "netwatch_report_2026_09.pdf", datetime(2026, 9, 30, 6, 4))
    assert nw._finalize_previous_month_report(date(2026, 10, 1)) is True
    assert nw.generated == [(2026, 9)]
    os.utime(p, (datetime(2026, 10, 1, 6, 1).timestamp(),) * 2)   # what the regeneration does
    assert nw._finalize_previous_month_report(date(2026, 10, 2)) is False
    assert nw.generated == [(2026, 9)]


def test_january_finalises_december(tmp_path, monkeypatch):
    nw = _watch(tmp_path, monkeypatch)
    _report(tmp_path, "netwatch_report_2026_12.pdf", datetime(2026, 12, 31, 6, 0))
    assert nw._finalize_previous_month_report(date(2027, 1, 1)) is True
    assert nw.generated == [(2026, 12)]


def test_no_report_without_data_month(tmp_path, monkeypatch):
    # NetWatch was not running last month → no report existed → none is invented
    nw = _watch(tmp_path, monkeypatch)
    assert nw._finalize_previous_month_report(date(2026, 10, 1)) is False
    assert nw.generated == []
