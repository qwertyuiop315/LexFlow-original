"""Provider boundary for evidence-card advice. No provider receives the report itself."""

import json
from dataclasses import asdict, dataclass
from typing import Literal, Protocol

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from .evidence_cards import TIPS, edition, suggest_edition
from .llm.gateway import LLMGateway, LLMGatewayError


class AdviceRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    strategy: Literal["rules", "ai"] = "ai"
    expected_result_sha256: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")


class EvidenceCardOut(BaseModel):
    id: str
    observation: str
    support: str
    limit: str


class EditionOut(BaseModel):
    schema_id: str = Field(alias="schema")
    run_id: str
    result_sha256: str
    original_sha256: list[str]
    reading: str
    cards: list[EvidenceCardOut]
    tip: Literal["source", "limits", "locate"]
    suggestion: str
    sha256: str


class AdviceResponse(BaseModel):
    api_version: Literal["v1"] = "v1"
    mode: Literal["rules", "llm_selected", "rule_fallback"]
    explanation: EditionOut


@dataclass(frozen=True)
class AdviceSignals:
    comparison: bool
    inconclusive: bool


class AdviceProvider(Protocol):
    def select(self, signals: AdviceSignals) -> str:
        """Return JSON containing exactly one approved `tip`; raise AdviceUnavailable on outage."""
        ...


class AdviceUnavailable(Exception):
    pass


class GatewayAdviceProvider:
    def __init__(self, db: Session):
        self.db = db

    def select(self, signals: AdviceSignals) -> str:
        try:
            raw, _ = LLMGateway(db=self.db).generate(
                task_type="evidence_review_order",
                prompt_version="v1",
                messages=[
                    {
                        "role": "system",
                        "content": "根据匿名规则标记，选择优先核对原件来源 source、覆盖与冲突 limits 或对应位置 locate。只返回 JSON。",
                    },
                    {"role": "user", "content": json.dumps(asdict(signals))},
                ],
                json_schema={
                    "type": "object",
                    "properties": {"tip": {"type": "string", "enum": list(TIPS)}},
                    "required": ["tip"],
                    "additionalProperties": False,
                },
            )
        except LLMGatewayError as exc:
            raise AdviceUnavailable from exc
        return raw


def advise(base: dict, provider: AdviceProvider | None) -> dict:
    if provider is None:
        return {"api_version": "v1", "mode": "rules", "explanation": edition(base)}
    signals = AdviceSignals(
        comparison=len(base["original_sha256"]) > 1,
        inconclusive=any(
            card["support"]
            in {"适用证据不足。", "不能形成一致判断，需人工复核。", "本记录未提供阳性匹配证据。"}
            for card in base["cards"]
        ),
    )
    try:
        answer = suggest_edition(base, lambda: provider.select(signals))
    except AdviceUnavailable:
        answer = {"mode": "rule_fallback", "explanation": edition(base)}
    return {"api_version": "v1", **answer}
