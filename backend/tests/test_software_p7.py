import base64
import hashlib
import io
import sys
from pathlib import Path
from zipfile import ZipFile

from test_software_comparison import FILES, URL, bundle, github
from test_software_comparison import client_db as client_db
from test_software_p2 import unpack, verify

from app.api.software_tools import router
from app.services.software_p7 import binary, logic


def test_independent_cases():
    a = ("fees.py", b"def fee(a,b):\n return a*193-b+87\n")

    def match(data):
        return logic.analyze([a, ("cost.py", data)])

    assert match(a[1].replace(b"193", b"194"))["changed"] == 1
    assert not match(a[1].replace(b"193", b"194").replace(b"87", b"47"))["matched"]
    assert not match(a[1].replace(b"a*193-b", b"b*193-a"))["matched"]
    assert not logic.analyze([a, a, a])["matched"]
    assert logic.analyze([a, ("bad.py", b"def ??")])["partial"]
    assert not logic.analyze([("g.py", b"def lookup(a):\n return get(a)\n")] * 2)["matched"]
    cross = logic.analyze([a, ("main.c", b"int price(int x,int y){return x*193-y+87;}")])
    assert cross["matched"] == 1


def test_bounded_index():
    a = (
        "many.py",
        b"".join(f"def f{i}(n):\n return n*{i}+93\n".encode() for i in range(2100)),
    )
    result = logic.analyze([a, a])
    assert (
        result["matched"] == 2100
        and result["sides"][0]["sliced"] <= 384
        and len(result["pairs"]) == 32
    )


def test_review_delivery(client_db, tmp_path):
    import docx
    import openpyxl
    import pypdfium2

    client, _ = client_db
    client.app.include_router(router)
    result = client.post(
        URL,
        files=FILES,
        data={"professional": True, "architecture": True, "case_id": 1},
    ).json()
    r = result["report"]
    assert r["professional"]["matched"] == 1
    unpack(client, r, tmp_path)
    replay = verify(tmp_path, FILES, r["sha256"])
    assert replay.returncode == 0, replay.stdout
    route = URL + "/cases/1/1/delivery"
    e = result["explanation"]
    body = {"explanation_sha256": e["sha256"], "review_id": 1}
    assert client.post(route, json=body).status_code == 409
    review = {
        "explanation_sha256": e["sha256"],
        "explanation_tip": e["tip"],
        "decision": "confirmed",
        "note": "测试复核",
    }
    reviews = "/evidence-artifacts/1/reviews"
    assert client.post(reviews, json=review).is_success
    data = client.post(route, json=body).json()
    blob = base64.b64decode(data["archive"])
    assert hashlib.sha256(blob).hexdigest() == data["sha256"]
    with ZipFile(io.BytesIO(blob)) as z:
        for line in z.read("manifest.sha256").decode().splitlines():
            digest, name = line.split("  ")
            assert hashlib.sha256(z.read(name)).hexdigest() == digest
        assert "architecture-A.svg" in z.namelist()
        pages = [page.get_textpage() for page in pypdfium2.PdfDocument(z.read("report.pdf"))]
        text = "".join(page.get_text_bounded() for page in pages)
        assert "软件作品技术比较" in text and "测试复核" in text and r["sha256"][:40] in text
        for page in pages:
            boxes = [page.get_charbox(i) for i in range(page.count_chars())]
            assert max(box[2] for box in boxes) < 555 and min(box[1] for box in boxes) > 40
        assert "测试复核" in [
            p.text for p in docx.Document(io.BytesIO(z.read("report.docx"))).paragraphs
        ]
        assert openpyxl.load_workbook(io.BytesIO(z.read("evidence.xlsx")))["证据"].max_row > 2
    assert client.post(reviews, json=dict(review, decision="rejected")).is_success
    assert client.post(route, json=body).status_code == 409


def test_multi(client_db, monkeypatch):
    def fake(key):
        return (
            ("a.zip", bundle({"code.c": FILES["left"][1]})),
            {"url": "https://github.com/" + key[0], "ref": "main", "commit": "f" * 40},
        )

    monkeypatch.setattr(github, "fetch", fake)
    api, _ = client_db
    a, b = ["https://github.com/example/" + k for k in ("one", "two")]

    def send(a, b):
        return api.post(
            URL,
            files={"right": FILES["right"]},
            data={"left_url": a, "left_more": b, "professional": True},
        )

    assert send(a, a).status_code == 422
    r = send(a, b).json()
    assert r["combined"] == send(b, a).json()["combined"]
    first = r["report"]["profiles"][0]
    assert len(first["repositories"]) == 2
    assert first["sha256"] == hashlib.sha256(base64.b64decode(r["combined"]["0"])).hexdigest()


def test_binary():
    exe = ("python.exe", Path(sys.executable).read_bytes())
    d = binary.compare([exe, exe, FILES["left"]])
    assert d["source"] and d["common"][2] > 0


def test_return_slice_reordering():
    a = ("a.py", b"def q(x,y):\n a=x*11\n b=y+17\n return a-b\n")

    def compare(body):
        return logic.analyze([a, ("b.py", b"def g(x,y):\n" + body)])["pairs"]

    assert compare(b" b=y+17\n a=x*11\n return a-b\n")[0]["kind"] == "返回切片"
    assert not compare(b" a=x*17\n b=y+11\n return a-b\n")
    assert not compare(b" a=x*11\n b=y+17\n return b-a\n")
