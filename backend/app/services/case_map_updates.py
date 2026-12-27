from __future__ import annotations

import os
import threading
import time
from datetime import UTC, datetime
from typing import Any

import httpx

from .flagship_catalog import get_ai_case_map

REGION_GROUPS = {
    "CN": {"CN"},
    "US": {"US"},
    "EUROPE": {"UK", "DE", "EU"},
}
ALLOWED_KINDS = {"regulatory", "procedure", "analysis", "holding", "evidence"}


def utc_iso() -> str:
    return datetime.now(UTC).isoformat().replace("+00:00", "Z")


def update_cursor(item: dict[str, Any]) -> str:
    return f"{item['date']}|{item['id']}"


def configured_feed_urls(environment: dict[str, str] | None = None) -> list[str]:
    values = environment if environment is not None else os.environ
    raw = values.get("AI_CASE_MAP_UPDATE_FEEDS", "")
    return [item.strip() for item in raw.replace("\n", ",").split(",") if item.strip()]


def normalize_update(item: Any, known_case_ids: set[str]) -> dict[str, Any] | None:
    if not isinstance(item, dict):
        return None
    required = ("id", "case_id", "date", "kind", "title", "detail")
    if any(not isinstance(item.get(key), str) or not item[key].strip() for key in required):
        return None
    if item["case_id"] not in known_case_ids or item["kind"] not in ALLOWED_KINDS:
        return None
    try:
        datetime.strptime(item["date"], "%Y-%m-%d")
    except ValueError:
        return None
    return {
        "id": item["id"].strip(),
        "case_id": item["case_id"],
        "date": item["date"],
        "kind": item["kind"],
        "title": item["title"].strip(),
        "detail": item["detail"].strip(),
        "verified": bool(item.get("verified", False)),
        "source": str(item.get("source") or "external_feed"),
        "source_url": str(item.get("source_url") or ""),
    }


class CaseMapUpdateAggregator:
    """Cursor-based update aggregation with a bounded external-feed cache."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._external_updates: list[dict[str, Any]] = []
        self._source_status: list[dict[str, Any]] = []
        self._last_checked_at = ""
        self._last_refresh_monotonic = 0.0

    def _refresh_external(self, *, force: bool = False) -> None:
        ttl_seconds = max(15, int(os.getenv("AI_CASE_MAP_UPDATE_TTL_SECONDS", "60")))
        if not force and time.monotonic() - self._last_refresh_monotonic < ttl_seconds:
            return
        if not self._lock.acquire(blocking=False):
            return
        try:
            if not force and time.monotonic() - self._last_refresh_monotonic < ttl_seconds:
                return
            catalog = get_ai_case_map()
            known_case_ids = {item["id"] for item in catalog["cases"]}
            feed_urls = configured_feed_urls()
            updates: list[dict[str, Any]] = []
            statuses: list[dict[str, Any]] = []
            for index, url in enumerate(feed_urls):
                started = time.perf_counter()
                try:
                    response = httpx.get(
                        url,
                        timeout=float(os.getenv("AI_CASE_MAP_UPDATE_TIMEOUT_SECONDS", "6")),
                        follow_redirects=True,
                        headers={"Accept": "application/json", "User-Agent": "LexFlow-CaseMap/1.0"},
                    )
                    response.raise_for_status()
                    payload = response.json()
                    raw_items = payload.get("updates", []) if isinstance(payload, dict) else payload
                    if not isinstance(raw_items, list):
                        raise ValueError("feed payload must be a list or contain an updates list")
                    normalized = [
                        item
                        for raw in raw_items
                        if (item := normalize_update(raw, known_case_ids)) is not None
                    ]
                    updates.extend(normalized)
                    statuses.append(
                        {
                            "code": f"feed_{index + 1}",
                            "url": url,
                            "status": "online",
                            "item_count": len(normalized),
                            "latency_ms": round((time.perf_counter() - started) * 1000),
                            "message": "结构化更新源同步成功",
                        }
                    )
                except (httpx.HTTPError, ValueError, TypeError) as exc:
                    statuses.append(
                        {
                            "code": f"feed_{index + 1}",
                            "url": url,
                            "status": "degraded",
                            "item_count": 0,
                            "latency_ms": round((time.perf_counter() - started) * 1000),
                            "message": f"更新源暂不可用：{type(exc).__name__}",
                        }
                    )
            self._external_updates = updates
            self._source_status = statuses
            self._last_checked_at = utc_iso()
            self._last_refresh_monotonic = time.monotonic()
        finally:
            self._lock.release()

    def read(
        self,
        *,
        region: str | None = None,
        after: str | None = None,
        force_refresh: bool = False,
    ) -> dict[str, Any]:
        normalized_region = (region or "").strip().upper()
        if normalized_region and normalized_region not in REGION_GROUPS:
            raise ValueError("region must be CN, US, or EUROPE")
        self._refresh_external(force=force_refresh)

        catalog = get_ai_case_map()
        cases_by_id = {item["id"]: item for item in catalog["cases"]}
        local_updates = [
            {
                **item,
                "source": "lexflow_verified_catalog"
                if item["verified"]
                else "lexflow_research_catalog",
                "source_url": item.get("source_url", ""),
            }
            for item in catalog["updates"]
        ]
        merged: dict[str, dict[str, Any]] = {item["id"]: item for item in local_updates}
        for item in self._external_updates:
            merged[item["id"]] = item
        items = sorted(merged.values(), key=update_cursor)
        if normalized_region:
            accepted = REGION_GROUPS[normalized_region]
            items = [
                item
                for item in items
                if cases_by_id.get(item["case_id"], {}).get("region") in accepted
            ]
        cursor = update_cursor(items[-1]) if items else (after or "")
        if after:
            items = [item for item in items if update_cursor(item) > after]

        feed_urls = configured_feed_urls()
        source_status = [
            {
                "code": "verified_catalog",
                "url": "",
                "status": "online",
                "item_count": len(local_updates),
                "latency_ms": 0,
                "message": "本地已核研究目录",
            },
            *self._source_status,
        ]
        if not feed_urls:
            source_status.append(
                {
                    "code": "external_feeds",
                    "url": "",
                    "status": "unconfigured",
                    "item_count": 0,
                    "latency_ms": 0,
                    "message": "可通过 AI_CASE_MAP_UPDATE_FEEDS 接入结构化实时源",
                }
            )
        return {
            "server_time": utc_iso(),
            "checked_at": self._last_checked_at or utc_iso(),
            "cursor": cursor,
            "poll_after_seconds": 15,
            "region": normalized_region or "ALL",
            "items": list(reversed(items)),
            "sources": source_status,
            "external_feed_count": len(feed_urls),
        }


case_map_update_aggregator = CaseMapUpdateAggregator()
