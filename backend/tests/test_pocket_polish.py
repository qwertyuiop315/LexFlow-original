"""云端润色：号码不外发，改稿动了内容就不采用，用量有上限。模型用替身，不联网。"""

from __future__ import annotations

import json
from collections.abc import Callable

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.services.llm.gateway import LLMGatewayError
from app.services.pocket import network, polish
from app.services.pocket.draft_facts import differences

client = TestClient(app)

ORIGINAL = "【自然人_001】您好，押金 2800 元说好 12月4日 退，到今天还没收到，请尽快转给我。"
GOOD = "【自然人_001】您好，约好 12 月 4 日退的 2800 元押金还没有收到，方便时请转给我，谢谢。"


class Model:
    """按顺序给出准备好的回答，并记下每次收到的话。"""

    def __init__(self, *answers: str | Exception) -> None:
        self.answers = list(answers)
        self.asked: list[list[dict[str, str]]] = []

    def __call__(self) -> Model:
        return self

    def generate(self, *, messages: list[dict[str, str]], **_: object) -> tuple[str, dict]:
        self.asked.append(list(messages))
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer, {}


def draft(text: str, *notes: str) -> str:
    return json.dumps({"text": text, "notes": list(notes)}, ensure_ascii=False)


@pytest.fixture
def model(monkeypatch: pytest.MonkeyPatch) -> Callable[..., Model]:
    monkeypatch.setattr(polish, "_limit", polish.HourlyLimit(polish.PER_HOUR))

    def use(*answers: str | Exception) -> Model:
        stand_in = Model(*answers)
        monkeypatch.setattr(polish, "LLMGateway", stand_in)
        return stand_in

    return use


def ask(text: str = ORIGINAL, tone: str = "gentle"):
    return client.post("/pocket/assist/polish", json={"text": text, "tone": tone})


def test_a_good_draft_comes_back_with_notes(model: Callable[..., Model]) -> None:
    asked = model(draft(GOOD, "语气更客气", " ", "句子更短", "把日期放前面", "多出来的说明")).asked
    answer = ask()
    assert answer.json() == {"text": GOOD, "notes": ["语气更客气", "句子更短", "把日期放前面"]}
    system, user = asked[0]
    assert "客气" in system["content"]
    assert user == {"role": "user", "content": ORIGINAL}


@pytest.mark.parametrize(
    "text",
    [
        "【自然人_001】您好，请把押金退给我，电话 13800000000",
        "请打到银行卡 6222 0000 0000 0000 000",
        "身份证号 310101199001011234",
    ],
)
def test_exposed_numbers_never_reach_the_model(model: Callable[..., Model], text: str) -> None:
    asked = model(draft(GOOD)).asked
    refused = ask(text)
    assert refused.status_code == 422
    assert "没有发出去" in refused.json()["detail"]
    assert asked == []


def test_a_changed_draft_gets_one_more_try(model: Callable[..., Model]) -> None:
    asked = model(draft(GOOD.replace("2800", "3000")), draft(GOOD)).asked
    assert ask().json()["text"] == GOOD
    first, retry = asked
    assert retry[: len(first)] == first
    assert "少了2800" in retry[-1]["content"]
    assert "多了3000" in retry[-1]["content"]


@pytest.mark.parametrize(
    "bad",
    [
        draft(GOOD.replace("【自然人_001】", "李姐")),
        draft(GOOD.replace("【自然人_001】", "【自然人_002】")),
        draft(GOOD + "否则按《民法典》第五百七十七条起诉。"),
        draft(GOOD.replace("方便时", "三天内")),
        draft(" "),
        "这不是 JSON",
    ],
)
def test_a_draft_that_stays_wrong_is_not_used(model: Callable[..., Model], bad: str) -> None:
    asked = model(bad, bad).asked
    refused = ask()
    assert refused.status_code == 502
    assert "没有采用" in refused.json()["detail"]
    assert len(asked) == 2


