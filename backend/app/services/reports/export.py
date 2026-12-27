"""导出法律意见书：取人工复核后的文本，生成可下载的 Word 文件。"""

from __future__ import annotations

import re

from fastapi import HTTPException
from sqlalchemy.orm import Session

from ... import models
from ..decision_traces import reviewed_output_content
from ..lookup import require_case
from ..report_docx import render_legal_opinion_docx


def export_report_docx(db: Session, output_id: int) -> tuple[str, bytes]:
    """返回下载文件名和文件内容；案件标题里不能用作文件名的字符换成短横线。"""
    output = db.query(models.AIOutput).filter(models.AIOutput.id == output_id).first()
    if not output:
        raise HTTPException(status_code=404, detail="未找到法律意见书")
    if output.output_type != "legal_report":
        raise HTTPException(status_code=400, detail="仅法律意见书支持 Word 导出")

    case = require_case(db, output.case_id)
    content = reviewed_output_content(db, output)
    document = render_legal_opinion_docx(
        case_title=case.title,
        content=content,
        report_version=output.report_version or output.version,
    )
    safe_title = re.sub(r'[\\/:*?"<>|]+', "-", case.title).strip() or "案件"
    return f"{safe_title}-法律意见书.docx", document
