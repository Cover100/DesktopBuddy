"""Tests for workout/bundle_to_progmem.py (zero-CDN, no-eval, <=90KB gz budget, PROGMEM output)."""
from __future__ import annotations

import gzip
from pathlib import Path

import pytest

import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from workout.bundle_to_progmem import BundleError, bundle_file, validate_html


def test_valid_inline_spa_bundles_deterministically(tmp_path: Path):
    html = (
        '<!doctype html><html><head><style>body{margin:0}</style></head>'
        '<body><svg xmlns="http://www.w3.org/2000/svg" style="display:none">'
        '<symbol id="ex-pullup" viewBox="0 0 64 64"><path d="M8 8h48"/></symbol></svg>'
        '<script>const x = 1 + 2;</script></body></html>'
    )
    src = tmp_path / "index.html"
    src.write_text(html, encoding="utf-8")
    out_h = tmp_path / "web_bundle.h"
    out_gz = tmp_path / "index.html.gz"

    info1 = bundle_file(src, out_header=out_h, out_gz=out_gz)
    info2 = bundle_file(src, out_header=out_h, out_gz=out_gz)

    assert info1["etag"] == info2["etag"]
    assert info1["gz_bytes"] <= 90 * 1024
    assert gzip.decompress(out_gz.read_bytes()).decode("utf-8") == html
    header = out_h.read_text(encoding="utf-8")
    assert f'#define WEB_BUNDLE_ETAG "{info1["etag"]}"' in header
    assert "static const uint8_t WEB_BUNDLE_GZ[] PROGMEM = {" in header


@pytest.mark.parametrize("bad_html", [
    '<script src="https://cdn.example.com/app.js"></script>',
    '<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Inter">',
    '<style>@import url("https://cdn.example.com/a.css");</style>',
    '<style>body{background:url(https://example.com/bg.png)}</style>',
    '<script>eval("1+1")</script>',
    '<script>new Function("return 1")()</script>',
])
def test_rejects_external_cdns_and_unsafe_js(bad_html: str):
    errs = validate_html(bad_html)
    assert errs, f"Expected violation for: {bad_html}"


def test_rejects_over_budget_bundle(tmp_path: Path):
    src = tmp_path / "big.html"
    # Incompressible-ish data exceeding tiny test budget
    src.write_text("<html>" + ("0123456789abcdef" * 50) + "</html>", encoding="utf-8")
    with pytest.raises(BundleError, match="exceeding"):
        bundle_file(src, max_gz_bytes=32)
