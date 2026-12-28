"""手机知识包：条文和案例跟官网一字不差，引用不断，文稿读得通，推荐会跟着情况变。

全部离线运行。检查规则写在 scripts/everyday/ 里；这里先确认知识包能通过检查，
再故意改坏，确认这些检查真的拦得住。
"""

from __future__ import annotations

import gzip
import hashlib
import html
import json
import re
import shutil
from collections.abc import Callable
from functools import partial
from pathlib import Path
from typing import Any

import pytest

from scripts.everyday import build_laws, precedents, validate
from scripts.everyday.amendments import check_still_current
from scripts.everyday.articles import ExtractionError, extract, full_text_articles
from scripts.everyday.build_laws import DATA, read_snapshot
from scripts.everyday.json_schema import SchemaError, schema_problems
from scripts.everyday.pack import Pack
from scripts.everyday.pages import decode, page_lines
from scripts.everyday.ranking import Situation, rank, suggest
from scripts.everyday.rules import STANCES, VERDICTS, openings, walk
from scripts.everyday.templates import ALWAYS_GIVEN, TemplateError, render, sample_values

QUESTIONS = Path(__file__).resolve().parents[2] / "evaluation" / "laws" / "questions.json"

PACK = Pack.load()
BOOKS = {book["id"]: book for book in PACK.playbooks}
SOURCES = {source["id"]: source for source in PACK.sources["sources"]}
ARTICLES = {article["id"]: article for article in PACK.laws["articles"]}
CASES = {case["id"]: case for case in PACK.cases["cases"]}
PAGES = {
    page["snapshot"]: page
    for source in [*SOURCES.values(), *CASES.values()]
    for page in build_laws.pages_of(source)
}

each_book = pytest.mark.parametrize("book", BOOKS.values(), ids=BOOKS)


def test_整包通过所有检查() -> None:
    assert validate.problems() == []


# ---- 条文和案例 ----


def test_条文和快照里写的完全一样() -> None:
    rebuilt = build_laws.dump_json(build_laws.build(PACK.sources))
    assert (DATA / "laws.json").read_text(encoding="utf-8") == rebuilt


@pytest.mark.parametrize("page", PAGES.values(), ids=PAGES)
def test_快照指纹对得上而且来自官网(page: dict) -> None:
    raw = gzip.decompress((DATA / "snapshots" / page["snapshot"]).read_bytes())
    assert (hashlib.sha256(raw).hexdigest(), len(raw)) == (page["sha256"], page["bytes"])
    assert re.match(r"https://www\.(gov|court\.gov)\.cn/", page["url"])


def _plain_page(page: dict) -> str:
    """不经过抽取程序，另用最简单的办法去掉标签和空白。"""
    text = re.sub(r"(?s)<(script|style)\b.*?</\1>|<[^>]*>", "", decode(read_snapshot(page)))
    return "".join(html.unescape(text).split())


@pytest.mark.parametrize("source", SOURCES.values(), ids=SOURCES)
def test_每一段条文都能在官网页面上找到(source: dict) -> None:
    page = _plain_page(source)
    for article in source["articles"]:
        for paragraph in ARTICLES[article["id"]]["text"].split("\n"):
            assert "".join(paragraph.split()) in page, article["id"]


@pytest.mark.parametrize("case", CASES.values(), ids=CASES)
def test_案例的裁判观点能在官网页面上找到(case: dict) -> None:
    assert "".join(case["holding"].split()) in _plain_page(case)


@pytest.mark.parametrize(
    ("article", "sentence"),
    [
        ("civil-1019", "利用信息技术手段伪造等方式侵害他人的肖像权"),
        ("civil-1023", "对自然人声音的保护，参照适用肖像权保护的有关规定"),
        ("civil-1195", "通知应当包括构成侵权的初步证据及权利人的真实身份信息"),
        ("civil-188", "向人民法院请求保护民事权利的诉讼时效期间为三年"),
        ("aiopinion-19", "在提交法庭时对使用人工智能辅助情况作出说明"),
        ("label-3", "显式标识是指在生成合成内容或者交互场景界面中添加的"),
        ("criminal-266", "诈骗公私财物，数额较大的"),
        ("fundreturn-6", "公安机关冻结涉案资金后，应当主动告知被害人"),
        ("evidence-14", "手机短信、电子邮件、即时通信、通讯群组等网络应用服务的通信信息"),
    ],
)
def test_关键句子在条文里(article: str, sentence: str) -> None:
    assert sentence in ARTICLES[article]["text"]


