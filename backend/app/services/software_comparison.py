"""Bounded, parallel comparison of two or three local source snapshots."""

import hashlib
import json
import os
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from .software_insights import insights, sketch
from .software_lineage import compare_sources


def engine_src():
    sibling = Path(__file__).resolve().parents[4] / "os"
    return Path(os.getenv("LEXFLOW_OS_ROOT") or sibling).resolve() / "src"


def analyze(snapshot, allow_inventory=False):
    name, data = snapshot
    worker = Path(__file__).with_name("software_worker.py").resolve()
    environment = {
        key: os.environ[key]
        for key in ("PATH", "SystemRoot", "WINDIR", "TEMP", "TMP")
        if key in os.environ
    }
    with tempfile.TemporaryDirectory() as directory:
        deadline = time.monotonic() + 40
        for flags in ([], ["--without-trees"]):
            if allow_inventory:
                flags.append("--inventory")
            process = subprocess.run(
                [sys.executable, "-I", "-B", str(worker), str(engine_src()), name, *flags],
                cwd=directory,
                input=data,
                capture_output=True,
                timeout=max(0, deadline - time.monotonic()),
                env=environment,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            if not process.returncode:
                break
    if process.returncode:
        raise RuntimeError("OS 比较引擎启动或分析失败，请检查引擎路径和 Python 依赖。")
    result = json.loads(process.stdout)
    if "error" in result:
        raise ValueError(f"{name} · {result['error']}")
    return result


def report_digest(report):
    content = {key: value for key, value in report.items() if key != "sha256"}
    return hashlib.sha256(
        json.dumps(content, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


def evidence_base(report):
    metrics = report["metrics"]
    pairs = report["pairs"]
    location = (
        " ↔ ".join(f"{path}:{line}" for path, line in (pairs[0]["left"], pairs[0]["right"]))
        if pairs
        else "未定位到剩余对应位置"
    )
    ratio = "不适用" if metrics["similarity"] is None else f"{metrics['similarity']:.2%}"
    cards = [
        {
            "id": "S1",
            "observation": f"指纹相似度 {ratio}。" + report["reading"],
            "support": location,
            "limit": "归一化会忽略部分差异，不能证明复制方向或授权状态。",
        },
        {
            "id": "S2",
            "observation": f"两侧有 {metrics['identical_files']} 种完全相同的文件内容。",
            "support": "按文件字节哈希比较，包含公共来源。",
            "limit": "相同内容可能源于同一模板。",
        },
    ]
    for row in report.get("structure", []):
        score = "不适用" if row["similarity"] is None else f"{row['similarity']:.2%}"
        cards.append(
            {
                "id": f"S{len(cards) + 1}",
                "observation": f"{row['label']}相似度 {score}，剩余对应 {row['remaining']} 项。",
                "support": row["samples"][0] if row["samples"] else "适用证据不足。",
                "limit": "仅覆盖已解析的静态结构，无法推断运行行为或作者身份。",
            }
        )
    if "lineage" in report:
        trace = report["lineage"]
        support = "；".join(f"{row['label']}余 {row['remaining']} 项" for row in trace["rows"])
        for pair in trace["pairs"][:2]:
            locations = " ↔ ".join(f"{path}:{line}" for path, line in (pair["left"], pair["right"]))
            support += f"。{pair['kind']}  {locations}"
        cards.append(
            {
                "id": "S9",
                "observation": trace["conclusion"],
                "support": support,
                "limit": trace["limit"],
            }
        )
    if "insights" in report:
        extra = report["insights"]
        first, second = [
            "不适用" if value is None else f"{value:.2%}" for value in extra["coverage"]
        ]
        hit = extra["files"][0] if extra["files"] else None
        cards.append(
            {
                "id": "S6",
                "observation": f"指纹覆盖率 A {first}，B {second}。",
                "support": f"{hit['left']} ↔ {hit['right']}，共有 {hit['shared']} 个剩余指纹。"
                if hit
                else "适用证据不足。",
                "limit": "分母为各自扣除上游后的不同指纹数，无法换算成源码行数或复制比例。",
            }
        )
        cards.append(
            {
                "id": "S7",
                "observation": f"已识别的共同依赖中，上游可解释 {extra['upstream_packages']} 项，剩余 {extra['package_count']} 项。",
                "support": "请对照依赖清单、许可文件及源码声明核验来源。",
                "limit": "依赖名称相同不能证明版本相同，声明线索无法证明授权有效或许可合规。",
            }
        )
        if "assets" in extra and any(
            profile["inventory"].get("resources") for profile in report["profiles"][:2]
        ):
            asset = extra["assets"][0] if extra["assets"] else None
            cards.append(
                {
                    "id": "S8",
                    "observation": f"静态资源按内容去重，上游可解释 {extra['excluded_assets']} 项，剩余相同 {extra['asset_count']} 项。",
                    "support": f"{asset['left']} ↔ {asset['right']}"
                    if asset
                    else "没有定位到剩余字节相同的资源。",
                    "limit": "字节一致无法判断素材所有权，重新编码的资源可能无法匹配。",
                }
            )
    if "advanced" in report:
        from .software_p0.cards import evidence

        cards.extend(evidence(report["advanced"]))
    if "refactoring" in report:
        from .software_p3 import cards as refactoring_cards

        cards.extend(refactoring_cards(report["refactoring"]))
    if "semantic" in report:
        from .software_p2.local import card

        cards.append(card(report["semantic"]))
    if "architecture" in report:
        from .software_p4 import cards as architecture_cards

        cards.extend(architecture_cards(report["architecture"]))
    if "archaeology" in report:
        from .software_p5 import cards as archaeology_cards

        cards.extend(archaeology_cards(report["archaeology"]))
    if "professional" in report:
        from .software_p7 import cards as professional_cards

        cards.extend(professional_cards(report["professional"]))
    if "attribution" in report:
        from .software_attribution import card as origin_card

        cards.append(origin_card(report["attribution"]))
    return {
        "schema": "lexflow.software.cards.v1",
        "run_id": "software-" + report["sha256"],
        "original_sha256": [profile["sha256"] for profile in report["profiles"]],
        "result_sha256": report["sha256"],
        "reading": report["advice"],
        "cards": cards,
    }


def verify(artifact, payload):
    report = payload["software_report"]
    if (
        artifact.created_by != "software-comparison"
        or artifact.source_sha256 != report["profiles"][0]["sha256"]
        or not report["sha256"] == artifact.derived_sha256 == report_digest(report)
    ):
        raise ValueError("报告校验失败")
    return evidence_base(report)


def structural_metrics(facts):
    rows = []
    for key, label in [
        ("shapes", "统一函数结构 IR"),
        ("calls", "直接调用关系"),
        ("modules", "跨文件模块依赖"),
    ]:
        groups = [
            set(item.get(key, {}))
            if key == "shapes"
            else {tuple(edge) for edge in item.get(key, [])}
            for item in facts
        ]
        first, second = groups[:2]
        baseline = groups[2] if len(groups) == 3 else set()
        common = first & second
        remaining = common - baseline
        union = (first | second) - baseline
        samples = []
        for entry in sorted(remaining)[:8]:
            if key == "shapes":
                locations = [item[key][entry] for item in facts[:2]]
                samples.append(
                    " ↔ ".join(f"{path}:{line} · {name}" for path, line, name in locations)
                )
            else:
                samples.append(" → ".join(entry))
        valid = union and first and second and not any(item.get("skipped") for item in facts)
        rows.append(
            {
                "label": label,
                "left": len(first),
                "right": len(second),
                "excluded": len(common & baseline),
                "remaining": len(remaining),
                "samples": samples,
                "similarity": round(len(remaining) / len(union), 6) if valid else None,
            }
        )
    return rows


def preview(snapshots, pairs):
    from .software_worker import sources

    windows = [{} for _ in pairs]
    for side, snapshot in zip(("left", "right"), snapshots, strict=False):
        for path, data in sources(*snapshot):
            targets = [
                (index, pair[side][1]) for index, pair in enumerate(pairs) if pair[side][0] == path
            ]
            if not targets:
                continue
            lines = data.decode("utf-8-sig").replace("\r\n", "\n").replace("\r", "\n").split("\n")
            for index, line in targets:
                ends = pairs[index].get("ends")
                last = min(ends[int(side == "right")] + 2, line + 39) if ends else line + 3
                windows[index][side] = [
                    [number, lines[number - 1][:300]]
                    for number in range(max(1, line - 2), min(len(lines), last) + 1)
                ]
    return windows


def compare(snapshots, origins=None, *, attribution=False, previews=None):
    with ThreadPoolExecutor(max_workers=3) as pool:
        facts = (
            list(pool.map(analyze, snapshots, [True] * len(snapshots)))
            if attribution
            else list(pool.map(analyze, snapshots))
        )
    left, right = facts[:2]
    baseline = set(facts[2]["fingerprints"]) if len(facts) == 3 else set()
    first, second = set(left["fingerprints"]), set(right["fingerprints"])
    common = first & second
    remaining = common - baseline
    union = (first | second) - baseline
    left_names, right_names = set(left["functions"]), set(right["functions"])
    pairs = []
    shared_ir = set(left.get("shapes", {})) & set(right.get("shapes", {}))
    if len(facts) == 3:
        shared_ir -= set(facts[2].get("shapes", {}))
    ir_pairs = [
        {
            "fingerprint": key,
            "kind": "IR",
            "left": left["shapes"][key][:2],
            "right": right["shapes"][key][:2],
        }
        for key in sorted(shared_ir)[:8]
    ]
    seen = set()
    for key in sorted(remaining):
        locations = [snapshot["fingerprints"][key] for snapshot in facts[:2]]
        identity = tuple(tuple(location) for location in locations)
        if identity not in seen:
            seen.add(identity)
            pairs.append({"fingerprint": key, "left": locations[0], "right": locations[1]})
        if len(pairs) == 20:
            break
    profiles = [
        {
            "name": item["name"],
            "sha256": item["sha256"],
            "files": len(item["files"]),
            "lines": item["lines"],
            "functions": len(item["functions"]),
            "fingerprints": len(item["fingerprints"]),
            "capped": item["capped"],
        }
        for item in facts
    ]
    metrics = {
        "shared": len(common),
        "excluded": len(common & baseline),
        "remaining": len(remaining),
        "similarity": round(len(remaining) / len(union), 6) if union and first and second else None,
        "identical_files": len(set(left["files"].values()) & set(right["files"].values())),
        "shared_functions": len(left_names & right_names),
    }
    reading = f"两份作品有 {len(common)} 个共同词元指纹。" + (
        f"其中 {len(common & baseline)} 个也见于上游，余下 {len(remaining)} 个。"
        if len(facts) == 3
        else "未提供上游，尚未扣除共同来源。"
    )
    advice = (
        "请对照两侧标注行及相邻函数，核查模板、依赖和授权记录。"
        if pairs
        else "本次未定位到可独立复核的剩余指纹。建议核对版本、扫描范围和未纳入的文件。"
    )
    limits = (
        f"按 {left['window']} 个词元的窗口比较，每个文件最多保留 {left['limit']} 个不同指纹。"
        "标识符和数字会归一化。相似度为扣除上游后的指纹交并比，同名函数和相同文件数按扣除前统计。"
        "静态对应不能证明复制方向、作者身份或侵权，未匹配也不能排除复用。"
    )
    for profile, item in zip(profiles, facts, strict=False):
        profile["skipped"] = item.get("skipped", [])
        if "compatibility" in item:
            profile["compatibility"] = item["compatibility"]
        profile.update(
            languages=item.get("languages", {}),
            notices=item.get("notices", []),
            inventory=item.get("inventory", {}),
            sketch=sketch(item),
        )
    limits += (
        " 函数按统一中间表示 IR v1 比较，归一化控制流、调用、变量与字面量，保留常见运算符。结构相同不能证明语义等价。调用按直接调用双方名称比较，模块按可唯一定位的跨文件调用路径比较。"
        "未解析文件、任一侧缺少样本或扣除后并集为空时，相应结构比例不适用。重载、改名、路径变化及动态调用可能影响结果。"
    )
    structure = structural_metrics(facts)
    if ir_pairs:
        reading += f" 另有 {len(shared_ir)} 种函数体在统一表示下对应。"
        if not pairs:
            advice = "词元窗口未定位到剩余对应，请对照 IR 标注的函数原文，核查运算、参数和返回值。"
    if not first or not second:
        advice += " 一侧未提取到足够词元，词元比例不适用。"
    diagnostics = [row for p in profiles for row in p.get("compatibility", {}).get("files", [])]
    if any(row.get("adaptations") for row in diagnostics):
        limits += " 个别结构使用等长兼容适配，词元及定位来自原文。请回查标记行并核实编译环境。"
    if any(row.get("version_note") for row in diagnostics):
        advice += " 检出待核的版本差异，请核对项目目标、运行环境及逐文件语法线索。"
    if any(profile["skipped"] for profile in profiles):
        advice += " 有文件未完成语法解析，请检查语言、语法和解析器依赖。"
    elif structure[0]["similarity"] is not None and metrics["similarity"] is not None:
        if structure[0]["similarity"] < metrics["similarity"]:
            advice += " 局部指纹的重合比例高于完整函数体结构，请优先检查短片段、公共初始化逻辑及函数拆分。"
        elif structure[0]["similarity"] > metrics["similarity"]:
            advice += " 函数体结构的重合比例高于局部指纹，请核查控制流程相近的函数是否使用了不同数据和参数。"
    extra = insights(facts, baseline, remaining)
    if None not in extra["coverage"] and abs(extra["coverage"][0] - extra["coverage"][1]) >= 0.3:
        advice += " 双向覆盖率相差至少 30 个百分点，请对照项目规模和文件级匹配，检查局部复用。"
    limits += " 文件按剩余指纹数列出前 12 对。依赖仅比较已解析清单中的直接依赖名称，许可声明需对照原件复核。"
    for profile, origin in zip(profiles, origins or [], strict=False):
        if origin:
            profile["github"] = origin
    lineage = compare_sources(facts, profiles)
    if lineage["conflicts"]:
        advice += " 优先核对结构差异标注处的实参顺序、变量复用及常量。"
    report = {
        "schema": "lexflow.software.v5",
        "lineage": lineage,
        "profiles": profiles,
        "metrics": metrics,
        "pairs": sorted(pairs, key=lambda pair: pair["left"]),
        "ir_version": "ir-v1",
        "ir_pairs": ir_pairs,
        "insights": extra,
        "structure": structure,
        "left_only": sorted(left_names - right_names)[:20],
        "right_only": sorted(right_names - left_names)[:20],
        "reading": reading,
        "advice": advice,
        "limits": limits,
    }
    if attribution:
        component_pass = attribute(snapshots)
        report["attribution"] = component_pass["report"]
        if previews is not None:
            previews.update(component_pass["previews"])
    report["sha256"] = report_digest(report)
    return report


def attribute(snapshots):
    worker = Path(__file__).with_name("software_attribution") / "worker.py"
    header = json.dumps([(name, len(data)) for name, data in snapshots]).encode()
    environment = {
        k: os.environ[k] for k in ("PATH", "SystemRoot", "WINDIR", "TEMP", "TMP") if k in os.environ
    }
    with tempfile.TemporaryDirectory() as directory:
        try:
            proc = subprocess.run(
                [sys.executable, "-I", "-B", str(worker)],
                cwd=directory,
                env=environment,
                capture_output=True,
                timeout=25,
                input=header + b"\n" + b"".join(data for _, data in snapshots),
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        except subprocess.TimeoutExpired as exc:
            raise ValueError("组件归因超过 25 秒，请按模块缩小材料。") from exc
    if proc.returncode:
        raise ValueError("未能完成组件归因，请检查材料和本机 PyYAML 依赖。")
    result = json.loads(proc.stdout)
    if "error" in result:
        raise ValueError(result["error"])
    return result