def test_no_second_try_when_the_phone_would_give_up(
    model: Callable[..., Model], monkeypatch: pytest.MonkeyPatch
) -> None:
    asked = model("这不是 JSON", draft(GOOD)).asked
    monkeypatch.setattr(polish, "llm_timeout_seconds", lambda: polish.TOTAL_SECONDS)
    assert ask().status_code == 502
    assert len(asked) == 1


@pytest.mark.parametrize(
    ("code", "status", "words"),
    [("llm_not_configured", 503, "没有接大模型"), ("llm_timeout", 502, "过一会儿再试")],
)
def test_model_failures_are_explained_plainly(
    model: Callable[..., Model], code: str, status: int, words: str
) -> None:
    model(LLMGatewayError("DeepSeek 认证失败", code=code))
    refused = ask()
    assert refused.status_code == status
    assert words in refused.json()["detail"]
    assert "DeepSeek" not in refused.text


@pytest.mark.parametrize(
    ("text", "tone", "status"),
    [("字" * 4001, "firm", 413), ("  ", "firm", 422), ("你好", "angry", 422)],
)
def test_requests_that_make_no_sense(
    model: Callable[..., Model], text: str, tone: str, status: int
) -> None:
    model()
    refused = ask(text, tone)
    assert refused.status_code == status
    assert isinstance(refused.json()["detail"], str)


def test_each_visitor_has_an_hourly_limit(
    model: Callable[..., Model], monkeypatch: pytest.MonkeyPatch
) -> None:
    model(*[draft(GOOD)] * (polish.PER_HOUR + 2))
    assert {ask().status_code for _ in range(polish.PER_HOUR)} == {200}
    assert ask().status_code == 429
    someone_else = client.post(
        "/pocket/assist/polish",
        json={"text": ORIGINAL, "tone": "firm"},
        headers={"X-Forwarded-For": "8.8.8.8, 10.0.0.2"},
    )
    assert someone_else.status_code == 429, "直接连过来的不是内网代理，它报的来源不能信"
    now = polish.time.monotonic()
    monkeypatch.setattr(polish.time, "monotonic", lambda: now + 3601)
    assert ask().status_code == 200


@pytest.mark.parametrize(
    ("hops", "expected"),
    [
        (["8.8.8.8"], "8.8.8.8"),
        (["8.8.8.8", "10.0.0.2", "127.0.0.1"], "8.8.8.8"),
        # 前面那段是对方自己填的，换着填也躲不开。
        (["1.2.3.4", "8.8.8.8", "127.0.0.1"], "8.8.8.8"),
        (["192.168.1.23", "127.0.0.1"], "192.168.1.23"),
    ],
)
def test_who_the_limit_counts_against(hops: list[str], expected: str) -> None:
    assert network.caller(hops) == expected


@pytest.mark.parametrize(
    ("before", "after"),
    [
        ("押金 2,800 元，2026-12-04 退", "2026年12月4日退2800元押金"),
        ("请在 12月7日 前转给我", "麻烦您在 12 月 7 号前转给我，看一下哪一天方便，咱们一块商量"),
        ("到今天还没收到", "至今没有收到"),
        ("依据民法典第五百七十七条", "依据《中华人民共和国民法典》第五百七十七条"),
        ("1. 退还押金 2800 元\n2. 给我单据", "请退还押金 2800 元，并给我单据"),
    ],
)
def test_the_same_facts_in_other_words(before: str, after: str) -> None:
    assert differences(before, after) == []


@pytest.mark.parametrize(
    ("before", "after"),
    [
        ("押金 2800 元", "押金 280 元"),
        ("退两千八", "退两千"),
        ("2.5万", "2.5元"),
        ("12月4日前", "4月12日前"),
        ("周五前退", "尽快退"),
        ("下个月退", "本月退"),
        ("一个月内", "两个月内"),
        ("下午三点前", "下午五点前"),
        ("请尽快退", "请在明天前退"),
        ("第十条之一", "第十条"),
        ("请退押金", "依据民法典，请退押金"),
        ("【手机号_001】", "【手机号_002】"),
    ],
)
def test_any_changed_fact_is_noticed(before: str, after: str) -> None:
    assert differences(before, after) != []