@pytest.mark.parametrize("article", ARTICLES.values(), ids=ARTICLES)
def test_条文里没有混进标题和页脚(article: dict) -> None:
    text = article["text"]
    assert text[-1] in "。；："
    assert not re.search(r"责任编辑|扫一扫|分享到|&[a-z#]|<|\u3000|\u00a0", text)
    assert not re.search(r"(?m)^第[零一二三四五六七八九十百]+[编章节条]", text)


def test_说明文件和数据一致() -> None:
    """给人看的来源、案例和办法清单要和数据一致，改了数据忘了改说明，这里会发现。"""
    lines = (DATA / "README.md").read_text(encoding="utf-8").splitlines()
    everything = "\n".join(lines)
    for source in SOURCES.values():
        row = next(line for line in lines if f"[{source['title']}]({source['url']})" in line)
        facts = [source["number"], source["effective_from"], f"{len(source['articles'])} 条"]
        facts += [page["url"] for page in source.get("amendments", [])]
        assert [fact for fact in facts if fact not in row] == [], source["id"]
    for case in CASES.values():
        assert f"[{case['title']}]({case['url']})" in everything, case["id"]
    for channel in PACK.channels["channels"]:
        assert channel["source_url"] in everything, channel["id"]
    for book in PACK.playbooks:
        titles = "；".join(option["title"] for option in book["options"])
        assert f"| {book['title']} | {titles} |" in lines, book["id"]


@pytest.mark.parametrize(
    ("name", "label", "message"),
    [
        # 2023 年的决定改过第一百三十条，前面又增加了条文，后面的条号要顺延。
        ("civil-procedure-law", "第一百三十条", "改过这一条"),
        ("civil-procedure-law", "第二百零一条", "和登记的不一样"),
        # 2021 年的决定改过第二十九条。
        ("advertising-law", "第二十九条", "改过这一条"),
    ],
)
def test_过期的条文不收(name: str, label: str, message: str) -> None:
    article = {"id": "x", "label": label, "label_in_snapshot": label}
    with pytest.raises(ExtractionError, match=message):
        check_still_current(SOURCES[name] | {"articles": [article]}, partial(read_snapshot))


def test_能应付官网页面的排版() -> None:
    page = """<html><head><meta charset="utf-8"><title>标识办法</title></head><body>
    <script>第一条 脚本里的字不算</script><h1>标　识　办　法</h1>
    <p>（2020年1月1日公布　根据2024年1月1日《决定》修订）</p>
    <p>第一章　总　则</p><p>　　第一条　标识应当<b>清楚</b>
    醒目。</p><p>按照第二条办理。</p>
    <p>第二章　例　外</p><p>　　第二条&nbsp;有下列情形的，除外：</p>
    <p>（一）损坏&#12289;遗失；</p>
    <p>第二条之外的情形，另行约定。</p><p>第三条　自 2024 年 1 月 1 日起施行。</p>
    <p>责任编辑：某某</p></body></html>"""
    assert full_text_articles(page_lines(page.encode()), "标识办法") == {
        1: "标识应当清楚醒目。\n按照第二条办理。",
        2: "有下列情形的，除外：\n（一）损坏、遗失；\n第二条之外的情形，另行约定。",
        3: "自2024年1月1日起施行。",
    }


def test_找不到的条文报错不猜() -> None:
    source = SOURCES["civil-code"] | {"articles": [{"id": "x", "label": "第九千条"}]}
    with pytest.raises(ExtractionError, match="没有找到第九千条"):
        extract(read_snapshot(source), source)


