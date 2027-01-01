"""Read-only projections of a verified component attribution report.

JSON keeps complete values and provenance. Human-readable exports use the
same recorded totals, interval IDs, source locations and review history.
"""

import json
from collections.abc import Iterator

ACTION = {"retain": "人工保留", "restore": "恢复自动扣除"}
NOTICES = {
    "manifest": "清单许可",
    "spdx": "SPDX",
    "license": "许可正文",
    "copyright": "版权",
    "notice": "声明",
}


def _short(value: str, limit: int = 100) -> str:
    text = " ".join(value.split())
    return text if len(text) <= limit else text[: limit - 1] + "…"


def _point(path: str, line: int) -> str:
    if not path:
        return ""
    return f"{path}  L{line}" if line else path


def _span(location: dict, *, brief: bool = False) -> str:
    path = location["path"]
    if brief and len(path) > 72:
        path = "…" + path[-71:]
    return f"{path}  L{location['start']}–{location['end']}"


def _warnings(data: dict) -> Iterator[tuple[str, str]]:
    if not data["upstream"]:
        yield "U", "缺少可核查的上游源码，来源待查。"
    if data["partial"]:
        yield "全局", "扫描或展示有缺口，请核对材料范围。"
    for issue in data["issues"]:
        yield "全局", issue
    for side in data["sides"]:
        for issue in side["issues"]:
            yield side["role"], issue
    for name, variants in data["variants"].items():
        details = "，".join(f"{role} {'、'.join(values)}" for role, values in variants.items())
        yield "版本", f"{name} 存在多个版本，{details}"


def _summary(data: dict) -> list[tuple[int, str]]:
    totals = data["summary"]
    history = data["history"]
    result = [
        (1, "组件与共同上游复核"),
        (
            0,
            f"方法 {data['version']} / {data['algorithm']}。从所给文件定位双方共有的连续有效行，核对上游位置、信息量及重复情况。行数与词元指纹分开统计。",
        ),
        (
            0,
            f"共同源码 {totals['shared']} 行，满足自动扣除条件 {totals['automatic']} 行。人工调整 {len(history)} 次后，当前扣除 {totals['excluded']} 行，保留待核 {totals['remaining']} 行。",
        ),
    ]
    for side in data["sides"]:
        role = side["role"]
        result.append(
            (
                0,
                f"{role}  清单根项目 {len(side['roots'])} 个，依赖记录 {len(side['packages'])} 项，许可及版权声明 {len(side['notices'])} 条。",
            )
        )
        if side["issues"]:
            warning = next(
                (w for w in side["issues"] if "许可" in w or "LICENSE" in w), side["issues"][0]
            )
            result.append((0, f"{role}  待核  {_short(warning)}"))
        conflicts = sum(1 for item in side["packages"] if item.get("install_conflict"))
        if conflicts:
            result.append(
                (0, f"{role}  有 {conflicts} 条安装清单与锁定记录不一致，请对照组件清单核查。")
            )
    if not data["upstream"]:
        result.append((0, "缺少可核查的上游源码，未据此扣除共同源码。"))
    if data["partial"]:
        result.append((0, "本次扫描或展示有缺口，请核对覆盖提示。"))
    if data["issues"]:
        result.append((0, "定位提示  " + _short(data["issues"][0])))
    if data["variants"]:
        names = "、".join(list(data["variants"])[:3])
        result.append(
            (
                0,
                f"发现 {len(data['variants'])} 个同名异版组件，请核对版本冲突。涉及 {_short(names)}。",
            )
        )
    if history:
        event = history[-1]
        result.append(
            (
                0,
                f"最近调整  {ACTION[event['action']]}  区间 {event['region'][:12]}  {_short(event['reviewer'], 32)}  {_short(event['at'], 40)}  {_short(event['reason'])}",
            )
        )
    # Include a traceable example, preferring the latest adjusted region.
    example = next(
        (r for r in data["regions"] if history and r["id"] == history[-1]["region"]), None
    )
    if example is None:
        example = next(iter(data["regions"]), None)
    if example:
        sources = example["sources"]
        upstream = _span(sources[0], brief=True) if sources else "未定位"
        if example["source_count"] > 1:
            upstream += f"（共 {example['source_count']} 处候选，仅列首处）"
        result.append(
            (
                0,
                f"区间 {example['id'][:12]}  A {_span(example['left'], brief=True)}  B {_span(example['right'], brief=True)}  U {upstream}",
            )
        )
    result.extend(
        [
            (0, data["limit"]),
            (
                0,
                "完整组件见 components.json。位置、文件及摘录摘要和调整依据见 references.json 与 evidence.xlsx。",
            ),
        ]
    )
    return result


