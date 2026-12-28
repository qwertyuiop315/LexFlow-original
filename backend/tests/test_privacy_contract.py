"""手机端和电脑端共用同一组脱敏用例，保证两端认得同样的号码、生成同样的占位符。"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.services.outbound_guard import exposed_identifiers
from app.services.redaction import RedactionService

CASES = json.loads(
    (Path(__file__).resolve().parents[2] / "contracts/privacy-cases.json").read_text("utf-8")
)


def mask(text: str) -> str:
    result, start = [], 0
    for candidate in sorted(RedactionService().detect(text), key=lambda item: item.start_offset):
        if candidate.start_offset < start:
            continue
        result += [text[start : candidate.start_offset], candidate.replacement]
        start = candidate.end_offset
    return "".join([*result, text[start:]])


@pytest.mark.parametrize("case", CASES["mask"], ids=lambda case: case["masked"])
def test_masks_like_the_phone(case: dict[str, str]) -> None:
    assert mask(case["text"]) == case["masked"]


@pytest.mark.parametrize("case", CASES["keep"], ids=lambda case: case["why"])
def test_leaves_ordinary_text_alone(case: dict[str, str]) -> None:
    assert mask(case["text"]) == case["text"]


@pytest.mark.parametrize("case", CASES["exposed"], ids=lambda case: case["text"])
def test_finds_exposed_numbers(case: dict[str, object]) -> None:
    assert exposed_identifiers([str(case["text"])]) == case["kinds"]
