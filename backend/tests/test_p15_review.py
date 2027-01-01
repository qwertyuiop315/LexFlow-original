import json
import re

import pytest

from scripts import p15_review as review


@pytest.fixture
def pair(tmp_path, monkeypatch):
    text = "测😀3元</script>。"
    tasks = [
        {
            "id": str(i),
            "doc": "1",
            "question": f"问题{i}？",
            "kind": "fact",
            "origin": "hidden",
            "aliases": ["3元"],
            "spans": [[2, 4]],
        }
        for i in range(6)
    ]
    monkeypatch.setattr(
        review.p15_bench,
        "manifest",
        lambda: {"sources": [{"doc": "1", "source": "https://www.court.gov.cn/"}], "tasks": tasks},
    )
    monkeypatch.setattr(review.p15_bench, "corpus", lambda folder: {"1": text})
    reviewers = ["A", "B"]
    out = tmp_path / "sheets"
    review.export(tmp_path, reviewers, out)
    files = []
    orders = []
    for name in reviewers:
        html = (out / f"review-{name}.html").read_text("utf8")
        data = json.loads(
            re.search(r'<script id="data" type="application/json">(.*?)</script>', html)[1]
        )
        assert data["sources"]["1"]["text"] == text
        sheet = data["sheet"]
        orders.append([x["id"] for x in sheet["rows"]])
        for row in sheet["rows"]:
            assert set(row) == {"id", "doc", "question", "answer", "spans", "issue"}
            assert not row["answer"] and not row["spans"] and not row["issue"]
            row.update(answer="3元", spans=[[2, 4]])
        file = tmp_path / f"{name}.json"
        file.write_text(json.dumps(sheet), "utf8")
        files.append(file)
    assert orders[0] != orders[1]
    return tmp_path, reviewers, files


def test_agreement_disputes_and_reference_conflict(pair):
    folder, reviewers, files = pair
    result = review.merge(*pair)
    assert result["agreed"] == 6 and not result["pending"] and not result["identity_verified"]
    for i, path in enumerate(files):
        data = json.loads(path.read_bytes())
        rows = {x["id"]: x for x in data["rows"]}
        rows["0"].update(answer="材料不足", spans=[])
        if i:
            rows["1"]["answer"] = "4元"
            rows["2"]["spans"] = [[1, 4]]
            rows["3"]["issue"] = "需核对"
        path.write_text(json.dumps(data), "utf8")
    report = folder / "report.json"
    review.main(
        [
            "--corpus",
            str(folder),
            "--reviewers",
            *reviewers,
            "--merge",
            *map(str, files),
            "--out",
            str(report),
        ]
    )
    result = json.loads(report.read_bytes())
    assert result["disagreements"] == 2 and result["pending_count"] == 4
    assert [x["reasons"] for x in result["pending"]] == [
        ["reference_mismatch"],
        ["answer"],
        ["spans"],
        ["flagged"],
    ]
    assert not result["adjudicated"]


@pytest.mark.parametrize(
    "change",
    [
        {"answer": ""},
        {"answer": "材料不足"},
        {"spans": []},
        {"spans": [[0, 999]]},
        {"spans": [[True, 2]]},
        {"spans": [[-1, 2]]},
        {"spans": [[2, 2]]},
        {"spans": [[2, 4], [3, 5]]},
        {"spans": [[2, 4], [0, 2]]},
        {"question": "伪造"},
        {"doc": "2"},
        {"kind": "fact"},
    ],
)
def test_invalid_row(pair, change):
    path = pair[2][0]
    data = json.loads(path.read_bytes())
    data["rows"][0].update(change)
    path.write_text(json.dumps(data), "utf8")
    with pytest.raises(ValueError):
        review.merge(*pair)


def test_ids_and_integrity(pair):
    folder, _, files = pair
    for ids in [["A", "a"], ["A", "../B"], ["A", "C"], ["B", "A"]]:
        with pytest.raises(ValueError):
            review.merge(folder, ids, files)
    file = files[0]
    data = json.loads(file.read_bytes())
    data["rows"][0] = data["rows"][1]
    file.write_text(json.dumps(data), "utf8")
    with pytest.raises(ValueError, match="题集"):
        review.merge(*pair)
    data["rows"].pop(0)
    file.write_text(json.dumps(data), "utf8")
    with pytest.raises(ValueError, match="题数"):
        review.merge(*pair)
    file.write_text('{"id":1,"id":2}', "utf8")
    with pytest.raises(ValueError, match="重复"):
        review.merge(*pair)


