"""Offline backup and relocation of a local Windows LexFlow workspace.

This module never imports the application or reads its configured DATABASE_URL.
All operations are against explicit paths, and only a fresh directory is published.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import sqlite3
import sys
import tempfile
from contextlib import ExitStack, closing, contextmanager
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy.engine import URL

ROOT = Path(__file__).resolve().parents[1]
FORMAT = "lexflow-workspace-v1"
NAMESPACE = re.compile("[a-f0-9]{64}")
INDEX = re.compile(r"[a-f0-9]{32}\.sqlite3")
STATE = ".local-vision"
MAIN = "lexflow.db"


def require(condition, message):
    if not condition:
        raise ValueError(message)


def namespace(database: Path) -> str:
    """Match repository_index.catalog.root for local sqlite:/// URLs."""
    path = os.path.normcase(str(database.resolve()))
    url = URL.create("sqlite", database=path).render_as_string(hide_password=True)
    return hashlib.sha256(url.encode()).hexdigest()


def clean(path: Path) -> Path:
    path = Path(os.path.abspath(path.expanduser()))
    for item in [*reversed(path.parents), path]:
        require(not item.is_symlink() and not item.is_junction(), f"不能使用链接或联接目录 {item}")
    return path


def fresh(path):
    require(not os.path.lexists(clean(path)), f"目标已存在，不会覆盖或合并 {path}")


def locations(workspace, index_root):
    workspace = clean(workspace)
    configured = os.getenv("LEXFLOW_REPOSITORY_ROOT", "").strip()
    if index_root is None and configured:
        index_root = Path(configured).expanduser()
        require(index_root.is_absolute(), "请用 --index-root 指定绝对路径")
    root = clean(index_root or workspace / "backend/data/repository-index")
    state = clean(workspace / STATE)
    require(
        not state.is_relative_to(root) and not root.is_relative_to(state),
        "索引与工作区数据目录不能重叠",
    )
    return state, root


def listing(path):
    if not path.exists():
        return []
    require(path.is_dir(), f"应为目录 {path}")
    items = sorted(path.iterdir())
    for item in items:
        require(not item.is_symlink() and not item.is_junction(), f"未跟随链接 {item}")
        require(item.is_file() or item.is_dir(), f"非普通文件 {item}")
    return items


def walk(folder):
    for child in listing(folder):
        if child.is_dir():
            yield from walk(child)
        else:
            yield child


def checksum(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def fingerprint(path):
    info = path.stat()
    return (info.st_ino, info.st_size, info.st_mtime_ns)


def copy_file(src, dst):
    dst.parent.mkdir(parents=True, exist_ok=True)
    with src.open("rb") as reader, dst.open("xb") as writer:
        shutil.copyfileobj(reader, writer, 1024 * 1024)


@contextmanager
def database(path: Path):
    """A cold read leaves no sidecars in the workspace, even for WAL databases."""
    require(clean(path).is_file(), f"缺少 SQLite 主文件 {path}")
    journal = clean(Path(str(path) + "-journal"))
    require(
        not journal.exists() or not journal.stat().st_size,
        f"存在未清理事务，请先启动再正常停止工作台 {path.name}",
    )
    wal = clean(Path(str(path) + "-wal"))
    with ExitStack() as stack:
        if wal.exists() and wal.stat().st_size:
            # Rebuild the transient SHM file beside a private copy, never beside the original.
            source = Path(stack.enter_context(tempfile.TemporaryDirectory())) / path.name
            copy_file(path, source)
            copy_file(wal, Path(str(source) + "-wal"))
            uri = source.as_uri() + "?mode=rw"
        else:
            uri = path.as_uri() + "?mode=ro&immutable=1"
        db = stack.enter_context(closing(sqlite3.connect(uri, uri=True, timeout=2)))
        db.execute("PRAGMA trusted_schema=OFF")
        db.execute("PRAGMA query_only=ON")
        require(
            db.execute("PRAGMA integrity_check").fetchone() == ("ok",),
            f"数据库完整性检查失败 {path.name}",
        )
        require(
            db.execute("PRAGMA foreign_key_check").fetchone() is None, f"数据库关联缺失 {path.name}"
        )
        yield db


def has_sources(db, table="repository_match_sources"):
    return db.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)
    ).fetchone()


