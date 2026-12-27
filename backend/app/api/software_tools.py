"""Independent, local-only P1 routes. No archive writes."""

import csv
import subprocess
import threading

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from sqlalchemy.orm import Session

from ..database import get_db
from ..services import software_comparison as software
from ..services.software_github import resolve
from ..services.software_insights import sketch
from ..services.software_p1 import binary, calibration, history
from .software_comparison import check_case, require_local, snapshot

router = APIRouter(
    prefix="/software-comparisons/tools",
    tags=["software-tools"],
    dependencies=[Depends(require_local)],
)
_slots = threading.BoundedSemaphore(2)


def limited():
    if not _slots.acquire(blocking=False):
        raise HTTPException(429, "分析工具繁忙，请稍后重试。")
    try:
        yield
    finally:
        _slots.release()


@router.post("/isolated", dependencies=[Depends(limited)])
def isolated_comparison(
    left: UploadFile = File(...), right: UploadFile = File(...), mode: str = Form(...)
):
    from ..services.software_p7 import isolation

    if mode not in {"source", "native", "class"}:
        raise HTTPException(422, "请选择源码、原生文件或 Java 类。")
    items = [snapshot(left), snapshot(right)]
    if mode == "class" and any(len(d) > 524288 for _, d in items):
        raise HTTPException(413, "每份 class 限 512 KiB。")
    try:
        result = isolation.run(items, mode)
    except (RuntimeError, ValueError, OSError, subprocess.SubprocessError, RecursionError) as exc:
        raise HTTPException(503, "隔离分析不可用或资源超限。已停止，未回退到本机解析。") from exc
    if result.get("invalid"):
        raise HTTPException(422, "隔离解析未通过，请检查文件格式和平台。")
    result["sha256"] = software.report_digest(result)
    return result


@router.post("/binary", dependencies=[Depends(limited)])
def binary_comparison(
    left: UploadFile = File(...),
    right: UploadFile = File(...),
    source: UploadFile | None = File(None),
    metadata: bool = Form(False),
    decompile: bool = Form(False),
):
    try:
        items = [snapshot(left), snapshot(right)]
        if any(name.lower().endswith(".class") for name, data in items):
            if source or not all(name.lower().endswith(".class") for name, data in items):
                raise ValueError("Java 反编译比较需要两份 .class 文件，请清空关联源码。")
            from ..services.software_p7 import bytecode

            try:
                report, snapshots = bytecode.compare(items)
            except (RuntimeError, OSError) as error:
                raise HTTPException(503, "请检查 Java 和 CFR 0.152 的安装及文件摘要。") from error
            report["sha256"] = software.report_digest(report)
            return {
                "bytecode": report,
                "preview": software.preview(
                    snapshots, report["expression"]["pairs"] + report["pairs"]
                ),
            }
        result = binary.compare(*items)
        if decompile:
            from ..services.software_p7 import native

            result["native"] = (
                native.compare(items)
                if result["compatible"]
                else {"error": "请选择相同格式和架构的两个发布文件。"}
            )
        if metadata or source:
            from ..services.software_p7.binary import compare

            result["metadata"] = compare(items + ([snapshot(source)] if source else []))
    except ValueError as error:
        raise HTTPException(422, str(error)) from error
    result["sha256"] = software.report_digest(result)
    return result


@router.post("/history", dependencies=[Depends(limited)])
def history_search(
    case_ids: list[int] = Form(...),
    left: UploadFile | None = File(None),
    left_url: str | None = Form(None, max_length=400),
    db: Session = Depends(get_db),
):
    if not 1 <= len(case_ids) <= 50 or len(set(case_ids)) != len(case_ids):
        raise HTTPException(422, "请选择 1 至 50 个不同案件。")
    for case in case_ids:
        check_case(db, case)
    if not history.lock.acquire(blocking=False):
        raise HTTPException(429, "历史索引正在使用中。")
    try:
        material, origin = resolve([(left, left_url)], snapshot)[0]
        query = software.analyze(material)
        result = history.search(db, case_ids, query["sha256"], sketch(query))
        return dict(**result, origin=origin, query_sha256=query["sha256"], case_ids=case_ids)
    except ValueError as error:
        raise HTTPException(422, str(error)) from error
    except (subprocess.TimeoutExpired, RuntimeError, OSError) as error:
        raise HTTPException(503, "历史检索未完成，请检查分析引擎。") from error
    finally:
        history.lock.release()


@router.post("/calibration", dependencies=[Depends(limited)])
def calibration_report(samples: UploadFile = File(...)):
    try:
        return calibration.calibrate(samples.file.read(1024 * 1024 + 1))
    except (UnicodeError, csv.Error, OverflowError, ValueError) as error:
        message = (
            str(error)
            if type(error) is ValueError
            and not str(error).isascii()
            and not str(error).startswith("could not")
            else "请检查 UTF-8 CSV 格式及分数。"
        )
        raise HTTPException(422, message) from error


@router.post("/verification-kit", dependencies=[Depends(limited)])
def verification_kit(report: dict):
    from ..services.software_p2.bundle import package

    try:
        return package(report)
    except (ValueError, RecursionError) as error:
        raise HTTPException(422, "报告摘要不一致或格式错误。") from error


@router.post("/benchmark")
def software_benchmark(model: bool = Form(False), professional: bool = Form(False)):
    from ..services import software_p6

    if not software_p6.lock.acquire(blocking=False):
        raise HTTPException(429, "评测正在运行，请稍后再试。")
    try:
        return software_p6.benchmark(model, professional)
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        raise HTTPException(503, "评测未完成，请检查本地解析依赖及运行资源。") from exc
    finally:
        software_p6.lock.release()
