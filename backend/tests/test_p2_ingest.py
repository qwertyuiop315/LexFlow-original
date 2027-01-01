"""Snapshot ingestion tests. No network or file extraction."""

import stat
from hashlib import sha256
from io import BytesIO
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

import pytest

from app.services import software_github
from app.services.repository_index import ingest


def packed(entries):
    buf = BytesIO()
    with ZipFile(buf, "w", compression=ZIP_DEFLATED) as z:
        for path, raw in entries:
            z.writestr(path, raw)
    return buf.getvalue()


def test_archive_filters_and_raw_digest():
    raw = packed(
        [
            ("src/", b""),
            ("src/test.PY", b"value=3"),
            ("project/node_modules/lib.js", b""),
            (".git/ref", b"skip"),
            ("doc.md", b"notes"),
        ]
    )
    sources, origin = ingest.archive(raw)
    assert sources == {"src/test.PY": b"value=3"}
    assert origin["kind"] == "zip" and origin["sha256"] == sha256(raw).hexdigest()
    assert origin["ignored"] == 3 and len(origin["samples"]) == 3
    assert origin["ignored_by_reason"] == {"directory": 2, "extension": 1}


def test_batch_order_does_not_change_directory_digest():
    paths = ["example\\src\\a.js", "project/测试.ts", "project/README.md"]
    files = [b"let x=1;", b"let x:number;", b"foo"]
    sources, origin = ingest.directory(paths, files)
    assert list(sources) == ["example/src/a.js", "project/测试.ts"]
    assert origin["ignored"] == 1 and origin["kind"] == "directory"
    assert (sources, origin) == ingest.directory(paths[::-1], files[::-1])
    assert origin["sha256"] != ingest.directory(paths, files[:2] + [b"changed"])[1]["sha256"]


@pytest.mark.parametrize(
    "paths",
    [
        ["A.py", "a.py"],
        ["a.py", "./a.py"],
        ["a.py", "a.py/f.c"],
        ["./a.py/child.c", "a.py"],
        ["../a.py"],
        ["C:\\home\\file.c"],
        ["/root/file.py"],
        ["node_modules/../a.py"],
        ["\\\\server\\file.c"],
        ["a.py:other.py"],
        ["a.py\n"],
    ],
)
def test_reject_unsafe_or_duplicate_paths_before_filtering(paths):
    with pytest.raises(ValueError):
        ingest.archive(packed([(p, b"x") for p in paths]))
    with pytest.raises(ValueError):
        ingest.directory(paths, [b"x"] * len(paths))


def test_symlink_even_when_ignored_and_invalid_zip():
    link = ZipInfo("node_modules/link.txt")
    link.create_system = 3
    link.external_attr = (stat.S_IFLNK | 0o777) << 16
    with pytest.raises(ValueError, match="链接"):
        ingest.archive(packed([("x.py", b"ok"), (link, b"target.py")]))
    for data in (b"", b"not a zip", packed([("readme.md", b"notes")])):
        with pytest.raises(ValueError):
            ingest.archive(data)


def test_per_file_file_count_and_expanded_limits(monkeypatch):
    big = b"x" * (ingest.FILE_LIMIT + 1)
    with pytest.raises(ValueError, match="512"):
        ingest.archive(packed([("x.py", big)]))
    with pytest.raises(ValueError, match="512"):
        ingest.directory(["x.js"], [big])
    with pytest.raises(ValueError, match="256"):
        ingest.directory(["x.c"] * 257, [b""] * 257)
    with pytest.raises(ValueError):
        ingest.directory([], [b"test"])
    with pytest.raises(ValueError, match="8 MiB"):
        ingest.directory(["x.c"] * 16, [big] * 16)
    monkeypatch.setattr(ingest, "MAX_EXPANDED", 10)
    with pytest.raises(ValueError, match="24 MiB"):
        ingest.archive(packed([("x.py", b"abc"), ("readme.md", b"12345678")]))
    monkeypatch.setattr(ingest, "MAX_ENTRIES", 1)
    with pytest.raises(ValueError, match="条目"):
        ingest.archive(packed([("x.py", b"abc"), ("c.c", b"ok")]))


def test_github_pinning_and_origin(monkeypatch):
    commit = "e" * 40
    raw = packed(
        [
            (f"demo-{commit}/", b""),
            (f"demo-{commit}/src/run.py", b"return 2"),
            (f"demo-{commit}/doc.txt", b""),
        ]
    )

    def fetch(source):
        assert source == ("org/demo", "release/one")
        return ("demo-e.zip", raw), {
            "url": "https://github.com/org/demo",
            "commit": commit,
            "ref": source[1],
        }

    monkeypatch.setattr(software_github, "fetch", fetch)
    sources, origin = ingest.github("https://github.com/org/demo/tree/release/one")
    assert sources == {"src/run.py": b"return 2"}
    assert origin["kind"] == "github" and origin["commit"] == commit
    assert origin["ref"] == "release/one" and origin["sha256"] == sha256(raw).hexdigest()
    assert origin["samples"] == ["doc.txt"]
    with pytest.raises(ValueError):
        ingest.github("https://example.org/unknown")
