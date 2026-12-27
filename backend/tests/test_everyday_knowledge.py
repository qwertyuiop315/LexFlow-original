"""日常事务知识包：条文和官网一字不差，引用不断，文稿读得通，推荐会跟着情况变。

全部离线运行。检查规则写在 scripts/everyday/validate.py；这里先确认知识包能通过检查，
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
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from scripts.everyday import build_laws, validate
from scripts.everyday.build_laws import DATA, ExtractionError
from scripts.everyday.validate import Pack, Situation

PACK = Pack.load()
BOOKS = {book["id"]: book for book in PACK.playbooks}
SOURCES = {source["id"]: source for source in PACK.sources["sources"]}
ARTICLES = {article["id"]: article for article in PACK.laws["articles"]}
PAGES = [page for source in SOURCES.values() for page in build_laws.pages_of(source)]

each_book = pytest.mark.parametrize("book", BOOKS.values(), ids=BOOKS)


def test_the_whole_pack_passes_every_check() -> None:
    assert validate.problems() == []


# ---- 条文 ----


def test_laws_are_exactly_what_the_snapshots_say() -> None:
    rebuilt = build_laws.dump_json(build_laws.build(PACK.sources))
    assert (DATA / "laws.json").read_text(encoding="utf-8") == rebuilt


@pytest.mark.parametrize("page", PAGES, ids=lambda page: page["snapshot"])
def test_snapshot_fingerprint_and_origin(page: dict) -> None:
    raw = gzip.decompress((DATA / "snapshots" / page["snapshot"]).read_bytes())
    assert hashlib.sha256(raw).hexdigest() == page["sha256"]
    assert len(raw) == page["bytes"]
    assert re.match(r"https://www\.(gov|court\.gov)\.cn/", page["url"])


@pytest.mark.parametrize("source", SOURCES.values(), ids=SOURCES)
def test_every_paragraph_is_on_the_official_page(source: dict) -> None:
    """不经过抽取程序，另用最简单的办法去掉标签和空白，逐段到网页里找。"""
    page = build_laws.decode(build_laws.read_snapshot(source))
    page = re.sub(r"(?s)<(script|style)\b.*?</\1>|<[^>]*>", "", page)
    page = "".join(html.unescape(page).split())
    for article in source["articles"]:
        for paragraph in ARTICLES[article["id"]]["text"].split("\n"):
            assert "".join(paragraph.split()) in page, article["id"]


@pytest.mark.parametrize(
    ("article", "sentence"),
    [
        ("civil-188", "向人民法院请求保护民事权利的诉讼时效期间为三年"),
        ("civil-195", "从中断、有关程序终结时起，诉讼时效期间重新计算"),
        ("rental-10", "除住房租赁合同约定的情形以外，出租人无正当理由不得扣减押金"),
        ("arbrules-26", "应当自劳动人事关系终止之日起一年内提出"),
        ("labordispute-15", "劳动者以用人单位的工资欠条为证据直接提起诉讼"),
        ("supervision-20", "在2年内未被劳动保障行政部门发现，也未被举报、投诉的"),
        ("consumer-25", "消费者有权自收到商品之日起七日内退货，且无需说明理由，但下列商品除外"),
        ("return7-10", "七日期间自消费者签收商品的次日开始起算"),
        ("prepaid-14", "消费者自付款之日起七日内请求经营者返还预付款本金的，人民法院应予支持"),
        ("lending-25", "超过合同成立时一年期贷款市场报价利率四倍的除外"),
        ("cpl-165", "上年度就业人员年平均工资百分之五十以下的，适用小额诉讼的程序审理"),
        ("fees-13", "不超过1万元的，每件交纳50元"),
        ("fees-16", "适用简易程序审理的案件减半交纳案件受理费"),
        ("evidence-14", "手机短信、电子邮件、即时通信、通讯群组等网络应用服务的通信信息"),
        ("complaint-11", "还应当提供授权委托书原件以及受托人身份证明"),
        ("aiopinion-19", "在提交法庭时对使用人工智能辅助情况作出说明"),
    ],
)
def test_key_sentences(article: str, sentence: str) -> None:
    assert sentence in ARTICLES[article]["text"]


@pytest.mark.parametrize("article", ARTICLES.values(), ids=ARTICLES)
def test_article_text_is_clean(article: dict) -> None:
    """章节标题、网页页脚和修改附注都不能混进条文。"""
    text = article["text"]
    assert text[-1] in "。；："
    assert not re.search(r"责任编辑|扫一扫|分享到|&[a-z#]|<|\u3000|\u00a0", text)
    assert not re.search(r"(?m)^第[零一二三四五六七八九十百]+[编章节条]", text)


def test_versions_are_current() -> None:
    """后来修改过的法律，写现在的修正年份和施行日期，并说明条文为什么没有变。"""
    procedure, contract = SOURCES["civil-procedure-law"], SOURCES["labor-contract-law"]
    assert (procedure["number"], procedure["effective_from"]) == (
        "主席令第十一号（2023年修正）",
        "2024-01-01",
    )
    assert (contract["number"], contract["effective_from"]) == (
        "主席令第七十三号（2012年修正）",
        "2013-07-01",
    )
    for source in SOURCES.values():
        assert bool(source.get("amendments")) == bool(source.get("note")), source["id"]


def test_readme_matches_the_data() -> None:
    """给人看的来源和办法清单要和数据一致，改了数据忘了改说明，这里会发现。"""
    lines = (DATA / "README.md").read_text(encoding="utf-8").splitlines()
    for source in SOURCES.values():
        row = next(line for line in lines if f"[{source['title']}]({source['url']})" in line)
        facts = [source["number"], source["effective_from"], f"{len(source['articles'])} 条"]
        facts += [page["url"] for page in source.get("amendments", [])]
        assert [fact for fact in facts if fact not in row] == [], source["id"]
    everything = "\n".join(lines)
    for channel in PACK.channels["channels"]:
        assert channel["source_url"] in everything, channel["id"]
    for book in PACK.playbooks:
        titles = "；".join(option["title"] for option in book["options"])
        assert f"| {book['title']} | {titles} |" in lines, book["id"]


@pytest.mark.parametrize(
    ("name", "label_in_snapshot", "label", "message"),
    [
        # 2023 年的决定改过第一百三十条；2012 年的决定改过第五十七条。
        ("civil-procedure-law", "第一百三十条", "第一百三十条", "改过这一条"),
        ("labor-contract-law", "第五十七条", "第五十七条", "改过这一条"),
        # 前面增加了条文，后面的条号要顺延；照抄旧条号就是引错。
        ("civil-procedure-law", "第二百零一条", "第二百零一条", "和登记的不一样"),
    ],
)
def test_outdated_articles_are_refused(
    name: str, label_in_snapshot: str, label: str, message: str
) -> None:
    article = {"id": "x", "label": label, "label_in_snapshot": label_in_snapshot}
    with pytest.raises(ExtractionError, match=message):
        build_laws.check_still_current(SOURCES[name] | {"articles": [article]}, DATA)


def test_extraction_copes_with_official_page_layout() -> None:
    page = """<html><head><meta charset="utf-8"><title>押金办法</title></head><body>
    <script>第一条 脚本里的字不算</script><h1>押　金　办　法</h1>
    <p>（2020年1月1日公布　根据2024年1月1日《决定》修订）</p>
    <p>第一章　总　则</p><p>　　第一条　押金应当<b>按时</b>
    退还。</p><p>按照第二条办理。</p>
    <p>第二章　退　还</p><p>　　第二条&nbsp;有下列情形的，不退：</p><p>（一）损坏&#12289;遗失；</p>
    <p>第二条之外的情形，另行约定。</p><p>第三条　自 2024 年 1 月 1 日起施行。</p>
    <p>责任编辑：某某</p></body></html>"""
    articles = build_laws.full_text_articles(build_laws.page_lines(page.encode()), "押金办法")
    assert articles == {
        1: "押金应当按时退还。\n按照第二条办理。",
        2: "有下列情形的，不退：\n（一）损坏、遗失；\n第二条之外的情形，另行约定。",
        3: "自2024年1月1日起施行。",
    }


def test_missing_article_is_an_error_not_a_guess() -> None:
    source = SOURCES["housing-rental"] | {"articles": [{"id": "x", "label": "第九十九条"}]}
    with pytest.raises(ExtractionError, match="没有找到第九十九条"):
        build_laws.extract(build_laws.read_snapshot(source), source)


@pytest.mark.parametrize("url", ["http://www.gov.cn/a.htm", "https://www.gov.cn.example.com/a"])
def test_only_official_sites_are_fetched(url: str) -> None:
    with pytest.raises(ExtractionError, match="只抓取官方网站"):
        build_laws.download(url)


# ---- 重新抓取（不联网，用改过的快照代替官网返回的网页） ----


@pytest.fixture
def data(tmp_path: Path) -> Path:
    """知识包的一份副本，可以随便改。"""
    return Path(shutil.copytree(DATA, tmp_path / "everyday"))


def _refetch(
    monkeypatch: pytest.MonkeyPatch, data: Path, name: str, edit: Callable[[bytes], bytes]
) -> bool:
    raw = edit(build_laws.read_snapshot(SOURCES[name], data))
    monkeypatch.setattr(build_laws, "download", lambda _url: raw)
    monkeypatch.setattr(build_laws, "FETCH_INTERVAL_SECONDS", 0)
    sources = build_laws.read_json(data / "sources.json")
    return build_laws.refetch(sources, [name], write=True, data=data)


def test_refetch_ignores_page_code_but_records_the_new_page(
    monkeypatch: pytest.MonkeyPatch, data: Path
) -> None:
    unchanged = _refetch(monkeypatch, data, "housing-rental", lambda raw: raw + b"<!-- 1 -->")
    assert unchanged
    sources = build_laws.read_json(data / "sources.json")
    assert sources != PACK.sources
    assert build_laws.build(sources, data)["articles"] == PACK.laws["articles"]


def test_refetch_reports_a_changed_article(
    monkeypatch: pytest.MonkeyPatch, data: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    old, new = "无正当理由不得扣减押金", "不得扣减押金"
    unchanged = _refetch(
        monkeypatch, data, "housing-rental", lambda raw: raw.replace(old.encode(), new.encode())
    )
    assert not unchanged
    assert "1 项有变化" in capsys.readouterr().out


# ---- 期限 ----


@each_book
def test_when_time_limits_start_again(book: dict) -> None:
    """只有法律写明「中断后重新计算」的才重新算；七天退货、劳动监察两年这些不会。"""
    expected = {"limitation": ["demand", "agree", "pay_part"], "arbitration": ["demand", "agree"]}
    for limit in book["time_limits"]:
        assert limit["restarts_on"] == expected.get(limit["id"], []), limit["id"]


@pytest.mark.parametrize(
    ("limit", "length"),
    [
        (("wage", "arbitration", "end_date"), (1, 0, 0)),
        (("wage", "supervision", "due_date"), (2, 0, 0)),
        (("refund", "return-window", "received_date"), (0, 0, 7)),
        (("refund", "complaint", "aware_date"), (3, 0, 0)),
        (("prepaid-card", "cooling-off", "purchase_date"), (0, 0, 7)),
        *(((name, "limitation", "due_date"), (3, 0, 0)) for name in BOOKS),
    ],
)
def test_length_of_time_limits(limit: tuple[str, str, str], length: tuple[int, int, int]) -> None:
    book, name, start = limit
    found = next(item for item in BOOKS[book]["time_limits"] if item["id"] == name)
    assert (found["from"], (found["years"], found["months"], found["days"])) == (start, length)


# ---- 文稿 ----


@each_book
def test_drafts_read_well_with_and_without_details(book: dict) -> None:
    values = validate.sample_values(PACK, book)
    only_dates = {name: values[name] for name in validate.ALWAYS_GIVEN}
    for draft in book["drafts"]:
        for template in draft["tones"].values():
            for given in (values, only_dates):
                text = validate.render(template, given)
                assert "{" not in text and "}" not in text
                assert validate.text_problems(text) == []
            if draft["form"] == "document":
                # 不知道的内容留空给用户填，不能编。
                assert "＿＿" in validate.render(template, only_dates)


@each_book
def test_formal_papers_disclose_ai_help(book: dict) -> None:
    """交给法院和仲裁委的材料：文书末尾有说明，办理步骤里也要提醒先核对。"""
    for option in book["options"]:
        if option["stage"] < 5:
            continue
        draft = next(draft for draft in book["drafts"] if draft["id"] == option["draft"])
        assert "使用了人工智能辅助起草，本人已经逐项核对" in draft["tones"]["firm"]
        assert any("人工智能" in step and "逐项核对" in step for step in option["steps"])
        if option["channel"] == "court-online":
            assert "aiopinion-19" in option["laws"]


@pytest.mark.parametrize(
    ("book", "option", "law", "words"),
    [
        ("refund", "complaint-12315", "complaint-11", "授权委托书原件"),
        ("prepaid-card", "complaint-12315", "complaint-11", "授权委托书原件"),
        ("wage", "labor-complaint", "supervisionrules-13", "由你本人交"),
    ],
)
def test_helpers_cannot_complain_for_the_user(book: str, option: str, law: str, words: str) -> None:
    found = next(item for item in BOOKS[book]["options"] if item["id"] == option)
    assert law in found["laws"]
    assert any(words in step for step in found["steps"])


def test_template_sections() -> None:
    template = "{{#other}}{{other}}，{{/other}}{{^amount}}钱{{/amount}}{{amount}}还没到"
    assert validate.render(template, {"other": "老周", "amount": "80 元"}) == "老周，80 元还没到"
    assert validate.render(template, {"other": " "}) == "钱还没到"
    for broken in ("{{#other}}你好", "你好{{/other}}"):
        with pytest.raises(validate.TemplateError):
            validate.render(broken, {})


# ---- 认出是哪类事 ----


@pytest.mark.parametrize(
    ("said", "playbook"),
    [
        ("押金我下周一退你", "rent-deposit"),
        ("这个月兼职的工资二十号发", "wage"),
        ("退货收到了，三天内给你退款", "refund"),
        ("健身房要搬迁，年卡给你退费", "prepaid-card"),
        ("借你的钱月底还清", "loan"),
        ("周末把相机带给你", "other"),
        ("明天见", "other"),
    ],
)
def test_suggested_playbook(said: str, playbook: str) -> None:
    assert validate.suggest(PACK.playbooks, said) == playbook


# ---- 推荐 ----

FIRST_CHOICES = {
    # 依次是：刚到期、被拖了两次、被拒绝、联系不上、证据不足、金额很小、期限快到
    "rent-deposit": "remind written-notice mediation call confirm-facts settle small-claims",
    "wage": "remind written-notice labor-complaint call confirm-facts mediation arbitration",
    "refund": "remind written-notice complaint-12315 platform confirm-facts settle small-claims",
    "prepaid-card": "remind written-notice complaint-12315 call confirm-balance settle small-claims",
    "loan": "remind written-notice mediation call confirm-debt repay-plan small-claims",
    "other": "remind written-notice legal-advice call confirm-facts settle mediation",
}


@each_book
def test_first_choice_follows_the_situation(book: dict) -> None:
    ranked = {name: validate.rank(book, now)[0] for name, now in validate.TYPICAL.items()}
    chosen = [best.option["id"] for best in ranked.values()]
    assert chosen == FIRST_CHOICES[book["id"]].split()
    assert len(set(chosen)) == len(chosen)
    for name, best in ranked.items():
        assert best.score > 0 and any(rule["score"] > 0 for rule in best.reasons), name


def follow_advice(
    book: dict, reply: str | None, answers: dict[str, str] | None = None
) -> list[dict]:
    """每次都照首选办法做，对方每次都是同一种反应（None 是一直不回），直到没有新办法。"""
    now = Situation(overdue_days=1, evidence_ready=0.8, amount=2800, answers=answers or {})
    done = []
    for _ in range(20):
        best = validate.rank(book, now)[0]
        if best.score <= 0:
            return done
        done.append(best.option)
        waited = best.option["wait_days"]
        # 打电话咨询没有联系对方，对方没回复的天数接着算。
        contacted = best.option["channel"] is None
        now = replace(
            now,
            tried=now.tried | {best.option["id"]},
            # 对方又答应了新日子的，从新日子重新算过期几天。
            overdue_days=1 if reply == "PROMISE" else now.overdue_days + waited,
            replies=now.replies + ((reply,) if reply else ()),
            silent_days=None if reply else waited + (0 if contacted else now.silent_days or 0),
        )
    raise AssertionError(f"{book['id']} 一直在绕圈：{[option['id'] for option in done]}")


@each_book
@pytest.mark.parametrize("reply", ["DELAY", "REFUSE", "PARTIAL", "DENY", "ADMIT", "PROMISE", None])
def test_advice_moves_forward_until_someone_can_decide(book: dict, reply: str | None) -> None:
    done = [option["id"] for option in follow_advice(book, reply)]
    # 第一次总是客气地提醒；提醒最多两次，别的办法不会重复推荐。
    assert done[0] == "remind" and done.count("remind") <= 2
    assert len(done) - done.count("remind") == len(set(done) - {"remind"})
    # 一直谈不拢，最后要走到能给出结果的地方；帮忙这类事走到调解为止。
    assert ("mediation" if book["id"] == "other" else "small-claims") in done


@pytest.mark.parametrize(
    ("book", "answers", "never"),
    [
        ("wage", {"employer": "person"}, {"labor-complaint", "arbitration"}),
        ("wage", {"iou": "yes"}, {"arbitration"}),
        ("refund", {"seller": "person"}, {"complaint-12315"}),
        ("loan", {"mutual": "some"}, {"payment-order"}),
        ("other", {"stake": "favor"}, {"legal-advice", "mediation"}),
    ],
)
def test_answers_rule_out_options_that_do_not_apply(
    book: str, answers: dict[str, str], never: set[str]
) -> None:
    for reply in ("DELAY", "REFUSE", "DENY", "ADMIT", None):
        done = {option["id"] for option in follow_advice(BOOKS[book], reply, answers)}
        assert not done & never, reply


@pytest.mark.parametrize(
    ("book", "change", "first"),
    [
        # 对方是公司或中介的，主管部门管得着。
        ("rent-deposit", {"replies": ("REFUSE",), "answers": {"landlord": "company"}}, "housing-complaint"),
        ("rent-deposit", {"replies": ("PARTIAL",)}, "ask-breakdown"),
        # 七天快到了，先在平台上提交；退卡的要先留下书面要求。
        ("refund", {"overdue_days": 1, "days_to_limit": {"return-window": 2}}, "platform"),
        ("prepaid-card", {"overdue_days": 1, "days_to_limit": {"cooling-off": 2}}, "written-notice"),
        # 对方认账，趁现在把怎么还写下来。
        ("loan", {"replies": ("ADMIT",)}, "repay-plan"),
        ("loan", {"replies": ("ADMIT",), "tried": frozenset({"remind", "repay-plan", "written-notice"})}, "payment-order"),
        # 期限已经过了的，不能再说「快到了」。
        ("loan", {"replies": ("REFUSE",), "days_to_limit": {"limitation": -5}}, "mediation"),
        # 对方又给了新日子，还没到，不升级。
        ("rent-deposit", {"overdue_days": -2, "replies": ("DELAY", "PROMISE")}, "remind"),
    ],
)  # fmt: skip
def test_first_choice_in_special_situations(book: str, change: dict[str, Any], first: str) -> None:
    now = replace(validate.USUAL, **change)
    assert validate.rank(BOOKS[book], now)[0].option["id"] == first


def test_unknown_details_never_count() -> None:
    """不知道的事不拿来当理由：什么都不知道时，只有「证据齐了」「还没试过」这类条件成立。"""
    known = {"evidence_ready_gte", "evidence_ready_lt", "tried", "not_tried"}
    for book in PACK.playbooks:
        for best in validate.rank(book, Situation()):
            for rule in best.reasons:
                assert set(rule["when"]) <= known, (book["id"], best.option["id"], rule)


# ---- 故意改坏，检查要能发现 ----


def _edit(path: Path, change: Callable[[dict], None]) -> None:
    content = json.loads(path.read_text(encoding="utf-8"))
    change(content)
    path.write_text(json.dumps(content, ensure_ascii=False), encoding="utf-8")


def _limit(book: dict, name: str) -> dict:
    return next(limit for limit in book["time_limits"] if limit["id"] == name)


@pytest.mark.parametrize(
    ("file", "change", "message"),
    [
        ("laws", lambda d: d["articles"][0].update(text="诉讼时效期间为五年，谁也不能例外。"), "和用快照重新生成的不一致"),
        ("sources", lambda d: d["sources"][0].update(sha256="0" * 64), "指纹对不上"),
        ("sources", lambda d: d["sources"][0].update(kind="传说"), "只能是"),
        ("channels", lambda d: d["channels"][0].update(phone="一二三"), "写法不符合"),
        ("wage", lambda d: d["options"][0].update(channel="hotline"), "引用了不存在的 hotline"),
        ("wage", lambda d: d["options"][0]["laws"].append("civil-9999"), "不存在的 civil-9999"),
        ("wage", lambda d: d["options"][0].update(draft="poem"), "引用了不存在的 poem"),
        ("wage", lambda d: d["positions"][0]["requires"].append("luck"), "不存在的 luck"),
        ("wage", lambda d: d["replies"].pop(0), "没有说对方 PROMISE 时怎么办"),
        ("wage", lambda d: d["elements"][0].update(weight=9), "不能大于 3"),
        ("wage", lambda d: d.update(mood="angry"), "多了没有约定的 mood"),
        ("wage", lambda d: d["elements"][0]["evidence"][0].update(holds_promise=True), "正好写明一格"),
        # 重新起算：必须写，只能是约定的三种，还要有条文依据
        ("wage", lambda d: _limit(d, "supervision").pop("restarts_on"), "缺少 restarts_on"),
        ("wage", lambda d: _limit(d, "limitation").update(restarts_on=["cry"]), "只能是"),
        ("wage", lambda d: _limit(d, "supervision").update(restarts_on=["demand"]), "没有引用"),
        ("wage", lambda d: _limit(d, "limitation").update(restarts_on=[]), "不能写成空的"),
        # 打分规则
        ("loan", lambda d: d["options"][0]["fit"][0].update(when={"mood_gte": 3}), "没有约定的 mood_gte"),
        ("loan", lambda d: d["options"][0]["fit"][0].update(when={"tried": "magic"}), "没有 magic 这个办法"),
        ("loan", lambda d: d["options"][0]["fit"][0].update(score=99), "不能大于"),
        ("loan", lambda d: d["options"][0].update(fit=d["options"][0]["fit"][:3]), "合适和不合适"),
        # 文稿
        ("loan", lambda d: d["drafts"][0]["tones"].update(firm="{{nickname}}，之前借的钱麻烦这两天转给我"), "没有约定的变量"),
        ("loan", lambda d: d["drafts"][0]["tones"].update(firm="{{#other}}之前借的钱麻烦这两天转给我"), "段落没有结束"),
        ("loan", lambda d: d["drafts"][0]["tones"].update(firm="在吗，{{other}}，之前借的钱麻烦这两天转给我"), "没写干净"),
        ("loan", lambda d: d["drafts"][0]["tones"].update(firm="之前借给你的{{#amount}} {{amount}}{{/amount}}麻烦这两天转给我"), "里侧多了空格"),
        ("loan", lambda d: d["drafts"][0]["tones"].update(firm="{{other}}今天再不还钱，我就去你家堵门，你看着办"), "像在威胁"),
        # 地点：文书里写到了才要说明是什么地方
        ("wage", lambda d: d.update(place=None), "两边要对上"),
        ("loan", lambda d: d.update(place="还钱的地方"), "两边要对上"),
        # 措辞
        ("wage", lambda d: d["cautions"].append("他要是不给，先把考勤和聊天记录存好"), "写「对方」"),
        ("wage", lambda d: d["cautions"].append("对方说“再等等”的时候，问清楚等到哪一天"), "引号写「」"),
        ("rent-deposit", lambda d: d["cautions"].append("有事打 13800138000 找我帮忙"), "像是手机号"),
        ("rent-deposit", lambda d: d["cautions"].append("有问题可以打 12366 去问一问"), "渠道里没有 12366"),
        ("rent-deposit", lambda d: d["cautions"].append("照这样做，押金一定能要回来的"), "说得太满"),
        ("rent-deposit", lambda d: d["cautions"].append("举证责任在你，要把证据准备好"), "没解释的行话"),
        ("rent-deposit", lambda d: d["cautions"].append("看看民法典第七百条是怎么规定的"), "不要手写条号"),
        # 例句要能靠关键词认出是哪类事
        ("other", lambda d: d["promise_examples"].append("押金明天退给你"), "会被认成 rent-deposit"),
    ],
)  # fmt: skip
def test_mistakes_are_caught(
    data: Path, file: str, change: Callable[[dict], None], message: str
) -> None:
    path = data / f"{file}.json"
    _edit(path if path.exists() else data / "playbooks" / f"{file}.json", change)
    assert any(message in problem for problem in validate.problems(data))


def test_stray_and_edited_snapshots_are_caught(data: Path) -> None:
    (data / "snapshots" / "blog.html.gz").write_bytes(b"")
    assert "snapshots/blog.html.gz：清单和目录对不上" in validate.problems(data)
    page = data / "snapshots" / SOURCES["housing-rental"]["snapshot"]
    page.write_bytes(gzip.compress(gzip.decompress(page.read_bytes()) + b" "))
    assert any("指纹对不上" in problem for problem in validate.problems(data))


def test_schema_with_unsupported_keyword_is_refused() -> None:
    """自己写的校验只认一部分关键字；遇到不认识的要报错，不能当作通过。"""
    with pytest.raises(validate.SchemaError):
        validate.schema_problems("a", {"format": "uri"}, "x")
