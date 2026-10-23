from __future__ import annotations

from .cases import CONTRACT_REASONING_BENCHMARK_CASES
from .schemas import BenchmarkCase


V3_FAILED_CASE_KEYS = (
    "sale-termination-restitution",
    "tech-service-unpaid-fee",
    "tech-service-defect-damages",
    "termination-cure-period",
    "termination-purpose-frustrated",
    "termination-settlement-offset",
)


def benchmark_suite(name: str) -> tuple[BenchmarkCase, ...]:
    if name == "full":
        return CONTRACT_REASONING_BENCHMARK_CASES
    if name == "failed-cases":
        by_key = {case.key: case for case in CONTRACT_REASONING_BENCHMARK_CASES}
        return tuple(by_key[key] for key in V3_FAILED_CASE_KEYS)
    raise ValueError(f"Unknown benchmark suite: {name}")