def snapshot(src, dest, strip=False):
    dest.parent.mkdir(parents=True, exist_ok=True)
    fresh(dest)
    with database(src) as db, tempfile.TemporaryDirectory() as tmp:
        # The copy containing the original BLOBs never touches the default backup directory.
        target = Path(tmp) / MAIN if strip else dest
        with closing(sqlite3.connect(target)) as out:
            db.backup(out)
            if strip:
                out.execute("PRAGMA trusted_schema=OFF")
                out.execute("PRAGMA secure_delete=ON")
                if has_sources(out):
                    out.execute("DELETE FROM repository_match_sources")
                if has_sources(out, "repository_history_sources"):
                    out.execute("DELETE FROM repository_history_sources")
                out.commit()
                # Rebuild the file to discard deleted rows and freelist pages.
                out.execute("VACUUM INTO ?", (str(dest),))


def indexes(folder):
    result = {}
    for child in listing(folder):
        require(
            child.is_dir() and re.fullmatch("[1-9][0-9]*", child.name),
            f"索引案件目录异常 {child.name}",
        )
        for file in listing(child):
            require(file.is_file(), f"索引目录层级异常 {file.name}")
            if INDEX.fullmatch(file.name):
                result[file.relative_to(folder).as_posix()] = file
            elif re.fullmatch(r"[a-f0-9]{32}\.lock", file.name):
                continue
            elif re.fullmatch(r"[a-f0-9]{32}\.sqlite3-(wal|shm|journal)", file.name):
                require(
                    file.with_name(file.name.rsplit("-", 1)[0]).is_file(),
                    f"缺少索引主文件 {file.name}",
                )
            else:
                raise ValueError(f"发现未识别的索引文件或残留，请核对 {file.name}")
    return result


def guard(state, folder):
    require(not os.path.lexists(state / "processes.json"), "请先运行「停止本地工作台.cmd」再备份")
    main = clean(state / MAIN)
    require(main.is_file(), f"没有找到工作台主库 {main}")
    dbs = [main, *indexes(folder).values()]
    paths = [*dbs, *walk(clean(state / "uploads"))]
    for path in dbs:
        paths.extend(
            f for kind in ("-wal", "-journal") if (f := clean(Path(str(path) + kind))).exists()
        )
    return {path: fingerprint(path) for path in paths}


def inspect_index(path):
    with database(path) as db:
        jobs = db.execute("SELECT state FROM job").fetchall()
        require(len(jobs) == 1, f"索引任务信息无效 {path.name}")
        count = 0
        sql = """SELECT f.side,f.size,f.digest,o.data,b.side FROM files f
                 LEFT JOIN objects o ON o.cache_key=f.cache_key
                 LEFT JOIN batches b ON b.side=f.side AND b.batch=f.batch"""
        for side, size, digest, data, batch in db.execute(sql):
            require(
                side in ("A", "B", "U")
                and batch
                and isinstance(data, bytes)
                and len(data) == size
                and hashlib.sha256(data).hexdigest() == digest,
                f"索引批次、原件或摘要不匹配 {path.name}",
            )
            count += 1
        return count


def content_hash(value):
    text = json.dumps(
        value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False
    )
    return hashlib.sha256(text.encode()).hexdigest()