def _tables(data: dict) -> dict[str, list[list]]:
    packages = [
        [
            "角色",
            "性质",
            "组件名称",
            "版本",
            "声明范围",
            "已锁定",
            "声明位置",
            "锁定位置",
            "依赖路径",
            "安装路径",
            "实际文件示例",
            "PURL",
            "别名",
            "实装名称",
            "实装版本",
            "实装清单位置",
            "与锁定记录冲突",
        ]
    ]
    notices = [["角色", "类型", "组件目录", "声明位置", "声明摘录", "文件 SHA-256"]]
    files = [["角色", "文件路径", "字节数", "文件 SHA-256"]]
    coverage = [["角色", "已读源码文件数", "源码行数", "索引行数", "待核事项"]]
    for side, stats in zip(data["sides"], data["coverage"], strict=True):
        role = side["role"]
        coverage.append([role, stats["files"], stats["lines"], stats["indexed"], ""])
        for root in side["roots"]:
            packages.append(
                [
                    role,
                    "根项目",
                    root["name"],
                    root["version"],
                    "",
                    "",
                    _point(root["path"], root["line"]),
                    "",
                    "",
                    "",
                    "",
                    "",
                    "",
                ]
            )
        for item in side["packages"]:
            if item["source"] == "installed":
                relation = "仅有安装文件"
            elif item["direct"]:
                relation = "直接依赖"
            elif item["chain"]:
                relation = "间接依赖"
            else:
                relation = "锁文件条目"
            packages.append(
                [
                    role,
                    relation,
                    item["name"],
                    item["version"],
                    item["declared"],
                    "是" if item["locked"] else "否",
                    _point(item["manifest"], item["declaration_line"]),
                    _point(item["lockfile"], item["lock_line"]),
                    " → ".join(item["chain"]),
                    item["install_path"],
                    "\n".join(item["files"]),
                    item["purl"],
                    item.get("alias", ""),
                    item.get("installed_name", ""),
                    item.get("installed_version", ""),
                    _point(
                        item.get("installed_manifest", ""),
                        item.get("installed_version_line", 0) or item.get("installed_name_line", 0),
                    ),
                    "是" if item.get("install_conflict") else "",
                ]
            )
        for notice in side["notices"]:
            notices.append(
                [
                    role,
                    NOTICES.get(notice["kind"], notice["kind"]),
                    notice["component"],
                    _point(notice["path"], notice["line"]),
                    notice["value"],
                    notice["sha256"],
                ]
            )
        files.extend([role, f["path"], f["bytes"], f["sha256"]] for f in side["inventory"])
    coverage.extend([role, "", "", "", value] for role, value in _warnings(data))
    regions = [
        [
            "区间 ID",
            "类别",
            "行数",
            "可自动扣除",
            "当前处理",
            "A 位置",
            "B 位置",
            "U 候选数",
            "U 位置",
            "自动判断依据",
            "版本冲突",
        ]
    ]
    locations = [
        ["区间 ID", "角色", "文件路径", "首行", "末行", "文件 SHA-256", "摘录 SHA-256", "关联组件"]
    ]
    for row in data["regions"]:
        regions.append(
            [
                row["id"],
                "整文件" if row["kind"] == "file" else "局部片段",
                row["lines"],
                "是" if row["eligible"] else "否",
                "扣除" if row["excluded"] else "保留",
                _span(row["left"]),
                _span(row["right"]),
                row["source_count"],
                "\n".join(map(_span, row["sources"])),
                row["reason"],
                "、".join(row["conflicts"]),
            ]
        )
        for role, loc in [
            ("A", row["left"]),
            ("B", row["right"]),
            *(("U", src) for src in row["sources"]),
        ]:
            components = "、".join(
                c["name"] + ("@" + c["version"] if c["version"] else "") for c in loc["components"]
            )
            locations.append(
                [
                    row["id"],
                    role,
                    loc["path"],
                    loc["start"],
                    loc["end"],
                    loc["sha256"],
                    loc["excerpt_sha256"],
                    components,
                ]
            )
    adjustments = [["顺序", "区间 ID", "操作", "理由", "复核人", "时间", "调整前报告 SHA-256"]]
    adjustments.extend(
        [i, h["region"], ACTION[h["action"]], h["reason"], h["reviewer"], h["at"], h["parent"]]
        for i, h in enumerate(data["history"], 1)
    )
    return {
        "组件清单": packages,
        "上游区间": regions,
        "区间引用": locations,
        "许可声明": notices,
        "调整记录": adjustments,
        "归因文件摘要": files,
        "覆盖提示": coverage,
    }


def extend(
    report: dict, parts: list[tuple[int, str]], tables: dict[str, list[list]]
) -> dict[str, bytes]:
    """Build both JSON views from the same snapshot as report.json; never rescan sources."""
    data = report["attribution"]
    materials = []
    for side, profile in zip(data["sides"], report["profiles"], strict=True):
        materials.append(
            {
                "role": side["role"],
                **{
                    k: profile[k]
                    for k in ("name", "sha256", "github", "repositories")
                    if k in profile
                },
            }
        )
    shared = {
        "report_sha256": report["sha256"],
        "materials": materials,
        **{k: data[k] for k in ("version", "algorithm", "variants", "partial", "limit")},
    }
    components = {
        **shared,
        "sides": [
            {k: side[k] for k in ("role", "roots", "packages", "dependency_partial")}
            for side in data["sides"]
        ],
    }
    references = {
        **data,
        **shared,
        "sides": [
            {k: v for k, v in side.items() if k not in ("roots", "packages")}
            for side in data["sides"]
        ],
    }
    tables.update(_tables(data))
    parts.extend(_summary(data))
    return {
        name: json.dumps(view, ensure_ascii=False, allow_nan=False, indent=2).encode("utf-8")
        for name, view in (("components.json", components), ("references.json", references))
    }
