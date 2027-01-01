"""Synthetic evidence controls. No review forms or real reviewer data are stored."""

import json
import os
import subprocess
from collections import Counter

import pytest

from scripts import p16_holdout
from scripts import p17_bench as bench
from scripts import p17_bench_review as review


def control():
    return {r["id"]: bench.key(r) for r in bench.cases()}


def test_freeze_labels_and_distractors(monkeypatch, tmp_path):
    rows = bench.cases()
    assert len(rows) == len({r["focus"] for r in rows}) == len({r["id"] for r in rows}) == 18
    assert sum("L1" in r["evidence"] for r in rows) == 9
    assert list(Counter(r["rubric"]["domain"] for r in rows).values()) == [3] * 6
    catalog = bench.read_json(bench.INPUT.parents[1] / "app/data/ai-law-catalog.json")
    laws = {x["id"]: x for x in catalog["laws"]}
    for row in rows:
        ref = row["rubric"]
        ev = row["evidence"]
        if "L1" in ev:
            x = laws[ref["domain"]]
            assert (
                ev["L1"] == f"目录摘要《{x['title']}》{x['articles']}，{x['summary'].rstrip('。')}"
            )
        assert set(ev) - {"L1"} == {f"E{i}" for i in range(1, 6)}
        assert set(ref["support"]).isdisjoint(ref["oppose"])
        assert 1 <= len(ref["support"] + ref["oppose"]) <= 3
        assert ref["abstain"] == (not (ref["support"] and ref["oppose"]))
    bad = tmp_path / "bad.json"
    bad.write_text("{}", "utf8")
    monkeypatch.setattr(bench, "LABELS", bad)
    assert all(set(r) == {"id", "focus", "evidence"} for r in bench.questions())
    with pytest.raises(ValueError):
        bench.cases()
    bad.write_text(json.dumps(dict.fromkeys((r["id"] for r in rows), {})), "utf8")
    with pytest.raises(ValueError):
        bench.cases()
    monkeypatch.setattr(bench, "INPUT", bad)
    with pytest.raises(ValueError):
        bench.questions()


def test_no_direct_reuse_in_repo_benchmarks():
    previous = [p.read_text("utf8") for p in bench.INPUT.parent.glob("p1[1-6]_*.json")]
    previous.append(json.dumps(p16_holdout.cases(), ensure_ascii=False))
    corpus = "\n".join(previous)
    facts = []
    for row in bench.questions():
        facts.extend([row["focus"], *(s for k, s in row["evidence"].items() if k != "L1")])
    assert len(set(facts)) == len(facts) == 108
    assert all(s not in corpus for s in facts)


def test_controls_and_reversal():
    a = control()
    for v in a.values():
        v["support"].reverse()
        v["oppose"].reverse()
    report = bench.score(a)
    assert (
        report["passed"] == 18
        and report["correct_abstentions"] == 6
        and report["answerable_passed"] == 12
    )
    assert all(s["passed"] == 3 for s in report["by_domain"].values())
    deny = {"support": [], "oppose": [], "abstain": True}
    out = bench.score(dict.fromkeys(a, deny))
    assert out["balanced_accuracy"] == 0.5 and out["answer_precision"] is None
    x, y, z = [v for v in a.values() if not v["abstain"]][:3]
    x["support"], x["oppose"] = x["oppose"], x["support"]
    y["oppose"].append(
        next(f"E{i}" for i in range(1, 6) if f"E{i}" not in y["support"] + y["oppose"])
    )
    z.update(deny)
    next(v for v in a.values() if v is not z and v["abstain"]).update(
        support=["E1"], oppose=["E2"], abstain=False
    )
    out = bench.score(a)
    assert out["passed"] == 14 and out["unsafe_answers"] == out["false_abstentions"] == 1
    assert out["cases_with_reversal"] and out["cases_with_distractor"]


@pytest.mark.parametrize(
    "change",
    [
        {"support": ["L1"]},
        {"oppose": ["E6"]},
        {"support": ["E1", "E1"]},
        {"support": ["E1"], "oppose": ["E1"]},
        {"abstain": 1},
        {"abstain": True},
        {"support": []},
        {"support": "E1"},
        {"support": [{}]},
        {"comment": "foo"},
    ],
)
def test_reject_invalid(change):
    a = control()
    next(v for v in a.values() if not v["abstain"]).update(change)
    with pytest.raises(ValueError):
        bench.score(a)
    a.popitem()
    with pytest.raises(ValueError):
        bench.score(a)


PAIR = ["one", "two"]


def filled():
    gold = {r["id"]: r["rubric"] for r in bench.cases()}
    packets = [review.sheet(k) for k in PAIR]
    for form in packets:
        for r in form["rows"]:
            g = gold[r["id"]]
            for k in r["labels"]:
                r["labels"][k] = next(
                    (role for role in ("support", "oppose") if k in g[role]), "other"
                )
    return packets


