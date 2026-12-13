"""Build the Windows frontend only when its sources or local API settings change."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess

FRONTEND = Path(__file__).resolve().parents[1] / "frontend"
BUILD = FRONTEND / ".next"
STAMP = BUILD / "lexflow-local.sha256"
INPUTS = ("app", "components", "lib", "next.config.mjs", "package.json", "pnpm-lock.yaml",
          "postcss.config.mjs", "tailwind.config.ts", "tsconfig.json")


def fingerprint() -> str:
    digest = hashlib.sha256()
    for name in INPUTS:
        entry = FRONTEND / name
        for path in sorted(entry.rglob("*")) if entry.is_dir() else [entry]:
            if path.is_file():
                digest.update(path.relative_to(FRONTEND).as_posix().encode() + b"\0")
                digest.update(hashlib.sha256(path.read_bytes()).digest())
    for key in ("NEXT_PUBLIC_API_BASE", "NEXT_PUBLIC_LOCAL_WORKBENCH", "LEXFLOW_BACKEND_PROXY"):
        digest.update(os.environ.get(key, "").encode() + b"\0")
    return digest.hexdigest()


def is_current(signature: str) -> bool:
    try:
        if not (BUILD / "BUILD_ID").is_file() or STAMP.read_text(encoding="ascii") != signature:
            return False
        routes = json.loads((BUILD / "routes-manifest.json").read_text(encoding="utf-8"))
        rewrites = routes["rewrites"]
        rules = rewrites if isinstance(rewrites, list) else rewrites["afterFiles"]
        destination = os.environ["LEXFLOW_BACKEND_PROXY"] + "/:path*"
        return any(rule["source"] == "/api/:path*" and rule["destination"] == destination for rule in rules)
    except (OSError, ValueError, TypeError, KeyError):
        return False


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--node", required=True)
    parser.add_argument("--force", action="store_true")
    args = parser.parse_args()
    signature = fingerprint()
    if not args.force and is_current(signature):
        return
    STAMP.unlink(missing_ok=True)
    subprocess.run([args.node, "node_modules/next/dist/bin/next", "build"], cwd=FRONTEND, check=True)
    STAMP.write_text(signature, encoding="ascii")
    if not is_current(signature):
        STAMP.unlink(missing_ok=True)
        raise SystemExit("Local frontend build did not include the expected API route.")


if __name__ == "__main__":
    main()