def inspect_sources(db, case_ids, issues, bindings):
    if not has_sources(db):
        return 0, []
    sql = """SELECT s.artifact_id,s.side,s.digest,s.data,a.case_id,a.payload
             FROM repository_match_sources s LEFT JOIN evidence_artifacts a ON a.id=s.artifact_id"""
    seen = {}
    for artifact, side, digest, data, case, payload in db.execute(sql):
        match = json.loads(payload or "{}").get("repository_match", {})
        reference = match.get("left" if side == "A" else "right", {}).get("digest")
        sides = seen.setdefault(artifact, set())
        if (
            side in sides
            or reference != digest
            or case not in case_ids
            or side not in ("A", "B")
            or not isinstance(data, bytes)
            or hashlib.sha256(data).hexdigest() != digest
        ):
            issues.append(f"证据 {artifact} 的采纳原件或所属案件异常")
        sides.add(side)
    for artifact, sides in seen.items():
        if sides != {"A", "B"}:
            issues.append(f"证据 {artifact} 缺少 A 或 B 原件")
    pending = []
    for artifact, case, payload, result_hash, source_hash in db.execute(
        "SELECT id,case_id,payload,derived_sha256,source_sha256 FROM evidence_artifacts WHERE engine='repository-match-v1' ORDER BY id"
    ):
        match = json.loads(payload)["repository_match"]
        index_id = match["index_id"]
        owner = bindings.get(index_id)
        if (
            case not in case_ids
            or case != match["case_id"]
            or (owner is not None and owner != case)
            or content_hash(match) != result_hash
            or match["left"]["digest"] != source_hash
        ):
            issues.append(f"证据 {artifact} 的索引、案件编号或报告摘要不匹配")
        if match["retained"] and artifact not in seen:
            pending.append({"case_id": case, "artifact_id": artifact})
    return len(seen), pending


def inspect_history(db, cases, issues, bindings, pending):
    """Check opt-in originals by artifact, never deduplicate across cases.

    No history inventory keys on pre-0022 databases, so their original v1
    manifests still verify without migration. Missing *all* files is expected
    after a source-free restore. Any partial or unexpected set is corruption.
    """
    if not has_sources(db, "repository_history_sources"):
        if (
            has_sources(db, "alembic_version")
            and db.execute(
                "SELECT 1 FROM alembic_version WHERE CAST(substr(version_num, 1, 4) AS INTEGER)>=22"
            ).fetchone()
        ):
            issues.append("主库缺少演变原件表")
        if db.execute(
            "SELECT 1 FROM evidence_artifacts WHERE engine='repository-history-v1' LIMIT 1"
        ).fetchone():
            issues.append("发现无原件表的演变记录，请核对数据库版本")
        return {}
    actual = {}
    for artifact, key, data in db.execute(
        "SELECT artifact_id,digest,data FROM repository_history_sources"
    ):
        files = actual.setdefault(artifact, set())
        if key in files or not isinstance(data, bytes) or hashlib.sha256(data).hexdigest() != key:
            issues.append(f"演变证据 {artifact} 原件重复或 SHA-256 不符")
        files.add(key)
    count = sum(map(len, actual.values()))
    for artifact, case, payload, result_hash, source_hash, deleted, policy in db.execute(
        """SELECT id,case_id,payload,derived_sha256,source_sha256,deleted_at,storage_policy
           FROM evidence_artifacts WHERE engine='repository-history-v1' ORDER BY id"""
    ):
        files = actual.pop(artifact, set())
        if deleted:
            if files:
                issues.append(f"已删除的演变证据 {artifact} 仍保留源码")
            continue
        try:
            report = json.loads(payload)["repository_history"]
            index_id = report["index_id"]
            sources = report["sources"]
            expected = {row["digest"] for row in sources}
            valid = (
                case in cases
                and type(report["case_id"]) is int
                and report["case_id"] == case
                and re.fullmatch("[0-9a-f]{32}", index_id)
                and bindings.get(index_id, case) == case
                and type(report["revision"]) is int
                and report["revision"] >= 0
                and type(report["retained"]) is bool
                and policy == ("local_case_store" if report["retained"] else "external_reference")
                and content_hash(report) == result_hash
                and report["anchor"]["digest"] == source_hash
                and source_hash in expected
                and (
                    "hits" not in report
                    or expected == {source_hash, *(hit["digest"] for hit in report["hits"])}
                )
                and isinstance(sources, list)
                and all(NAMESPACE.fullmatch(key) for key in expected)
                and all(isinstance(row["path"], str) and row["path"] for row in sources)
            )
        except (ValueError, KeyError, TypeError, RecursionError):
            valid = False
        if not valid:
            issues.append(f"演变证据 {artifact} 的案件、索引、原件清单或报告摘要不匹配")
        elif report["retained"] and not files:
            pending.append(
                {"case_id": case, "artifact_id": artifact, "history_files": len(expected)}
            )
        elif files != (expected if report["retained"] else set()):
            issues.append(f"演变证据 {artifact} 的留存选择、原件数量或文件摘要不一致")
    if actual:
        issues.append("演变原件未关联到相应的演变证据")
    return {"history_sources": count}


