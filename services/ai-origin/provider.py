import asyncio
import hashlib
import json
import os
from pathlib import Path
from typing import Protocol

HERE = Path(__file__).resolve().parent
TOOLS = HERE.parents[1] / ".local-tools" / "ai-origin"


def digest(data):
    return hashlib.sha256(data).hexdigest()


def canonical(data):
    return json.dumps(
        data, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode()


class Provider(Protocol):
    async def detect(self, path: Path) -> dict: ...
    def available(self) -> bool: ...


def linux_path(path):
    if os.name != "nt":
        return str(path)
    return "/mnt/" + path.drive[0].lower() + path.as_posix()[2:]


def normalize(raw):
    files = json.loads(raw)["files"]
    if len(files) != 1 or files[0].get("error"):
        raise ValueError("invalid report")
    report = files[0]
    signals = []
    for item in report["signals"]:
        details = dict(item.get("details", []))
        state = details.get("c2pa_validation", "unknown")
        if state not in ("invalid", "valid_untrusted", "valid", "trusted"):
            state = "unknown"
        signals.append(
            dict(
                source=item["source"],
                kind=item["evidence"],
                field=item.get("evidence_field"),
                tool=item.get("tool"),
                model=item.get("model"),
                description=item["description"][:500],
                validation=state,
                ingredient=details.get("manifest") == "ingredient",
            )
        )
    active = [s for s in signals if not s["ingredient"]]
    invalid = any(s["validation"] == "invalid" for s in active)
    declared = any(
        s["kind"] == "declaration" and s["validation"] != "invalid" for s in active
    )
    level = (
        "invalid"
        if invalid
        else "declared"
        if declared
        else "heuristic"
        if active
        else "history"
        if signals
        else "none"
    )
    observation = {
        "declared": "文件含有生成相关的结构化声明",
        "invalid": "内容凭证验证异常，需核查原件",
        "heuristic": "仅发现启发式线索",
        "history": "仅在历史素材中发现线索",
        "none": "未检出生成来源线索",
    }[level]
    return dict(
        level=level,
        signals=signals,
        software=report.get("software_info", []),
        raw_sha256=digest(raw),
        card=dict(
            observation=observation,
            support="请对照来源字段、签名状态与原始工程文件复核。"
            if signals
            else "可补充导出前的文件、草稿和生成记录。",
            limit="元数据可能被编辑或移除。未检出不能证明人工创作，来源声明不能确定作者或 AI 创作比例。",
        ),
    )


class AICheck:
    def __init__(self):
        self.binary = TOOLS / "aic"
        self.pin = TOOLS / "aic.sha256"

    def available(self):
        try:
            return self.pin.read_text().strip() == digest(self.binary.read_bytes())
        except OSError:
            return False

    async def detect(self, path):
        if not self.available():
            raise ValueError("missing engine")
        cmd = (
            ["wsl.exe", "-d", os.getenv("LEXFLOW_AIC_DISTRO", "Ubuntu"), "--exec"]
            if os.name == "nt"
            else []
        )
        cmd += [
            "/usr/bin/timeout",
            "25",
            "/usr/bin/python3",
            "-I",
            linux_path(HERE / "offline.py"),
            linux_path(self.binary),
            "check",
            linux_path(path),
            "--json",
        ]
        proc = await asyncio.create_subprocess_exec(
            *cmd,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL,
            stdin=asyncio.subprocess.DEVNULL,
        )
        try:
            async with asyncio.timeout(32):
                raw = bytearray()
                while chunk := await proc.stdout.read(65536):
                    raw.extend(chunk)
                    if len(raw) > 1048576:
                        raise ValueError("output limit")
                if await proc.wait() not in (0, 1):
                    raise ValueError("engine failed")
                return dict(
                    engine="AICheck 0.2.0",
                    engine_sha256=self.pin.read_text().strip(),
                    **normalize(raw),
                )
        finally:
            if proc.returncode is None:
                proc.kill()
                await proc.communicate()
