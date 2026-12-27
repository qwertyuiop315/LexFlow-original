"""把知识包的全部文件读进来，供各项检查使用。"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from scripts.everyday.build_laws import DATA, read_json


@dataclass(frozen=True)
class Pack:
    sources: dict
    laws: dict
    channels: dict
    cases: dict
    index: dict
    playbooks: list[dict]

    @classmethod
    def load(cls, data: Path = DATA) -> Pack:
        index = read_json(data / "playbooks" / "index.json")
        return cls(
            sources=read_json(data / "sources.json"),
            laws=read_json(data / "laws.json"),
            channels=read_json(data / "channels.json"),
            cases=read_json(data / "cases.json"),
            index=index,
            playbooks=[
                read_json(data / "playbooks" / f"{name}.json") for name in index["playbooks"]
            ],
        )
