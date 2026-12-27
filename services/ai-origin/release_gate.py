"""Check the frozen workload and generate an auditable release decision."""

from collections import Counter
import json
import math
import sys
from release_eval import ROOT, P, POLICY, digest, stats, load
from release_external import TEST_SHA


def assess(metrics, external, perf):
    if (
        metrics["policy_sha256"] != digest(POLICY.read_bytes())
        or external["source_sha256"] != TEST_SHA
    ):
        raise ValueError("input fingerprint mismatch")
    if metrics["models"] != {k: load(k)[1] for k in ("cn", "py", "c")}:
        raise ValueError("model fingerprint mismatch")
    groups = {k: metrics["groups"][k] for k in P["hc3_sha256"]}
    groups.update({k: external["overall"][k] for k in ("py", "c")})
    if len(external["groups"]) != 40 or set(external["blends"]) != {"25", "50", "75"}:
        raise ValueError("external groups incomplete")
    groups.update(external["groups"])
    for k, v in groups.items():
        if (
            any(type(n) is not int or n < 0 for n in v["counts"].values())
            or stats(Counter(v["counts"])) != v
        ):
            raise ValueError(k)
    failed = [k for k, v in groups.items() if not v["metrics_pass"]]
    for ext in ("txt", "py", "c"):
        t = perf["timings"][ext]
        samples = t["samples_ms"]
        if (
            len(samples) != 20
            or any(not math.isfinite(v) or v <= 0 for v in samples)
            or sorted(samples)[18] != t["p95_ms"]
        ):
            raise ValueError(ext)
    resources = (
        perf["peak_rss_mib"] <= P["max_peak_rss_mib"]
        and perf["peak_temp_mib"] <= P["max_temp_mib"]
        and perf["install_mib"] <= P["max_install_mib"]
        and all(v["p95_ms"] <= P["max_p95_ms"] for v in perf["timings"].values())
        and not any(perf["remaining_rows"].values())
        and not perf["remaining_parts"]
        and not perf["remaining_materials"]
    )
    blockers = []
    if not resources:
        blockers.append("resource_limits")
    if failed:
        blockers.append("quality_thresholds")
    if metrics.get("author_project_isolation") != "verified":
        blockers.append("unverified_author_project_split")
    if not external.get("natural_mixed_ground_truth"):
        blockers.append("no_natural_mixed_ground_truth")
    return dict(
        scope="local_text_and_code",
        resource_pass=resources,
        blocked=bool(blockers),
        blockers=blockers,
        failed_groups=failed,
    )


def published():
    return assess(
        *(
            json.loads((ROOT / "examples" / f"release-{name}.json").read_bytes())
            for name in ("metrics", "external", "performance")
        )
    )


if __name__ == "__main__":
    status = published()
    print(json.dumps(status, indent=2))
    sys.exit(2 if status["blocked"] else 0)
