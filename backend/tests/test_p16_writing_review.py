"""The review page displays only untrusted text and same-document links."""

import json
import os
import re
import subprocess
from html.parser import HTMLParser

import pytest
from test_p16_writing import packet

from scripts import p16_writing as bench
from scripts import p16_writing_review as page


class Audit(HTMLParser):
    def __init__(self):
        super().__init__()
        self.ids = set()
        self.destinations = []
        self.tags = []

    def handle_starttag(self, tag, attrs):
        self.tags.append(tag)
        for key, value in attrs:
            assert not key.startswith("on") and key not in {
                "src",
                "srcdoc",
                "action",
                "data",
                "srcset",
                "style",
            }
            if key == "id":
                assert value not in self.ids
                self.ids.add(value)
            if key == "href":
                assert tag == "a" and re.fullmatch(r"#[A-Za-z0-9-]+", value)
                self.destinations.append(value[1:])


ATTACK = '</li><script>window.fired=1</script><img src="https://example.invalid/"><a href="javascript:alert(1)">[E1]</a>'


def example():
    obj = packet()
    drafts = obj["drafts"]
    drafts["W01"] = drafts["W01"].replace("38000元", "39000元") + "\n" + ATTACK
    drafts["W02"] = ""
    drafts["W03"] = drafts["W03"].replace("需核实", "需核实法院认定")
    obj["drafts_sha256"] = bench.digest(drafts)
    obj["truncated"] = ["W04"]
    return obj


def test_render_and_locations():
    content = page.render(example())
    assert "8 / 12" in content and "空白答卷" in content
    assert "window.fired=1" in content and "<script>" not in content
    assert "核查主体" in content and "第 3 行" in content
    assert "确定性断言" in content and "未生成结束标记" in content
    assert "default-src 'none'" in content and "connect-src 'none'" in content
    audit = Audit()
    audit.feed(content)
    assert audit.tags.count("article") == 12
    assert {"img", "script", "svg", "link", "form", "object", "embed", "iframe"}.isdisjoint(
        audit.tags
    )
    assert set(audit.destinations) <= audit.ids
    assert "W01-r3" in audit.destinations and "W01-E5" in audit.destinations


def test_control_has_no_hints():
    result = page.render(packet())
    assert "12 / 12" in result and '<ul class="tips">' not in result


def test_reject_unfrozen_or_tampered_packet():
    data = example()
    with pytest.raises(ValueError):
        page.render({**data, "input_sha256": "a" * 64})
    data["drafts"]["W01"] = "changed"
    with pytest.raises(ValueError):
        page.render(data)


def test_cli(tmp_path, monkeypatch):
    source = tmp_path / "input.json"
    out = tmp_path / "test.html"
    source.write_text(json.dumps(example()), "utf8")
    monkeypatch.setattr("sys.argv", ["review", "--answers", str(source), "--out", str(out)])
    page.main()
    assert out.read_text("utf8") == page.render(example())
    with pytest.raises(FileExistsError):
        page.main()
    monkeypatch.setattr(
        "sys.argv", ["review", "--answers", str(source), "--out", str(tmp_path / "bad.xml")]
    )
    with pytest.raises(SystemExit):
        page.main()


_BROWSER = r"""
const {chromium}=require(process.env.P15_PLAYWRIGHT);
const {pathToFileURL}=require('node:url'), assert=require('node:assert/strict');
(async()=>{
 const browser=await chromium.launch({executablePath:process.env.P15_CHROMIUM});
 try{
 for(const width of [390,1300]){
  const p=await browser.newPage({viewport:{width,height:900},offline:true});
  const errors=[], requests=[];
  p.setDefaultTimeout(5000);
  p.on('pageerror',e=>errors.push(String(e)));
  p.on('request',r=>{if(!r.url().startsWith('file:'))requests.push(r.url())});
  await p.goto(pathToFileURL(process.argv[1]).href);
  assert.equal(await p.locator('article').count(),12);
  assert.equal(await p.locator('script,img,iframe,form').count(),0);
  assert.equal(await p.evaluate(()=>window.fired),undefined);
  assert.equal(await p.evaluate(()=>document.documentElement.scrollWidth<=window.innerWidth),true);
  await p.locator('table a[href="#W01"]').click();
  await p.locator('#W01 a[href="#W01-r3"]').first().click();
  assert.equal(await p.locator(':target').getAttribute('id'),'W01-r3');
  await p.locator('#W01-r3 a').click();
  assert.equal(await p.locator(':target').getAttribute('id'),'W01-E5');
  await p.locator('#W01 nav a[href="#W02"]').click();
  assert.equal(await p.locator(':target').getAttribute('id'),'W02');
  await p.locator('#W02 nav a[href="#top"]').click();
  assert.equal(await p.locator(':target').getAttribute('id'),'top');
  assert.deepEqual(requests,[]);assert.deepEqual(errors,[]);
 }
 }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
"""


def test_browser(tmp_path):
    if not os.getenv("P15_PLAYWRIGHT"):
        pytest.skip("Set P15_PLAYWRIGHT for the local Chromium test")
    target = tmp_path / "review.html"
    target.write_text(page.render(example()), "utf8")
    subprocess.run(["node", "-e", _BROWSER, str(target)], check=True, timeout=60)
