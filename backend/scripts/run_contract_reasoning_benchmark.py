from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

from dotenv import load_dotenv

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.services.legal_reasoning.benchmark import (
    CONTRACT_REASONING_BENCHMARK_CASES,
    ContractReasoningBenchmarkRunner,
    benchmark_suite,
)
from app.services.legal_reasoning.benchmark.report import render_markdown
from app.services.legal_reasoning.providers.factory import create_reasoning_provider


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Run the fictional Contract Reasoning Benchmark v1."
    )
    parser.add_argument("--provider", required=True, choices=("openai", "claude", "glm"))
    parser.add_argument("--output", type=Path)
    parser.add_argument(
        "--suite",
        choices=("failed-cases", "full"),
        default="full",
        help="Run the six V3 structural failures or the complete 20-case benchmark.",
    )
    parser.add_argument(
        "--case-key",
        help="Run one fictional benchmark case for provider diagnostics before the full 20-case run.",
    )
    args = parser.parse_args()
    if os.getenv("RUN_CONTRACT_REASONING_BENCHMARK", "").strip() != "1":
        parser.error("Set RUN_CONTRACT_REASONING_BENCHMARK=1 to authorize real model calls.")
    environment = _provider_environment()
    environment["LEGAL_REASONING_PROVIDER"] = args.provider
    provider = create_reasoning_provider(environment=environment)
    cases = benchmark_suite(args.suite)
    if args.case_key:
        cases = tuple(
            case for case in CONTRACT_REASONING_BENCHMARK_CASES if case.key == args.case_key
        )
        if not cases:
            parser.error(f"Unknown benchmark case key: {args.case_key}")
    report = ContractReasoningBenchmarkRunner(provider).run(cases, execution_mode="real_provider")
    markdown = render_markdown(report)
    if args.output:
        args.output.write_text(markdown, encoding="utf-8")
        print(f"benchmark_report={args.output}")
    else:
        print(markdown)
    return 0


def _provider_environment(env_file: Path = BACKEND_DIR / ".env") -> dict[str, str]:
    load_dotenv(dotenv_path=env_file, override=False)
    return dict(os.environ)


if __name__ == "__main__":
    raise SystemExit(main())