def forensic_files(uploads, files, issues):
    runs = {}
    for folder in listing(uploads / "forensics"):
        if not folder.is_dir():
            continue
        require(not (folder / "handoff").exists(), "检测区有未结束的手机移交，请先结束移交再备份")
        try:
            envelope = json.loads((folder / "result.json").read_text("utf-8"))
            result = envelope["result"]
            digest = content_hash(result)
            source = files.get(f"forensics/{folder.name}/original.media")
            if (
                digest != envelope["result_sha256"]
                or result["id"] != folder.name
                or not source
                or source["sha256"] != result["source_sha256"]
            ):
                raise ValueError
            runs[folder.name] = (digest, source["sha256"])
        except (OSError, ValueError, TypeError, KeyError):
            issues.append(f"检测 {folder.name} 缺少原件、结果或摘要不符合")
    return runs


def audit(state, folder):
    issues = []
    uploads = clean(state / "uploads")
    files = {
        f.relative_to(uploads).as_posix(): {"bytes": f.stat().st_size, "sha256": checksum(f)}
        for f in walk(uploads)
    }
    runs = forensic_files(uploads, files, issues)
    main = state / MAIN
    group = indexes(folder)
    bindings_by_id = {file.stem: int(file.parent.name) for file in group.values()}
    require(len(bindings_by_id) == len(group), "同一索引编号不能绑定多个案件")
    with database(main) as db:
        cases = {row[0] for row in db.execute("SELECT id FROM cases")}
        require(all(type(i) is int and i > 0 for i in cases), "案件编号不符合本机工作区格式")
        external = 0
        for doc, case, provider, key, digest, size, status in db.execute(
            "SELECT id,case_id,storage_provider,storage_key,checksum,file_size,processing_status FROM documents"
        ):
            label = f"案件 {case} 材料 {doc}"
            require(case in cases, f"{label} 未找到所属案件")
            if provider != "local" or (status == "upload_failed" and not key):
                if provider not in ("inline_text", "case_raw_facts"):
                    external += 1
                continue
            if not key or key not in files:
                issues.append(f"{label} 缺少附件 {key or '未记录路径'}")
            elif not key.startswith(f"cases/{case}/documents/{doc}/"):
                issues.append(f"{label} 附件目录与案件或材料编号不一致")
            elif digest != files[key]["sha256"] or (
                size is not None and size != files[key]["bytes"]
            ):
                issues.append(f"{label} 附件长度或 SHA-256 不符")
        sources, pending = inspect_sources(db, cases, issues, bindings_by_id)
        history = inspect_history(db, cases, issues, bindings_by_id, pending)
        for artifact, case, source, payload in db.execute(
            "SELECT id,case_id,source_sha256,payload FROM evidence_artifacts WHERE created_by='local-forensics'"
        ):
            info = json.loads(payload)
            if case not in cases or runs.get(info["run_id"]) != (info["result_sha256"], source):
                issues.append(f"案件 {case} 检测证据 {artifact} 缺少对应原件或结果")
    bindings = []
    for relative, path in group.items():
        case = int(path.parent.name)
        require(case in cases, f"索引 {path.name} 所属案件 {case} 不在主库")
        bindings.append(
            {
                "file": relative,
                "case_id": case,
                "source_files": inspect_index(path),
                "bytes": path.stat().st_size,
                "sha256": checksum(path),
            }
        )
    return {
        "cases": sorted(cases),
        "main_sha256": checksum(main),
        "uploads": files,
        "indexes": bindings,
        "source_pairs": sources,
        **history,
        "needs_originals": pending,
        "external_or_legacy": external,
        "missing": issues,
    }