@pytest.mark.parametrize("url", ["http://www.gov.cn/a.htm", "https://www.gov.cn.example.com/a"])
def test_只抓官方网站(url: str) -> None:
    with pytest.raises(ExtractionError, match="只抓取官方网站"):
        build_laws.download(url)


# ---- 重新抓取（不联网，用改过的快照代替官网返回的网页） ----


@pytest.fixture
def data(tmp_path: Path) -> Path:
    """知识包的一份副本，可以随便改。"""
    return Path(shutil.copytree(DATA, tmp_path / "everyday"))


@pytest.fixture
def site(monkeypatch: pytest.MonkeyPatch, data: Path) -> Callable[[dict, str, str], None]:
    """假装官网把某一页的几个字换掉了。"""

    def change(page: dict, old: str, new: str) -> None:
        raw = read_snapshot(page, data)
        assert old.encode() in raw
        changed = raw.replace(old.encode(), new.encode())
        monkeypatch.setattr(build_laws, "download", lambda _url: changed)
        monkeypatch.setattr(build_laws, "FETCH_INTERVAL_SECONDS", 0)

    return change


def test_重抓时不管页面代码只看条文(site: Callable, data: Path) -> None:
    source = SOURCES["ai-content-labeling"]
    site(source, "</html>", "<!-- 1 --></html>")
    sources = build_laws.read_json(data / "sources.json")
    assert build_laws.refetch(sources, [source["id"]], write=True, data=data)
    assert sources != PACK.sources
    assert build_laws.build(sources, data)["articles"] == PACK.laws["articles"]


