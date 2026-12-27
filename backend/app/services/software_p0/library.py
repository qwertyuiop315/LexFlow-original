"""Build a reproducible, source-free library from local npm packages."""

import hashlib
import json
import re
from pathlib import Path

INDEX = Path(__file__).with_name("library.json")
TOKEN = re.compile(
    r"""//[^\n]*|/\*[\s\S]*?\*/|"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|`(?:\\.|[^`\\])*`|\w+|[^\s]"""
)


def fragments(text):
    tokens = []
    for match in TOKEN.finditer(text):
        value = match.group()
        if not value.startswith(("//", "/*")):
            tokens.append(value)
    for i in range(len(tokens) - 23):
        key = hashlib.sha256("\0".join(tokens[i : i + 24]).encode()).hexdigest()
        if key.startswith("0"):
            yield key[:32]


def build(store):
    items = []
    for directory in sorted(store.iterdir()):
        if not re.fullmatch(r"[a-z0-9_-]+@\d+\.\d+\.\d+", directory.name):
            continue
        package = directory / "node_modules" / directory.name.split("@")[0]
        if not (package / "package.json").is_file():
            continue
        meta = json.loads((package / "package.json").read_text(encoding="utf8"))
        if meta.get("license") not in ("MIT", "ISC", "Apache-2.0", "BSD-3-Clause", "BSD-2-Clause"):
            continue
        for src in sorted(package.glob("*.js")):
            if not 256 <= src.stat().st_size <= 32768 or src.is_symlink():
                continue
            data = src.read_bytes()
            items.append(
                {
                    "package": directory.name,
                    "path": src.name,
                    "license": meta["license"],
                    "sha256": hashlib.sha256(data).hexdigest(),
                    "keys": sorted(set(fragments(data.decode("utf8")))),
                }
            )
    if not items:
        raise ValueError("No baseline files found")
    INDEX.write_text(
        json.dumps(items, sort_keys=True, separators=(",", ":")) + "\n", encoding="utf8"
    )
    print(len(items), len({item["package"] for item in items}))


if __name__ == "__main__":
    build(Path(__file__).resolve().parents[4] / "frontend/node_modules/.pnpm")