def complete(report):
    require(not report["missing"], "材料检查未通过\n" + "\n".join(report["missing"]))


def source_folder(state, root, selected=None):
    expected = namespace(state / MAIN)
    if selected is not None:
        require(NAMESPACE.fullmatch(selected), "请输入完整的 64 位旧目录名")
        require(clean(root / selected).is_dir(), "指定的旧索引目录不存在")
    return clean(root / (selected or expected))


def check(workspace, index_root=None, selected=None):
    state, root = locations(workspace, index_root)
    folder = source_folder(state, root, selected)
    others = [
        p.name
        for p in listing(root)
        if p.name != folder.name
        and NAMESPACE.fullmatch(p.name)
        and p.is_dir()
        and next(p.glob("*/*.sqlite3"), None)
    ]
    before = guard(state, folder)
    result = audit(state, folder)
    require(before == guard(state, folder), "自检期间材料已变动，请停机重试")
    return {**result, "namespace": folder.name, "other_namespaces": others}


def disjoint(package, state, root):
    for location in (state, root):
        require(
            not location.is_relative_to(package) and not package.is_relative_to(location),
            "备份与工作台数据、索引目录必须分开",
        )


def publish(src, dest):
    fresh(dest)
    src.rename(dest)


def backup(workspace, destination, include_source=False, index_root=None, selected=None):
    state, root = locations(workspace, index_root)
    require(include_source or not selected, "关联旧索引需要 --include-source")
    folder = source_folder(state, root, selected)
    destination = clean(destination)
    disjoint(destination, state, root)
    fresh(destination)
    require(destination.parent.is_dir(), "请先选择已有的备份父目录")
    before = guard(state, folder)
    group = indexes(folder)
    if (
        include_source
        and not group
        and any(
            NAMESPACE.fullmatch(p.name) and p.is_dir() and next(p.glob("*/*.sqlite3"), None)
            for p in listing(root)
        )
    ):
        raise ValueError(
            "当前路径未找到索引，但存在其他路径的索引。请先运行 check，确认后指定 --source-namespace"
        )
    with tempfile.TemporaryDirectory(dir=destination.parent, prefix=".lexflow-") as tmp:
        package = Path(tmp) / "snapshot"
        data = package / "data"
        snapshot(state / MAIN, data / MAIN, strip=not include_source)
        for path in walk(state / "uploads"):
            copy_file(path, data / path.relative_to(state))
        if include_source:
            for relative, path in group.items():
                snapshot(path, package / "indexes" / relative)
        require(before == guard(state, folder), "备份期间工作区发生变化，已放弃本次备份")
        report = audit(data, package / "indexes")
        complete(report)
        manifest = {
            "format": FORMAT,
            "created": datetime.now(UTC).isoformat(),
            "include_source": include_source,
            "namespace": folder.name,
            "inventory": report,
        }
        (package / "manifest.json").write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        publish(package, destination)
    return report


