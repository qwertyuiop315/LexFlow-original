"""官方来源快照在任何系统上检出都要能通过校验，内容被改动则必须失败。"""

from __future__ import annotations

import json

from app.services.ai_legal_workbench import DATA, catalog
from app.services.source_snapshots import snapshot_digest, snapshot_is_intact

SOURCES = DATA / "ai-law-sources"


def test_digest_does_not_depend_on_line_endings(tmp_path) -> None:
    unix = "第一条\n第二条\n".encode()
    windows = unix.replace(b"\n", b"\r\n")
    assert snapshot_digest(unix) == snapshot_digest(windows)
    path = tmp_path / "law.html"
    path.write_bytes(windows)
    assert snapshot_is_intact(path, snapshot_digest(unix))


def test_any_change_in_text_breaks_the_digest(tmp_path) -> None:
    path = tmp_path / "law.html"
    path.write_bytes("应当在七日内返还".encode())
    expected = snapshot_digest("应当在十五日内返还".encode())
    assert not snapshot_is_intact(path, expected)
    assert not snapshot_is_intact(tmp_path / "missing.html", expected)


def test_manifest_and_catalog_agree_on_every_snapshot() -> None:
    manifest = {
        item["snapshot"]: item
        for item in json.loads((SOURCES / "manifest.json").read_text(encoding="utf-8"))
    }
    data = catalog()
    used = [law["source"] for law in data["laws"]]
    used += [source for case in data["cases"] for source in case["sources"]]
    assert used
    for source in used:
        assert source["sha256"] == manifest[source["snapshot"]]["sha256"]
        assert source["url"] == manifest[source["snapshot"]]["url"]
    for name, item in manifest.items():
        assert snapshot_is_intact(SOURCES / name, item["sha256"])