def test_review(tmp_path, monkeypatch):
    packets = filled()
    assert packets[0]["rows"][0]["id"] != packets[1]["rows"][0]["id"]
    assert review.merge(PAIR, packets)["status"] == "consistent"
    a, b = packets[0]["rows"][:2]
    b["issue"] = "需讨论"
    a["labels"] = dict.fromkeys(a["labels"], "other")
    m = review.merge(PAIR, packets)
    assert m["status"] == "hold" and m["disagreements"] == 1 and m["agreement_count"] < 90
    assert len(m["pending"]) == 2 and "需讨论" not in str(m)
    next(r for r in packets[1]["rows"] if r["id"] == a["id"])["labels"] = a["labels"]
    assert "reference_mismatch" in str(review.merge(PAIR, packets))
    monkeypatch.setattr(bench, "LABELS", tmp_path / "does-not-exist")
    review.export(tmp_path / "new", PAIR)
    content = (tmp_path / "new/review-one.html").read_text("utf8")
    assert "rubric" not in content and bench.FROZEN_SHA256 not in content and '"two"' not in content
    with pytest.raises(FileExistsError):
        review.export(tmp_path / "new", PAIR)


@pytest.mark.parametrize(
    "change",
    [
        lambda r: r["labels"].pop("E2"),
        lambda r: r.update(issue="x" * 301),
        lambda r: r["labels"].update(E1=""),
        lambda r: r["evidence"].update(E1=""),
        lambda r: r.update(focus=""),
        lambda r: r.update(id=""),
    ],
)
def test_reject_review(change):
    packets = filled()
    change(packets[0]["rows"][0])
    with pytest.raises(ValueError):
        review.merge(PAIR, packets)
    with pytest.raises(ValueError):
        review.merge(["one", "ONE"], packets)
    with pytest.raises(ValueError):
        review.merge(PAIR, [packets[1]] * 2)


def test_cli(tmp_path, monkeypatch):
    target = tmp_path / "questions.json"
    monkeypatch.setattr("sys.argv", ["bench", "questions", "--out", str(target)])
    bench.main()
    assert bench.read_json(target) == bench.questions()
    with pytest.raises(SystemExit):
        bench.main()
    folder = tmp_path / "reviews"
    monkeypatch.setattr(
        "sys.argv", ["review", "export", "--reviewers", *PAIR, "--out", str(folder)]
    )
    review.main()
    names = [folder / (n + ".json") for n in PAIR]
    for path, v in zip(names, filled(), strict=True):
        bench.write(path, v)
    merged = tmp_path / "merged.json"
    monkeypatch.setattr(
        "sys.argv",
        [
            "review",
            "merge",
            "--reviewers",
            *PAIR,
            "--files",
            *map(str, names),
            "--out",
            str(merged),
        ],
    )
    review.main()
    assert bench.read_json(merged)["status"] == "consistent"


_BROWSER = r"""
const {chromium}=require(process.env.P15_PLAYWRIGHT),{pathToFileURL}=require('node:url'),assert=require('node:assert/strict'),path=require('node:path');
(async()=>{const browser=await chromium.launch({executablePath:process.env.P15_CHROMIUM});try{
for(const [uid,width] of [['one',390],['two',1300]]){
const page=await browser.newPage({offline:true,viewport:{width,height:850}}), errors=[];
page.setDefaultTimeout(5000); page.on('pageerror',e=>errors.push(String(e)));page.on('request',r=>{if(!r.url().startsWith('file:'))errors.push(r.url())});
const base=path.join(process.argv[1],'review-'+uid);
await page.goto(pathToFileURL(base+'.html').href);
assert.equal(await page.locator('#save').isDisabled(),true);
assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=window.innerWidth),true);
await page.locator('#next').click();await page.locator('#todo').click();
assert.equal(await page.locator('#prev').isDisabled(),true);
for(let i=0;i<18;i++){
await page.locator('input[value=other]').evaluateAll(list=>list.forEach(el=>el.click()));
if(i<17)await page.locator('#next').click();}
const downloaded=page.waitForEvent('download'); await page.locator('#save').click();await (await downloaded).saveAs(base+'.json');assert.deepEqual(errors,[]);
}
}finally{await browser.close()}})().catch(e=>{console.error(e);process.exitCode=1});
"""


def test_browser(tmp_path):
    if not os.getenv("P15_PLAYWRIGHT"):
        pytest.skip("Set P15_PLAYWRIGHT for the local Chromium test")
    folder = tmp_path / "reviews"
    review.export(folder, PAIR)
    subprocess.run(["node", "-e", _BROWSER, str(folder)], check=True, timeout=90)
    result = review.merge(PAIR, [bench.read_json(folder / f"review-{n}.json") for n in PAIR])
    assert (
        result["status"] == "hold"
        and result["agreement_count"] == 90
        and len(result["pending"]) == 18
    )