def test_重抓时条文变了会报告(
    site: Callable, data: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    site(SOURCES["ai-content-labeling"], "不得恶意删除", "不得删除")
    sources = build_laws.read_json(data / "sources.json")
    assert not build_laws.refetch(sources, ["ai-content-labeling"], write=False, data=data)
    assert "1 项有变化" in capsys.readouterr().out


def test_重抓时案例被改了不会更新快照(site: Callable, data: Path) -> None:
    case = CASES["voice-grandson"]
    site(case, "伙同他人骗取财物", "骗取财物")
    before = (data / "snapshots" / case["snapshot"]).read_bytes()
    cases = build_laws.read_json(data / "cases.json")
    assert not precedents.refetch(cases, [case["id"]], write=True, data=data)
    assert (data / "snapshots" / case["snapshot"]).read_bytes() == before


# ---- 文稿 ----


@each_book
def test_交给法院的材料说明用了人工智能(book: dict) -> None:
    """文书末尾有说明，办理步骤里也要提醒先核对。"""
    for option in book["options"]:
        if option["stage"] < 5:
            continue
        draft = next(draft for draft in book["drafts"] if draft["id"] == option["draft"])
        assert "使用了人工智能辅助起草，本人已经逐项核对" in draft["tones"]["firm"]
        assert any("人工智能" in step and "逐项核对" in step for step in option["steps"])
        assert "aiopinion-19" in option["laws"]


@each_book
def test_不知道的内容留空给用户填(book: dict) -> None:
    values = sample_values(PACK, book)
    for draft in book["drafts"]:
        if draft["form"] == "document":
            text = render(draft["tones"]["firm"], {name: values[name] for name in ALWAYS_GIVEN})
            assert "＿＿" in text, draft["id"]


def test_模板的三种写法() -> None:
    template = "{{#who}}{{who}}，{{/who}}{{^amount}}钱{{/amount}}{{amount}}还没到"
    assert render(template, {"who": "老周", "amount": "80 元"}) == "老周，80 元还没到"
    assert render(template, {"who": " "}) == "钱还没到"
    for broken in ("{{#who}}你好", "你好{{/who}}"):
        with pytest.raises(TemplateError):
            render(broken, {})


# ---- 猜处境 ----


@pytest.mark.parametrize(
    ("text", "media", "ploys", "first"),
    [
        ("妈，我换号码了，急用钱，你先转账给我", "text", {"money", "hurry"}, "impostor"),
        ("我是客服，请打开共享屏幕，把验证码告诉我", "audio", {"secret"}, "impostor"),
        ("他们用我的脸做了换脸视频", "video", set(), "likeness"),
        ("我画的图被盗图了，还改了背景", "image", set(), "work"),
        ("直播间里专家推荐的保健品，说能降血压", "video", {"endorsement"}, "goods"),
        ("买家发来坏果照片，要求仅退款", "image", set(), "merchant"),
        ("网传明天全城停水，大家快扩散", "text", {"hurry"}, "rumor"),
        ("我做的视频是用数字人生成的，要不要标", "video", set(), "publish"),
        ("今天天气不错", "text", set(), "general"),
    ],
)
def test_像哪类处境就把哪类排前面(text: str, media: str, ploys: set[str], first: str) -> None:
    assert suggest(PACK.playbooks, "general", text, media, frozenset(ploys))[0] == first


# ---- 推荐 ----


@pytest.mark.parametrize(
    ("book", "now", "first"),
    [
        ("impostor", {"answers": {"paid": "no"}}, "stop"),
        ("impostor", {"answers": {"paid": "yes"}}, "police"),
        ("impostor", {"answers": {"paid": "yes"}, "tried": {"police"}}, "bank"),
        ("impostor", {"answers": {"paid": "info"}}, "lock"),
        ("likeness", {"answers": {"kind": "other"}}, "keep"),
        ("likeness", {"answers": {"kind": "sexual"}, "tried": {"keep"}}, "police"),
        ("likeness", {"answers": {"kind": "ad"}, "tried": {"keep", "platform"}}, "market"),
        ("work", {"answers": {"how": "changed"}}, "keep"),
        ("work", {"answers": {"how": "changed"}, "tried": {"keep", "compare"}}, "platform"),
        ("work", {"answers": {"how": "style"}, "tried": {"keep", "compare"}}, "legal-aid"),
        ("goods", {"answers": {"bought": "no"}}, "pause"),
        ("goods", {"answers": {"bought": "yes"}, "tried": {"keep"}}, "refund"),
        ("goods", {"answers": {"bought": "yes", "harm": "yes"}}, "doctor"),
        ("goods", {"answers": {"bought": "yes", "seller": "no"}, "tried": {"keep"}}, "platform"),
        ("merchant", {"answers": {"status": "asking"}, "tried": {"keep", "check"}}, "ask"),
        ("merchant", {"answers": {"status": "refunded"}}, "appeal"),
        ("merchant", {"answers": {"threat": "money"}, "tried": {"keep", "check"}}, "police"),
        ("rumor", {"answers": {"about": "other"}}, "check"),
        ("rumor", {"answers": {"shared": "yes"}, "tried": {"check"}}, "withdraw"),
        ("rumor", {"answers": {"about": "me"}, "tried": {"keep"}}, "notice"),
        ("publish", {"answers": {"person": "none"}}, "add-label"),
        ("publish", {"answers": {"person": "other"}}, "consent"),
        ("publish", {"answers": {"complaint": "yes"}}, "take-down"),
    ],
)
def test_首选办法跟着情况变(book: str, now: dict[str, Any], first: str) -> None:
    now["tried"] = frozenset(now.get("tried", ()))
    for verdict in ("clues", "nothing", "unclear", "captured"):
        best = rank(BOOKS[book], Situation(verdict=verdict, **now))[0]
        assert best.option["id"] == first, verdict


@pytest.mark.parametrize("verdict", VERDICTS)
@pytest.mark.parametrize("paid", ["yes", "no", "info"])
def test_有人冒充时鉴别结果不影响先止损(verdict: str, paid: str) -> None:
    """没看出痕迹、有拍摄凭证，都不能让人放松：第一步和写明是 AI 时一样。"""
    first = rank(BOOKS["impostor"], Situation(verdict=verdict, answers={"paid": paid}))[0]
    assert first.option["id"] == {"yes": "police", "no": "stop", "info": "lock"}[paid]


@pytest.mark.parametrize(
    ("book", "answers", "tried", "reply", "first"),
    [
        ("likeness", {"kind": "ad"}, {"contact", "keep"}, "PARTIAL", "letter"),
        ("likeness", {"kind": "ad"}, {"contact"}, "REFUSE", "platform"),
        ("likeness", {"kind": "ad"}, {"contact", "platform"}, "REFUSE", "keep"),
        ("work", {"how": "copied"}, {"contact", "keep"}, "DENY", "letter"),
        ("goods", {"bought": "yes"}, {"refund"}, "REFUSE", "platform"),
        ("goods", {"bought": "yes", "harm": "yes"}, {"refund"}, "AGREE", "doctor"),
        ("merchant", {"status": "asking"}, {"ask"}, "REFUSE", "appeal"),
        (
            "merchant",
            {"status": "asking", "threat": "money"},
            {"ask", "keep", "check"},
            "ASK_MORE",
            "police",
        ),
        ("publish", {"person": "other"}, {"consent"}, "REFUSE", "replace"),
        ("rumor", {"about": "me"}, {"keep"}, "REFUSE", "notice"),
    ],
)
def test_对方回话以后推荐的办法跟着变(
    book: str, answers: dict[str, str], tried: set[str], reply: str, first: str
) -> None:
    now = Situation(
        verdict="clues", answers=answers, tried=frozenset(tried), replies=(reply,), unanswered=True
    )
    best = rank(BOOKS[book], now)[0]
    assert best.option["id"] == first
    assert best.reasons, "推荐都要说得出理由"


@pytest.mark.parametrize("reply", ["DONE", "AGREE", "PARTIAL", "DELAY"])
@pytest.mark.parametrize(
    ("book", "answers", "missing"),
    [
        ("likeness", {"kind": "ad", "who": "real", "spreading": "yes"}, "used"),
        ("work", {"how": "copied", "who": "real"}, "used"),
        ("rumor", {"about": "me"}, "post"),
    ],
)
def test_内容要没了还没存证就先存证(
    book: str, answers: dict[str, str], missing: str, reply: str
) -> None:
    now = Situation(
        verdict="declared",
        answers=answers,
        tried=frozenset({"contact"}),
        replies=(reply,),
        unanswered=True,
        missing_elements=frozenset({missing}),
    )
    assert rank(BOOKS[book], now)[0].option["id"] == "keep"


@pytest.mark.parametrize("reply", STANCES)
@pytest.mark.parametrize(
    ("book", "answers", "tried"),
    [
        ("impostor", {"paid": "yes"}, set()),
        ("likeness", {"kind": "sexual", "who": "account"}, {"keep", "contact"}),
    ],
)
def test_转了钱和不雅内容不管对方怎么说都先报警(
    book: str, answers: dict[str, str], tried: set[str], reply: str
) -> None:
    now = Situation(
        verdict="nothing",
        answers=answers,
        tried=frozenset(tried),
        replies=(reply,),
        unanswered=True,
    )
    assert rank(BOOKS[book], now)[0].option["id"] == "police"


@each_book
def test_没有定论时只会劝人再核实(book: dict) -> None:
    """模型会看错，所以只有线索的时候，不能因此更想去举报、报警或者起诉。"""
    recheck = {
        "find-source",
        "get-original",
        "verify",
        "check",
        "ask",
        "keep",
        "review",
        "recheck",
        "add-label",
    }
    for option in book["options"]:
        for rule in option["fit"]:
            if "clues" in rule["when"].get("verdict_in", ()) and rule["score"] > 0:
                assert option["id"] in recheck, (book["id"], option["id"], rule["because"])


def test_商家发给顾客的消息不提造假() -> None:
    """只有线索时不能指责顾客，发出去的话里连 AI 都不要提。"""
    drafts = [draft for draft in BOOKS["merchant"]["drafts"] if draft["form"] == "message"]
    assert drafts
    for draft in drafts:
        for text in draft["tones"].values():
            assert not re.search("AI|人工智能|造假|假图|骗", text), draft["id"]


@each_book
@pytest.mark.parametrize("reply", [None, *STANCES])
def test_照着办不会绕圈(book: dict, reply: str | None) -> None:
    for start in openings(book):
        done = walk(book, start, reply)
        assert done and len(done) == len(set(done))


@pytest.mark.parametrize("reply", ["REFUSE", "DENY"])
@pytest.mark.parametrize(
    ("book", "answers"),
    [
        ("likeness", {"kind": "other", "who": "real"}),
        ("work", {"how": "copied", "who": "real"}),
        ("goods", {"bought": "yes", "seller": "yes"}),
    ],
)
def test_对方不认或者拒绝以后最后能走到法院(book: str, answers: dict[str, str], reply: str) -> None:
    start = Situation(verdict="nothing", answers=answers, evidence_ready=0.8)
    assert "sue" in walk(BOOKS[book], start, reply)


@each_book
def test_不知道的事不拿来当理由(book: dict) -> None:
    known = {"evidence_ready_gte", "evidence_ready_lt", "element_ready"}
    known |= {"tried", "not_tried", "fact_missing"}
    for best in rank(book, Situation()):
        for rule in best.reasons:
            assert set(rule["when"]) <= known, (best.option["id"], rule)


# ---- 找法条的测评题 ----


def test_测评题的答案都在库里而且两半都有() -> None:
    questions = json.loads(QUESTIONS.read_text(encoding="utf-8"))["questions"]
    assert {article for item in questions for article in item["relevant"]} <= set(ARTICLES)
    assert len({item["question"] for item in questions}) == len(questions)
    for split in ("dev", "test"):
        part = [item for item in questions if item["split"] == split]
        assert sum(bool(item["relevant"]) for item in part) >= 40
        assert sum(not item["relevant"] for item in part) >= 5


# ---- 故意改坏，检查要能发现 ----


def _firm(text: str) -> Callable[[dict], None]:
    """把第一份短消息换成 [text]。"""

    def change(book: dict) -> None:
        draft = next(draft for draft in book["drafts"] if draft["form"] == "message")
        draft["tones"]["firm"] = text

    return change


def _caution(text: str) -> Callable[[dict], None]:
    return lambda book: book["cautions"].append(text)


BROKEN: list[tuple[str, Callable[[dict], Any], str]] = [
    ("laws", lambda d: d["articles"][0].update(text="诉讼时效期间为五年，谁也不能例外。"), "和用快照重新生成的不一致"),
    ("sources", lambda d: d["sources"][0].update(sha256="0" * 64), "指纹对不上"),
    ("sources", lambda d: d["sources"][0].update(kind="传说"), "只能是"),
    ("channels", lambda d: d["channels"][0].update(phone="一二三"), "写法不符合"),
    ("cases", lambda d: d["cases"][0].update(holding="法院认为，用别人的脸不用经过同意。" * 2), "一字不差"),
    ("cases", lambda d: d["cases"][0].update(result="有期徒刑九十年，罚金 999 万元。"), "找不到"),
    ("cases", lambda d: d["cases"][0].update(published_on="2020-01-01"), "发布日期"),
    ("index", lambda d: d.update(general="nowhere"), "general 要指向一个存在的剧本"),
    # 引用
    ("impostor", lambda d: d["options"][0].update(channel="hotline"), "引用了不存在的 hotline"),
    ("impostor", lambda d: d["options"][0]["laws"].append("civil-9999"), "不存在的 civil-9999"),
    ("impostor", lambda d: d["options"][0].update(draft="poem"), "引用了不存在的 poem"),
    ("impostor", lambda d: d["positions"][0]["requires"].append("luck"), "不存在的 luck"),
    ("impostor", lambda d: d["cases"].append("moon-landing"), "不存在的 moon-landing"),
    ("impostor", lambda d: d.update(mood="angry"), "多了没有约定的 mood"),
    # 该说的都说到
    ("impostor", lambda d: d["replies"].pop(0), "没有说对方 DONE 时怎么办"),
    ("impostor", lambda d: d["roles"][0]["verdicts"].append("clues"), "clues 出现了不止一次"),
    ("likeness", lambda d: d["roles"].pop(), "没有说「unclear」起什么作用"),
    ("likeness", lambda d: d["roles"][3].update(text="没看出 AI 痕迹，说明这份内容是真的，你可以放心相信它，也可以放心转发给别人。"), "不等于是真的"),
    ("likeness", lambda d: d["elements"].pop(3), "没有放鉴别结果的格子"),
    # 打分规则和期限
    ("likeness", lambda d: d["options"][0]["fit"][0].update(when={"mood_gte": 3}), "没有约定的 mood_gte"),
    ("likeness", lambda d: d["options"][0]["fit"][0].update(when={"tried": "magic"}), "没有 magic 这个办法"),
    ("likeness", lambda d: d["options"][0]["fit"][0].update(when={"answer": {"question": "kind", "is": "cat"}}), "没有 cat 这个选项"),
    ("likeness", lambda d: d["options"][0]["fit"].pop(), "没有写办过以后减 50 分"),
    ("likeness", lambda d: d["time_limits"][0].pop("restarts_on"), "重新起算和依据的条文要一起写"),
    ("likeness", lambda d: d["time_limits"][0].update({"from": "claim"}), "没有 claim 这个日期"),
    # 文稿
    ("likeness", _firm("{{nickname}}，那条内容用了我的脸，请今天就删掉"), "没有约定的变量"),
    ("likeness", _firm("{{#link}}那条内容用了我的脸，请今天就把它删掉"), "段落没有结束"),
    ("likeness", _firm("在吗，{{link}}，那条内容用了我的脸，请今天就删掉"), "没写干净"),
    ("likeness", _firm("你发的内容{{#link}} {{link}}{{/link}}用了我的脸，请今天就删掉"), "里侧多了空格"),
    ("likeness", _firm("你发的内容用了我的脸，今天不删，否则我把你挂到网上曝光你"), "像在威胁"),
    ("likeness", _firm("你发的内容用了我的脸，它明显是 AI 合成的，请今天就删掉"), "把线索说成了定论"),
    ("likeness", _firm("那条内容用了我的脸，{{#finding}}{{finding}}，{{/finding}}请今天就删掉"), "没有说明只是手机初查"),
    # 措辞
    ("likeness", _caution("他要是不删，先把页面和链接记录都存好"), "写「对方」"),
    ("likeness", _caution("对方说“再等等”的时候，问清楚等到哪一天"), "引号写「」"),
    ("likeness", _caution("有事打 13800138000 找我帮忙处理这件事"), "像是手机号"),
    ("likeness", _caution("有问题可以打 12366 去问一问怎么处理"), "渠道里没有 12366"),
    ("likeness", _caution("照这样做，这笔赔偿一定能要回来的"), "说得太满"),
    ("likeness", _caution("举证责任在你这边，要把证据准备好"), "没解释的行话"),
    ("likeness", _caution("看看民法典第七百条是怎么规定的再说"), "不要手写条号"),
    ("likeness", _caution("房东不退押金的，先把聊天记录存好"), "是旧方向的内容"),
]  # fmt: skip


@pytest.mark.parametrize(("file", "change", "message"), BROKEN)
def test_写错了会被查出来(
    data: Path, file: str, change: Callable[[dict], None], message: str
) -> None:
    paths = (data / f"{file}.json", data / "playbooks" / f"{file}.json")
    path = next(path for path in paths if path.exists())
    content = json.loads(path.read_text(encoding="utf-8"))
    change(content)
    path.write_text(json.dumps(content, ensure_ascii=False), encoding="utf-8")
    assert any(message in problem for problem in validate.problems(data))


def test_多出来的和改过的快照会被查出来(data: Path) -> None:
    (data / "snapshots" / "blog.html.gz").write_bytes(b"")
    assert "snapshots/blog.html.gz：清单和目录对不上" in validate.problems(data)
    page = data / "snapshots" / SOURCES["civil-code"]["snapshot"]
    page.write_bytes(gzip.compress(gzip.decompress(page.read_bytes()) + b" "))
    assert any("指纹对不上" in problem for problem in validate.problems(data))


def test_约定里有不认识的关键字要报错() -> None:
    """自己写的校验只认一部分关键字；遇到不认识的不能当作通过。"""
    with pytest.raises(SchemaError):
        schema_problems("a", {"format": "uri"}, "x")
