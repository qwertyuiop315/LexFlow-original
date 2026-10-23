from __future__ import annotations

import platform

import pydantic

from ..hashing import canonical_hash
from .schemas import BenchmarkCase, ExecutionEnvironmentFingerprint


def build_environment_fingerprint(
    *,
    provider: str,
    model: str | None,
    prompt_version: str | None,
    cases: tuple[BenchmarkCase, ...],
) -> ExecutionEnvironmentFingerprint:
    case_set_sha256 = canonical_hash(
        [case.model_dump(mode="json") for case in cases]
    )
    payload = {
        "fingerprint_version": "contract-reasoning-environment.v1",
        "python_implementation": platform.python_implementation(),
        "python_version": platform.python_version(),
        "operating_system": platform.system() or "unknown",
        "operating_system_release": platform.release() or "unknown",
        "machine": platform.machine() or "unknown",
        "pydantic_version": pydantic.__version__,
        "provider": provider,
        "model": model,
        "prompt_version": prompt_version,
        "case_count": len(cases),
        "case_set_sha256": case_set_sha256,
    }
    return ExecutionEnvironmentFingerprint(
        **payload,
        fingerprint_sha256=canonical_hash(payload),
    )