_BROWSER = r"""
const {chromium}=require(process.env.P15_PLAYWRIGHT);
const fs=require('node:fs'), path=require('node:path'), assert=require('node:assert/strict');
const {pathToFileURL}=require('node:url');
const dir=process.argv[1];
(async()=>{
  const browser=await chromium.launch({headless:true, executablePath:process.env.P15_CHROMIUM});
  try {
    for (const name of ['A','B']) {
      const page=await browser.newPage({acceptDownloads:true, offline:true,viewport:{width:1300,height:1060}});
      page.setDefaultTimeout(5000);
      const errors=[], dialogs=[];
      let accept=true;
      page.on('pageerror',e=>errors.push(e.message));
      page.on('dialog',async d=>{
        dialogs.push(d.message());
        if(accept)await d.accept();else await d.dismiss();
      });
      await page.goto(pathToFileURL(path.join(dir,`review-${name}.html`)).href);
      const click=id=>page.locator('#'+id).click(), text=id=>page.locator('#'+id).textContent();
      const add=async()=>{
        // The preceding emoji takes two UTF-16 units but only one Python code point.
        const [x,X,y]=await page.locator('#text').evaluate(el=>{
          const r=document.createRange();
          r.setStart(el.firstChild,3);r.setEnd(el.firstChild,5);
          const b=r.getBoundingClientRect();
          return [b.left+1,b.right-1,b.top+b.height/2];
        });
        await page.mouse.move(x,y);await page.mouse.down();
        await page.mouse.move(X,y,{steps:10});await page.mouse.up();await click('add');
      };
      const save=async file=>{
        const [download]=await Promise.all([page.waitForEvent('download'),click('save')]);
        assert.equal(download.suggestedFilename(),`review-${name}.json`);
        await download.saveAs(path.join(dir,file));
        return JSON.parse(fs.readFileSync(path.join(dir,file),'utf8'));
      };
      const resume=async data=>{
        const dialog=page.waitForEvent('dialog');
        await page.locator('#resume').setInputFiles({
          name:'p.json',mimeType:'application/json',buffer:Buffer.from(JSON.stringify(data))
        });
        return (await dialog).message();
      };
      assert.equal(await text('text'),'测😀3元</script>。');
      await click('add');assert.match(dialogs.pop(),/选取文字/);
      await add();assert.equal(await text('quotes'),'[2,4) 3元');
      await add();assert.match(dialogs.pop(),/重叠/);
      await click('clear');assert.equal(await text('quotes'),'');
      await add();await page.fill('#answer','3元');await page.fill('#issue','测试');
      const draft=await save(`draft-${name}.json`);
      assert.deepEqual(draft.rows[0].spans,[[2,4]]);
      await click('deny');assert.equal(await text('quotes'),'');
      assert.equal(await page.inputValue('#answer'),'材料不足');
      await page.reload();
      assert.match(await resume({...draft,reviewer:'other'}),/不匹配/);
      accept=false;assert.match(await resume(draft),/替换/);
      assert.equal(await page.inputValue('#answer'),'');
      accept=true;assert.match(await resume(draft),/替换/);
      await page.waitForFunction(()=>document.getElementById('answer').value==='3元');
      assert.equal(await page.inputValue('#issue'),'测试');
      assert.equal(await text('quotes'),'[2,4) 3元');
      for(const bad of [{spans:[[2,55]]},{spans:[[3,4],[2,3]]},{spans:[[1,4],[2,3]]},
                         {answer:'x'.repeat(101)},{extra:true},{question:'改题'}]){
        const tmp=structuredClone(draft);Object.assign(tmp.rows[0],bad);
        assert.match(await resume(tmp),/不匹配/);
        assert.equal(await text('quotes'),'[2,4) 3元');
      }
      await page.fill('#issue','');await click('todo');
      assert.match(await text('title'),/2 \/ 6/);await click('prev');
      for(let j=1;j<6;j++){await click('next');await add();await page.fill('#answer','3元')}
      await click('todo');assert.match(dialogs.pop(),/全部题目/);
      await save(`review-${name}.json`);assert.deepEqual(errors,[]);await page.close();
    }
  }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
"""


def test_offline_browser_round_trip(pair):
    import os
    import subprocess

    if not os.getenv("P15_PLAYWRIGHT"):
        pytest.skip("Set P15_PLAYWRIGHT to the local Node playwright or playwright-core module")
    folder, reviewers, _ = pair
    out = folder / "sheets"
    subprocess.run(["node", "-e", _BROWSER, str(out)], check=True, timeout=90)
    result = review.merge(folder, reviewers, [out / f"review-{r}.json" for r in reviewers])
    assert result["agreed"] == 6 and not result["pending"]
