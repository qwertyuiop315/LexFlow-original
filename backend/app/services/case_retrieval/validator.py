from __future__ import annotations

from .schemas import NormalizedCaseRecord


def validate_record(record: NormalizedCaseRecord) -> tuple[str, list[str]]:
    messages: list[str] = []
    if not record.provider_record_id:
        messages.append("Provider record id 缺失。")
    if not record.case_name:
        messages.append("案例名称缺失。")
    if not record.court_name:
        messages.append("法院名称缺失。")
    if not record.case_number:
        messages.append("案号缺失。")
    if not record.judgment_date:
        messages.append("裁判日期缺失。")
    if not record.source_excerpt and not record.provider_summary:
        messages.append("案例内容缺失。")
    if messages:
        return "VALID_WITH_WARNING", messages
    return "VALID", []