def verify(package):
    package = clean(package)
    files = {p.relative_to(package).as_posix() for p in walk(package)}
    require("manifest.json" in files, "找不到备份清单 manifest.json")
    manifest = json.loads((package / "manifest.json").read_text("utf-8"))
    require(
        manifest["format"] == FORMAT
        and NAMESPACE.fullmatch(manifest["namespace"])
        and type(manifest["include_source"]) is bool,
        "清单格式或索引目录标识异常",
    )
    inventory = manifest["inventory"]
    expected = {"manifest.json", "data/" + MAIN}
    expected.update("data/uploads/" + name for name in inventory["uploads"])
    expected.update("indexes/" + item["file"] for item in inventory["indexes"])
    require(files == expected, "备份目录出现缺失或额外文件\n" + "\n".join(sorted(files ^ expected)))
    current = audit(package / "data", package / "indexes")
    complete(current)
    require(current == inventory, "清单校验失败，请核对主库、案件编号、附件、索引路径和 SHA-256")
    require(
        manifest["include_source"]
        or not (current["source_pairs"] or current.get("history_sources") or current["indexes"]),
        "清单标注不含源码，但发现采纳原件或索引",
    )
    return manifest


def restore(workspace, package, rebind=False, index_root=None):
    package = clean(package)
    state, root = locations(workspace, index_root)
    disjoint(package, state, root)
    fresh(state)
    target = clean(root / namespace(state / MAIN))
    fresh(target)
    manifest = verify(package)
    report = manifest["inventory"]
    if report["indexes"] and not rebind:
        raise ValueError(
            f"需要 --rebind 明确关联到新工作台\n原目录 {manifest['namespace']}\n新目录 {target}"
        )
    state.parent.mkdir(parents=True, exist_ok=True)
    with ExitStack() as stack:
        stage = Path(stack.enter_context(tempfile.TemporaryDirectory(dir=state.parent))) / "data"
        for file in walk(package / "data"):
            copy_file(file, stage / file.relative_to(package / "data"))
        (stage / "uploads").mkdir(exist_ok=True)
        staged_indexes = stage.parent / "empty"
        if report["indexes"]:
            root.mkdir(parents=True, exist_ok=True)
            staged_indexes = (
                Path(stack.enter_context(tempfile.TemporaryDirectory(dir=root))) / "indexes"
            )
            for name, file in indexes(package / "indexes").items():
                copy_file(file, staged_indexes / name)
        require(audit(stage, staged_indexes) == report, "拟还原数据与清单不一致，未启用")
        if report["indexes"]:
            publish(staged_indexes, target)
        try:
            publish(stage, state)
        except BaseException:
            if report["indexes"]:
                publish(target, staged_indexes)
            raise
    return report


def summary(report):
    print(
        f"案件 {len(report['cases'])} 件，附件及检测文件 {len(report['uploads'])} 份，"
        f"全仓索引 {len(report['indexes'])} 个，采纳原件 {report['source_pairs']} 对，"
        f"演变原件 {report.get('history_sources', 0)} 份。"
    )
    if report["external_or_legacy"]:
        print(
            f"注意，有 {report['external_or_legacy']} 份旧版、上传失败或非本地材料，无法保证原件可用。"
        )
    for pending in report["needs_originals"]:
        if "history_files" in pending:
            print(
                f"案件 {pending['case_id']} 演变证据 {pending['artifact_id']} 缺少 "
                f"{pending['history_files']} 份原件，需补交相同摘要的文件后再引用。"
            )
            continue
        print(
            f"案件 {pending['case_id']} 证据 {pending['artifact_id']} 缺少已留存的采纳原件，需补交相同摘要的原件后再引用。"
        )
    if "namespace" in report:
        print("本次检查的索引目录", report["namespace"])
    for location in report.get("other_namespaces", []):
        print("发现其他数据库或旧路径的索引，未自动关联", location)
    for item in report["indexes"]:
        print(f"案件 {item['case_id']} · {item['file']} · {item['source_files']} 份源码")
    complete(report)


