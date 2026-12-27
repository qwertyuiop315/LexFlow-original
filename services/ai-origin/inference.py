"""One-shot text inference. Configuration is local to the origin process."""

import asyncio
import json
import os
import re
from pathlib import Path
import httpx
from provider import digest

SAPLING = "https://api.sapling.ai/api/v1/aidetect"
NAMES = {"sapling": "Sapling", "private": "私有推理服务"}


def config(name):
    path = os.getenv("LEXFLOW_ORIGIN_REMOTE_CONFIG", "")
    if (
        not path
        or os.getenv("LEXFLOW_ORIGIN_REMOTE_DISABLED") == "1"
        or os.getenv("LEXFLOW_ORIGIN_DOCUMENTS_DISABLED") == "1"
    ):
        return None
    try:
        item = json.loads(Path(path).read_text(encoding="utf-8-sig"))[name]
        url = SAPLING if name == "sapling" else item["url"]
        target = httpx.URL(url)
        if (
            not target.host
            or target.userinfo
            or target.query
            or target.fragment
            or not (
                target.scheme == "https"
                or (target.scheme == "http" and target.host == "127.0.0.1")
            )
        ):
            return None
        key = item["key"]
        retention = item["retention"].strip()
        if (
            not re.fullmatch(r"[!-~]{16,512}", key)
            or not retention
            or len(retention) > 300
        ):
            return None
        if name == "sapling":
            retention = "请求零留存。" + retention
        return dict(
            provider=name,
            recipient=NAMES[name],
            endpoint=str(target),
            retention=retention,
        ), key
    except (KeyError, ValueError, OSError, TypeError, AttributeError, httpx.InvalidURL):
        return None


def client():
    return httpx.AsyncClient(timeout=12, trust_env=False, follow_redirects=False)


async def infer(target, key, text, request_id):
    headers = {"Authorization": "Bearer " + key, "Accept-Encoding": "identity"}
    body = dict(text=text, lang="zh")
    if target["provider"] == "sapling":
        body.update(sent_scores=False, score_string=False, zero_retention=True)
    else:
        headers["Idempotency-Key"] = request_id
    async with (
        asyncio.timeout(18),
        client() as connection,
        connection.stream(
            "POST", target["endpoint"], json=body, headers=headers
        ) as response,
    ):
        if response.status_code in (402, 429):
            return "limited", None
        if response.status_code != 200:
            return ("uncertain" if response.status_code >= 500 else "rejected"), None
        raw = bytearray()
        async for block in response.aiter_bytes():
            raw.extend(block)
            if len(raw) > 524288:
                return "invalid", None
        data = json.loads(raw)
        score = data.get("score")
        if (
            type(score) not in (int, float)
            or not 0 <= score <= 1
            or data.get("supports_language") is False
            or data.get("verdict") == "insufficient_text"
        ):
            return "invalid", None
        version = str(data.get("version", ""))
        return "completed", dict(
            score=score,
            model=version if re.fullmatch("[a-zA-Z0-9._-]{1,100}", version) else None,
            low_confidence=data.get("low_confidence") is True,
            response_sha256=digest(raw),
        )
