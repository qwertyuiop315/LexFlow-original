"""法规库下发：手机要读的文件一个不缺，指纹对得上，别的文件拿不到。"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)
DATA = Path(__file__).resolve().parents[1] / "app" / "data" / "everyday"

# 手机端 KnowledgePack.load 读的就是这几个，少一个整包都不会采用。
INDEX = json.loads((DATA / "playbooks" / "index.json").read_text(encoding="utf-8"))
PHONE_READS = {
    "laws.json",
    "channels.json",
    "cases.json",
    "playbooks/index.json",
    *(f"playbooks/{name}.json" for name in INDEX["playbooks"]),
}


def test_the_phone_can_download_and_verify_every_file() -> None:
    pack = client.get("/pocket/knowledge").json()
    assert {file["path"] for file in pack["files"]} == PHONE_READS
    for file in pack["files"]:
        answer = client.get(f"/pocket/knowledge/files/{file['path']}")
        assert answer.content == (DATA / file["path"]).read_bytes()
        # 手机先按 UTF-8 解成文字，再算指纹。
        assert hashlib.sha256(answer.text.encode()).hexdigest() == file["sha256"]
        if file["path"] == "laws.json":
            assert json.loads(answer.text)["version"] == pack["version"]


@pytest.mark.parametrize("path", ["", "/files/laws.json"])
def test_unchanged_content_is_not_sent_again(path: str) -> None:
    first = client.get(f"/pocket/knowledge{path}")
    again = client.get(f"/pocket/knowledge{path}", headers={"If-None-Match": first.headers["ETag"]})
    assert (again.status_code, again.content) == (304, b"")
    changed = client.get(f"/pocket/knowledge{path}", headers={"If-None-Match": '"old"'})
    assert changed.content == first.content


@pytest.mark.parametrize(
    "path",
    [
        "sources.json",
        "README.md",
        "schema/laws.schema.json",
        "playbooks",
        "../everyday/laws.json",
        "..%2f..%2f..%2fmain.py",
        "%2e%2e/%2e%2e/main.py",
        "playbooks/..%2flaws.json",
        "/etc/passwd",
    ],
)
def test_nothing_else_can_be_read(path: str) -> None:
    refused = client.get(f"/pocket/knowledge/files/{path}")
    assert refused.status_code == 404
