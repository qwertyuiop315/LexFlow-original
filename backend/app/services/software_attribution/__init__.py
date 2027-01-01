"""Local component attribution. The same code runs inside the offline verifier."""

import io
import json
import posixpath
import stat
import zipfile
import zlib
from collections import defaultdict
from hashlib import sha256
from pathlib import PurePosixPath

from . import dependencies, notices, regions

if __package__ == "software_attribution":
    from software_worker import archive_path
else:
    from ..software_worker import archive_path

VERSION = "component-origin-v1"
MAX_HISTORY = 128
MAX_TOTAL = 12 * 1024 * 1024
MAX_MEMBER = 2 * 1024 * 1024
LIMIT = "只核对已提供的文件及非空对应行。声明、版本和路径不能单独证明源码来源、授权或复制方向。"


def read_snapshot(name, blob):
    """Include vendored source and lockfiles skipped by the fingerprint engine. No disk extraction."""
    if not name.lower().endswith(".zip"):
        return {name: blob}, []
    files = {}
    budget = MAX_TOTAL
    skipped = 0
    try:
        with zipfile.ZipFile(io.BytesIO(blob)) as archive:
            entries = archive.infolist()
            if len(entries) > 1024:
                raise ValueError("每份材料最多 1024 个 ZIP 条目。")
            for entry in entries:
                path = archive_path(entry, name)
                if (
                    path.is_absolute()
                    or ".." in path.parts
                    or ":" in str(path)
                    or len(str(path)) > 240
                    or stat.S_ISLNK(entry.external_attr >> 16)
                    or entry.flag_bits & 1
                    or not entry.orig_filename.isprintable()
                ):
                    raise ValueError("无法核对包含无效路径、链接或加密条目的材料。")
                if entry.is_dir() or {".git", "__macosx", ".venv", "__pycache__"}.intersection(
                    p.lower() for p in path.parts
                ):
                    continue
                leaf = path.name.lower()
                if not (
                    path.suffix.lower() in regions.EXTENSIONS
                    or leaf in ("package.json", "package-lock.json", "pnpm-lock.yaml")
                    or notices.DOC.match(leaf)
                ):
                    continue
                if str(path) in files:
                    raise ValueError("组件归因发现重复路径，请核对 ZIP 文件。")
                if entry.file_size > min(budget, MAX_MEMBER) or entry.compress_type not in (0, 8):
                    skipped += 1
                    continue
                budget -= entry.file_size
                files[str(path)] = archive.read(entry)
    except (zipfile.BadZipFile, zlib.error, EOFError, NotImplementedError) as exc:
        raise ValueError("无法读取组件归因材料，请检查 ZIP 完整性。") from exc
    if not files:
        raise ValueError("没有可核对的源码、依赖清单或许可材料。")
    return dict(sorted(files.items())), (
        [f"读取预算或压缩格式限制，跳过 {skipped} 个文件。"] if skipped else []
    )


def _side(files, skipped, role):
    deps = dependencies.analyze(files)
    decl = notices.analyze(files)
    inventory = [
        {"path": path, "sha256": sha256(data).hexdigest(), "bytes": len(data)}
        for path, data in files.items()
    ]
    return {
        "role": role,
        "inventory": inventory,
        "packages": deps["packages"],
        "roots": deps["roots"],
        "notices": decl["notices"],
        "issues": skipped + deps["issues"] + decl["issues"],
        "partial": bool(skipped or deps["partial"] or decl["partial"]),
        "dependency_partial": deps["partial"],
    }


def _owners(side):
    """Package metadata is a lead, never a substitute for a three-way code match."""
    owners = defaultdict(set)
    for root in side["roots"]:
        if root["name"]:
            owners[posixpath.dirname(root["path"])].add((root["name"], root["version"]))
    for row in side["packages"]:
        if row["install_path"] and (row["files"] or row["workspace"]):
            owners[row["install_path"]].add((row["name"], row["version"]))
    return owners


def _annotate(location, owners):
    folder = posixpath.dirname(location["path"])
    while folder not in owners and folder:
        folder = posixpath.dirname(folder)
    identities = sorted(owners.get(folder, ()))
    location["components"] = [{"name": n, "version": v} for n, v in identities[:8]]
    return identities


def _variants(sides):
    versions = defaultdict(lambda: defaultdict(set))
    for side in sides:
        for row in side["packages"] + side["roots"]:
            if row["name"] and row["version"]:
                versions[row["name"]][side["role"]].add(row["version"])
            if row.get("installed_version"):
                versions[row.get("installed_name") or row["name"]][side["role"]].add(
                    row["installed_version"]
                )
    return {
        name: {role: sorted(values) for role, values in by_side.items()}
        for name, by_side in sorted(versions.items())
        if len(set.union(*by_side.values())) > 1
    }


def _file_matches(sides):
    if len(sides) < 3:
        return []
    index = defaultdict(list)
    for item in sides[2]["inventory"]:
        if item["bytes"] and PurePosixPath(item["path"]).suffix.lower() in regions.EXTENSIONS:
            index[item["sha256"]].append(item["path"])
    return [
        {
            "role": s["role"],
            "path": i["path"],
            "sha256": i["sha256"],
            "sources": index[i["sha256"]][:8],
            "source_count": len(index[i["sha256"]]),
        }
        for s in sides[:2]
        for i in s["inventory"]
        if i["sha256"] in index and PurePosixPath(i["path"]).suffix.lower() in regions.EXTENSIONS
    ]


