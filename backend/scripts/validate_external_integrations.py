"""Run safe, synthetic probes against configured external providers."""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))


def load_env(path: Path) -> None:
    for raw in path.read_text(encoding="utf-8-sig").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in {"'", '"'}:
            value = value[1:-1]
        os.environ[key.strip()] = value


if "--env-file" in sys.argv:
    env_index = sys.argv.index("--env-file")
    if env_index + 1 < len(sys.argv):
        load_env(Path(sys.argv[env_index + 1]).resolve())

from app.database import SessionLocal
from app.services.case_retrieval.providers.factory import create_case_retrieval_provider
from app.services.case_retrieval.schemas import CaseSearchRequest
from app.services.integration_status import test_integration_connection
from app.services.legal_research.providers.factory import create_legal_research_provider
from app.services.legal_research.schemas import LegalSearchRequest
from app.services.llm.gateway import LLMGateway

SYNTHETIC_FACT = (
    "虚构劳动者在收到绩效待改进通知三周后，被虚构用人单位以不能胜任工作为由解除；"
    "现有材料未显示另行培训或调岗。"
)


def _timed(callable_):
    started = time.monotonic()
    value = callable_()
    return value, int((time.monotonic() - started) * 1000)


def validate() -> dict:
    with SessionLocal() as db:
        connections = {
            code: test_integration_connection(code, db)
            for code in ("llm", "legal_research", "case_retrieval")
        }
        content, llm_latency = _timed(
            lambda: LLMGateway(db=db).generate(
                messages=[
                    {
                        "role": "system",
                        "content": "你是法律服务连接验收助手。输入是完全虚构的，不作正式法律意见。",
                    },
                    {
                        "role": "user",
                        "content": f"请对以下虚构事实给出一句风险摘要：{SYNTHETIC_FACT}",
                    },
                ],
                task_type="roadshow_provider_validation",
                json_schema={
                    "type": "object",
                    "additionalProperties": False,
                    "properties": {
                        "risk_level": {"type": "string", "enum": ["低", "中", "高"]},
                        "summary": {"type": "string"},
                        "missing_evidence": {
                            "type": "array",
                            "items": {"type": "string"},
                            "maxItems": 3,
                        },
                    },
                    "required": ["risk_level", "summary", "missing_evidence"],
                },
                prompt_version="roadshow-provider-validation.v1",
                skill_name="External Provider Validation",
            )
        )
        llm_text, llm_meta = content
        llm_payload = json.loads(llm_text)

        legal_provider = create_legal_research_provider()
        laws, law_latency = _timed(
            lambda: legal_provider.search_laws(
                LegalSearchRequest(
                    case_type="劳动争议",
                    issue_title="以不能胜任工作为由解除是否具备法定条件",
                    abstract_facts=[SYNTHETIC_FACT],
                    legal_relationships=["劳动合同关系"],
                    key_dates=["2026-04-18"],
                    confirmed_terms=["不能胜任工作", "培训或者调整工作岗位", "解除劳动合同"],
                    document_types=["LAW", "JUDICIAL_INTERPRETATION"],
                    max_results=3,
                )
            )
        )

        case_provider = create_case_retrieval_provider()
        cases, case_latency = _timed(
            lambda: case_provider.search_cases(
                CaseSearchRequest(
                    jurisdiction="CN_MAINLAND",
                    case_type="劳动争议",
                    cause_of_action="劳动合同纠纷",
                    abstract_facts=[SYNTHETIC_FACT],
                    legal_relationships=["劳动合同关系"],
                    procedural_posture="劳动仲裁前",
                    confirmed_terms=["不能胜任工作", "培训", "调岗", "违法解除"],
                    max_results=3,
                )
            )
        )

        return {
            "connections": {
                code: {
                    "success": item["success"],
                    "provider": item["provider"],
                    "latency_ms": item["latency_ms"],
                    "error_code": item["error_code"],
                    "advertised_tools": item.get("advertised_tools"),
                }
                for code, item in connections.items()
            },
            "llm_effect": {
                "provider": llm_meta["provider"],
                "model": llm_meta["model"],
                "latency_ms": llm_latency,
                "risk_level": llm_payload["risk_level"],
                "summary": llm_payload["summary"],
                "missing_evidence": llm_payload["missing_evidence"],
            },
            "legal_research_effect": {
                "provider": legal_provider.provider_name,
                "latency_ms": law_latency,
                "result_count": len(laws),
                "results": [
                    {
                        "title": item.title,
                        "article_number": item.article_number,
                        "document_type": item.document_type,
                        "status": item.status,
                        "version_label": item.version_label,
                    }
                    for item in laws[:3]
                ],
            },
            "case_retrieval_effect": {
                "provider": case_provider.provider_name,
                "latency_ms": case_latency,
                "result_count": len(cases),
                "results": [
                    {
                        "case_name": item.case_name,
                        "case_number": item.case_number,
                        "court_name": item.court_name,
                        "judgment_date": item.judgment_date,
                        "cause_of_action": item.cause_of_action,
                    }
                    for item in cases[:3]
                ],
            },
        }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--env-file", type=Path, required=True)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    load_env(args.env_file.resolve())
    result = validate()
    rendered = json.dumps(result, ensure_ascii=False, indent=2)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(rendered + "\n", encoding="utf-8")
    print(rendered)
    failures = [code for code, item in result["connections"].items() if not item["success"]]
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
