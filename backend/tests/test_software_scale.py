import io
import zipfile
import pytest

pytest.importorskip("psutil")
from scripts import benchmark_software_scale as scale


def test_bounded_input(tmp_path):
    (tmp_path / "build").mkdir()
    (tmp_path / "build" / "excluded.py").write_bytes(b"pass")
    (tmp_path / "large.py").write_bytes(b"x" * 524289)
    for i in range(257):
        (tmp_path / f"{i}.py").write_bytes(b"x = 0")
    inventory = dict(oversize=0, ignored=0)
    batches = list(scale.batches(tmp_path, inventory, 524288))
    assert [len(b) for b in batches] == [256, 1]
    assert inventory == dict(oversize=1, ignored=1)
    assert scale.archive(batches[0]) == scale.archive(batches[0])
    assert scale.archive(batches[0]) != scale.archive(batches[0], True)


def test_recover_and_resume(monkeypatch):
    def send(url, files):
        with zipfile.ZipFile(io.BytesIO(files["left"][1])) as z:
            if len(z.namelist()) > 1:
                return dict(status=504, seconds=40)
            n = len(z.read(z.namelist()[0]).splitlines())
        return dict(
            status=200,
            seconds=1,
            lines=[n, n + 1],
            files=[1, 1],
            similarity=1,
            skipped=[0, 0],
            capped=[0, 0],
        )

    monkeypatch.setattr(scale, "request", send)
    rows = []
    entries = [("a.py", b"return 1", 1), ("b.py", b"return 2", 1)]
    scale.measure("", entries, {}, rows, lambda: None)
    report = dict(batches=rows, bursts=[[dict(status=200), dict(status=429)]])
    scale.summarize(report, 2)
    assert (
        report["passed"]
        and report["verified_lines"] == 2
        and report["attempted_seconds"] == 42
    )
    previous = {tuple(row["archive_sha256"]): row for row in rows}
    resumed = []
    scale.measure("", entries, previous, resumed, lambda: None)
    assert all(r["reused"] for r in resumed)
    assert len(resumed) == 3
    rows[-1]["verified"] = False
    scale.summarize(report, 1)
    assert not report["passed"]


def test_real_burst_and_recovery():
    with scale.local_server() as (url, _):
        statuses = [r["status"] for r in scale.burst(url, 4)]
        assert 200 in statuses and set(statuses) <= {200, 429}
        assert scale.burst(url, 1)[0]["status"] == 200
