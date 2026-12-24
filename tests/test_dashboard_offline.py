"""The dashboard must work without internet: an outage is when people open it.

Chart.js and the fonts come from CDNs. Up to 1.8.1 both blocked the page, and the first statement
of the script needed Chart.js. Without internet no number and no table appeared."""

from __future__ import annotations

import re
from pathlib import Path

TEMPLATE = Path(__file__).parent.parent / "dashboard" / "templates" / "index.html"


def test_external_files_do_not_block_the_page():
    html = TEMPLATE.read_text(encoding="utf-8")
    scripts = re.findall(r"<script[^>]*\bsrc=[^>]*>", html)
    styles = re.findall(r'<link[^>]*rel="stylesheet"[^>]*>', html)
    assert all(" async " in tag for tag in scripts), scripts
    assert all('media="print"' in tag for tag in styles), styles


def test_charts_are_drawn_only_when_chart_js_is_there():
    html = TEMPLATE.read_text(encoding="utf-8")
    helper = html.split("function drawChart(", 1)[1].split("\n}", 1)[0]
    assert "if (!window.Chart)" in helper
    assert helper.count("new Chart(") == html.count("new Chart(") == 1
    # The defaults are set by the onload handler, not while the page script runs.
    ready = html.split("function chartsReady(", 1)[1].split("\n}", 1)[0]
    assert ready.count("Chart.defaults.") == html.count("Chart.defaults.")
    assert 'onload="chartsReady()"' in html


def test_missing_charts_are_explained():
    html = TEMPLATE.read_text(encoding="utf-8")
    assert "body:not(.charts-ready) .spark-wrap::after" in html


def test_values_from_outside_are_escaped():
    html = TEMPLATE.read_text(encoding="utf-8")
    outside = r"\b(?:public_ipv[46]_\w+|r\.ipv[46]|r\.target_host|r\.tool|contract_note|\.description|\.output)\b"
    shown = [e for e in re.findall(r"\$\{([^{}]*)\}", html) if re.search(outside, e)]
    assert len(shown) >= 10
    assert [e for e in shown if not e.startswith("escHtml(")] == []