def _totals(data):
    rows = data["regions"]
    before = sum(r["lines"] for r in rows)
    automatic = sum(r["lines"] for r in rows if r["eligible"])
    excluded = sum(r["lines"] for r in rows if r["excluded"])
    data["summary"] = {
        "shared": before,
        "automatic": automatic,
        "excluded": excluded,
        "remaining": before - excluded,
        "unknown": not data["upstream"],
    }


def adjust(data, event):
    """Only a reversible veto of an already eligible match is allowed."""
    if len(data["history"]) >= MAX_HISTORY:
        raise ValueError("调整次数达到上限，请重新比较。")
    row = next((r for r in data["regions"] if r["id"] == event["region"]), None)
    if not row or not row["eligible"]:
        raise ValueError("只有满足三方定位条件的区间可调整。")
    if event["action"] not in ("retain", "restore") or not event["reason"].strip():
        raise ValueError("请填写调整理由并选择有效操作。")
    excluded = event["action"] == "restore"
    if excluded == row["excluded"]:
        raise ValueError("该区间已采用此设置。")
    row["excluded"] = excluded
    data["history"].append(event)
    _totals(data)


def _preview(materials, rows):
    # Transient local response only. Keep this separate from hashed results and archives.
    result = {}
    by_file = {}
    for r in rows:
        sides = []
        for index, loc in enumerate([r["left"], r["right"], *r["sources"][:1]]):
            key = (index, loc["path"])
            if key not in by_file:
                by_file[key] = (
                    materials[index][0][loc["path"]]
                    .decode("utf-8-sig", errors="replace")
                    .replace("\r\n", "\n")
                    .replace("\r", "\n")
                    .split("\n")
                )
            sides.append(
                [
                    line[:180]
                    for line in by_file[key][loc["start"] - 1 : min(loc["end"], loc["start"] + 7)]
                ]
            )
        result[r["id"]] = sides
    return result


def analyze(snapshots, *, previews=None):
    materials = [read_snapshot(*snapshot) for snapshot in snapshots]
    sides = [
        _side(f, skip, role) for (f, skip), role in zip(materials, ("A", "B", "U"), strict=False)
    ]
    inputs = [files for files, _ in materials]
    scan = regions.analyze(inputs[0], inputs[1], inputs[2] if len(inputs) == 3 else None)
    variants = _variants(sides)
    owners = [_owners(s) for s in sides]
    conflicts = {p["name"] for side in sides for p in side["packages"] if p.get("install_conflict")}
    for row in scan["regions"]:
        names = _annotate(row["left"], owners[0]) + _annotate(row["right"], owners[1])
        for source in row["sources"]:
            names.extend(_annotate(source, owners[2]))
        row["conflicts"] = sorted(
            {name for name, _ in names if name in variants or name in conflicts}
        )
        if row["eligible"]:
            if any(
                skip or side["dependency_partial"]
                for (_, skip), side in zip(materials, sides, strict=True)
            ):
                row.update(eligible=False, reason="材料或依赖解析有缺口，保留待核")
            elif row["conflicts"]:
                row.update(eligible=False, reason="关联组件存在不同版本，保留待核")
        row["excluded"] = row["eligible"]
    result = {
        "version": VERSION,
        "algorithm": scan["version"],
        "sides": sides,
        "variants": variants,
        "regions": scan["regions"],
        "file_matches": _file_matches(sides),
        "coverage": scan["coverage"][: len(inputs)],
        "partial": scan["partial"] or any(s["partial"] for s in sides),
        "issues": scan["issues"],
        "upstream": len(inputs) == 3 and bool(scan["coverage"][2]["indexed"]),
        "history": [],
        "limit": LIMIT,
    }
    if previews is not None:
        previews.update(_preview(materials, result["regions"]))
    _totals(result)
    if len(json.dumps(result, ensure_ascii=False).encode()) > 5 * 1024 * 1024:
        raise ValueError("组件索引过大，请按模块拆分材料。")
    return result


def replay(report, snapshots, digest):
    """Replay automated results and each manual veto against its parent report hash."""
    data = analyze(snapshots)
    expected = report["attribution"]
    for event in expected["history"]:
        if event["parent"] != digest({**report, "attribution": data}):
            raise ValueError("上游调整记录的父版本不一致")
        adjust(data, event)
    if expected != data:
        raise ValueError("组件清单、许可提示或上游区间复算不一致")


def card(data):
    totals = data["summary"]
    note = "未提供可核查的上游源码，来源待查。" if totals["unknown"] else "按所给上游定位。"
    if data["partial"]:
        note += "部分材料覆盖不完整。"
    return {
        "id": "S26",
        "observation": f"共同源码 {totals['shared']} 行，上游扣除 {totals['excluded']} 行，保留待核 {totals['remaining']} 行。",
        "support": note + "详见组件清单、区间与调整记录。行数与基础词元指纹分开统计。",
        "limit": LIMIT,
    }