def command(args):
    parser = argparse.ArgumentParser(description="LexFlow 本机工作台备份与迁移，操作前请先停机")
    sub = parser.add_subparsers(dest="action", required=True)
    for action, title in (
        ("check", "自检"),
        ("backup", "备份"),
        ("verify", "核对备份"),
        ("restore", "还原到新目录"),
    ):
        cmd = sub.add_parser(action, help=title)
        if action != "verify":
            cmd.add_argument(
                "--workspace",
                type=Path,
                required=action == "restore",
                default=ROOT,
                help="工作台根目录",
            )
            cmd.add_argument("--index-root", type=Path, help="自定义索引根目录")
        if action in ("backup", "check"):
            cmd.add_argument("--source-namespace", help="已确认来源的旧索引目录名")
        if action == "check":
            cmd.add_argument("--report", type=Path, help="另存自检和缺失材料清单到新 JSON 文件")
        if action == "backup":
            cmd.add_argument(
                "--include-source", action="store_true", help="包含全仓索引及采纳源码原件"
            )
            cmd.add_argument("--to", type=Path, required=True, help="新备份目录")
        if action in ("verify", "restore"):
            cmd.add_argument("--from", dest="package", type=Path, required=True, help="备份目录")
        if action == "restore":
            cmd.add_argument("--rebind", action="store_true", help="同意按原案件编号重绑定到新位置")
    options = parser.parse_args(args)
    if options.action == "check":
        report = check(options.workspace, options.index_root, options.source_namespace)
        if options.report:
            path = clean(options.report)
            require(path.suffix.lower() == ".json", "自检清单请选择新 JSON 文件")
            disjoint(path, *locations(options.workspace, options.index_root))
            fresh(path)
            with path.open("x", encoding="utf-8") as out:
                json.dump(report, out, ensure_ascii=False, indent=2)
            print("已另存自检清单", path)
        summary(report)
        print("自检结束。旧索引需按说明手动指定。")
    elif options.action == "backup":
        summary(
            backup(
                options.workspace,
                options.to,
                options.include_source,
                options.index_root,
                options.source_namespace,
            )
        )
        print("备份已写入", options.to.absolute())
        if not options.include_source:
            print("未包含全仓索引和采纳源码原件。附件、文书与案件数据仍在备份内。")
    elif options.action == "verify":
        result = verify(options.package)
        summary(result["inventory"])
        label = (
            "已核对备份清单，仍有待补交原件。"
            if result["inventory"]["needs_originals"]
            else "校验通过。"
        )
        print(label, "原索引目录", result["namespace"])
    else:
        summary(restore(options.workspace, options.package, options.rebind, options.index_root))
        print("已还原至", options.workspace.absolute(), "请在新位置核对案件与原件。")


def menu():
    print("请先停止本地工作台。备份含私人案件、文书和材料，请存放在受保护的目录。")
    print("1 自检   2 备份   3 校验备份   4 恢复到新工作台")
    choice = input("选择编号，回车退出 > ").strip()
    if not choice:
        return

    def prompt(label):
        path = input(label + " > ").strip().strip('"')
        require(path, "路径不能为空")
        return path

    if choice == "1":
        return command(["check"])
    if choice == "2":
        args = ["backup", "--to", prompt("新的备份目录完整路径")]
        if input("包含全仓索引和采纳源码原件？输入 YES 表示同意，回车跳过 > ").strip() == "YES":
            args.append("--include-source")
        return command(args)
    require(choice in ("3", "4"), "请输入 1 至 4")
    source = prompt("已有备份目录")
    command(["verify", "--from", source])
    if choice == "4":
        workspace = prompt("未启动过的新工作台根目录")
        target = Path(workspace) / STATE / MAIN
        print("拟写入", target.absolute(), "新索引目录名", namespace(target))
        require(input("确认恢复并按原案件编号重绑定索引？请输入 YES > ").strip() == "YES", "已取消")
        command(["restore", "--from", source, "--workspace", workspace, "--rebind"])


if __name__ == "__main__":
    try:
        command(sys.argv[1:]) if len(sys.argv) > 1 else menu()
    except (OSError, ValueError, KeyError, TypeError, sqlite3.Error, EOFError) as exc:
        print(f"操作未完成。{exc}", file=sys.stderr)
        sys.exit(1)
