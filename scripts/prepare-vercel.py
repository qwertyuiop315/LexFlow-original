"""Prepare an isolated Next.js deployment directory without uploading anything.

Only explicitly selected frontend sources and public fixtures are copied. The
existing backend, models, uploaded originals, database, and environment files
are never deployment inputs. Run ``--help`` for the local preparation command.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import ipaddress
import json
from pathlib import Path
import re
import shutil
from urllib.parse import urlsplit


ROOT = Path(__file__).resolve().parents[1]
FRONTEND_DIRECTORIES = ("app", "components", "lib", "public", "scripts")
FRONTEND_FILES = frozenset({
    "package.json", "pnpm-lock.yaml", "pnpm-workspace.yaml", "next.config.mjs",
    "next-env.d.ts", "tsconfig.json", "postcss.config.mjs", "tailwind.config.ts",
})
REQUIRED_FILES = frozenset({
    "package.json", "pnpm-lock.yaml", "next.config.mjs", "tsconfig.json",
    "app/layout.tsx", "app/page.tsx",
})
PRIVATE_PARTS = frozenset({
    ".git", ".vercel", ".next", "node_modules", ".venv", "__pycache__",
    ".pytest_cache", ".local-vision", ".local-tools", ".external", "backend",
    "uploads", "forensics", "comparisons", "runtime", "test-results",
    "playwright-report", "logs", "models", "data",
})
PRIVATE_SUFFIXES = frozenset({
    ".db", ".sqlite", ".sqlite3", ".log", ".pem", ".key", ".p12", ".pfx",
    ".jks", ".keystore", ".pyc", ".tsbuildinfo", ".onnx", ".pth", ".safetensors",
})
PRIVATE_NAMES = frozenset({
    "id_rsa", "id_ecdsa", "id_ed25519", "credentials.json", "credentials",
    "secrets.json", "secrets.yaml", "secrets.yml", "token.json", "tokens.json",
})
MANIFEST_NAME = "release-manifest.json"
README_NAME = "VERCEL-DEPLOYMENT.md"


def backend_origin(value: str | None) -> str | None:
    """Accept a credential-free HTTPS origin, never a path or configuration text."""
    if value is None:
        return None
    if not value or any(character.isspace() or ord(character) < 33 for character in value):
        raise ValueError("Backend origin must be an HTTPS origin without whitespace.")
    try:
        parsed = urlsplit(value)
        hostname = parsed.hostname
        port = parsed.port
    except ValueError as error:
        raise ValueError("Backend origin contains an invalid hostname or port.") from error
    if (parsed.scheme != "https" or not hostname or parsed.username is not None
            or parsed.password is not None or parsed.path not in {"", "/"}
            or parsed.query or parsed.fragment or "?" in value or "#" in value
            or parsed.netloc.endswith(":")):
        raise ValueError("Use an HTTPS origin such as https://backend.example.com, without a path or credentials.")
    try:
        address = ipaddress.ip_address(hostname)
    except ValueError:
        try:
            host = hostname.encode("idna").decode("ascii").lower()
        except UnicodeError as error:
            raise ValueError("Backend origin has an invalid hostname.") from error
        labels = host.rstrip(".").split(".")
        if len(host) > 253 or any(not re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", label) for label in labels):
            raise ValueError("Backend origin has an invalid hostname.")
    else:
        host = f"[{address.compressed}]" if address.version == 6 else str(address)
    if port is not None and not 1 <= port <= 65535:
        raise ValueError("Backend origin has an invalid port.")
    return f"https://{host}" + (f":{port}" if port is not None and port != 443 else "")


def is_link(path: Path) -> bool:
    return path.is_symlink() or path.is_junction()


def reject_link_ancestors(path: Path) -> None:
    for candidate in (path, *path.parents):
        if is_link(candidate):
            raise ValueError(f"Release refuses linked paths: {candidate}")


def allowed(path: Path) -> bool:
    """Check a frontend-relative path; media fixture formats remain allowed."""
    if path.is_absolute() or any(part in {"", ".", ".."} for part in path.parts):
        return False
    parts = [part.lower() for part in path.parts]
    if any(part in PRIVATE_PARTS or part.startswith(".env") for part in parts):
        return False
    name = parts[-1] if parts else ""
    if name in PRIVATE_NAMES or Path(name).suffix in PRIVATE_SUFFIXES:
        return False
    # SQLite sidecars, rotated logs, and editor backups are private as well.
    if re.search(r"\.(?:db|sqlite|sqlite3)(?:-|\.)|\.log(?:\.|$)", name):
        return False
    if name.endswith(("~", ".bak", ".backup", ".swp", ".swo")):
        return False
    return (len(parts) == 1 and path.name in FRONTEND_FILES) or (
        len(parts) > 1 and parts[0] in FRONTEND_DIRECTORIES
    )


def release_files(root: Path) -> list[Path]:
    frontend = root / "frontend"
    reject_link_ancestors(frontend.absolute())
    if not frontend.is_dir():
        raise ValueError("Source frontend directory is missing.")
    collected: list[Path] = []

    def visit(path: Path) -> None:
        if is_link(path):
            raise ValueError(f"Release refuses linked files or directories: {path.relative_to(root)}")
        relative = path.relative_to(frontend)
        if any(part.lower() in PRIVATE_PARTS or part.lower().startswith(".env") for part in relative.parts):
            return
        if path.is_dir():
            for child in sorted(path.iterdir()):
                visit(child)
        elif path.is_file() and allowed(relative):
            collected.append(path)

    for directory in FRONTEND_DIRECTORIES:
        candidate = frontend / directory
        if candidate.exists() or candidate.is_symlink() or candidate.is_junction():
            visit(candidate)
    for name in sorted(FRONTEND_FILES):
        candidate = frontend / name
        if candidate.exists() or candidate.is_symlink() or candidate.is_junction():
            visit(candidate)
    names = {path.relative_to(frontend).as_posix() for path in collected}
    missing = REQUIRED_FILES - names
    if missing:
        raise ValueError("Required frontend files are missing: " + ", ".join(sorted(missing)))
    return sorted(collected)


def deployment_config(origin: str | None) -> dict:
    config = {
        "$schema": "https://openapi.vercel.sh/vercel.json",
        "framework": "nextjs",
        "buildCommand": "pnpm build",
        "installCommand": "pnpm install --frozen-lockfile --ignore-scripts",
        "env": {"NEXT_PUBLIC_API_BASE": "/api", "NEXT_PUBLIC_DEPLOYMENT_TARGET": "vercel"},
    }
    if origin:
        config["rewrites"] = [{"source": "/api/:path*", "destination": f"{origin}/api/:path*"}]
    return config


def deployment_readme(origin: str | None) -> str:
    status = (f"后端入口：{origin}，API 请求代理至该入口的 /api。"
              if origin else "尚未配置后端入口；这是候选包，不能作为可用产品直接发布。")
    return f"""# LexFlow Vercel 前端部署包

{status}

此目录是独立 Next.js 项目。它包含原有界面及内置公开样例，未包含后端、检测模型、环境文件、本地案件、上传原件或历史记录。准备脚本没有执行登录、购买、部署或上传。

## 部署步骤

1. 先准备可访问的完整 LexFlow Docker 服务入口（HTTPS）。该服务应通过 /api 提供案件、材料、检测与导出接口，并持久保存数据库和检测原件；不要填写仅暴露未加前缀 FastAPI 的地址。
2. 若 manifest 的 ready_for_deploy 为 false，回到原源码，运行 `python scripts/prepare-vercel.py --output <新的独立目录> --backend-origin https://backend.example.com`。脚本不覆盖已有目录。
3. 在 Vercel 登录后，以本目录为项目根目录，使用 Next.js 框架。vercel.json 已设置同源 /api 转发；前端通过 /api 访问完整后端。
4. 检查 Vercel 项目环境变量：NEXT_PUBLIC_API_BASE 应为 /api；清除本地用的 LEXFLOW_BACKEND_PROXY 和 NEXT_PUBLIC_BACKEND_URL；不要设置 NEXT_PUBLIC_LOCAL_WORKBENCH=true。不要把任何后端口令或 API Key 配置为 NEXT_PUBLIC 变量。
5. 后端独立配置生产访问口令、管理员口令、加密密钥、持久数据库和上传数据卷。将前端实际域名加入后端允许来源列表；部署保护及工作区访问口令按团队使用范围设置。
6. 验收 /api/health、法务/律师入口、案件读取、OCR、真实图片/视频/音频检测、任务进度、原件下载、审阅、导出、刷新与后端重启恢复。配置齐备不等于线上验收通过。

当前前端继续保留托管环境的 4 MB 材料上传策略。视频等大文件经过 Vercel 转发仍受平台请求限制；完整的大文件体验需要独立上传入口或直传方案。不要把仅能打开网页认定为全功能已上线。

## 清单

release-manifest.json 列出所有复制文件及生成配置/说明的相对路径、字节数与 SHA-256。清单自身不参与自身哈希；文件数和总大小均不包含清单文件。ready_for_deploy 仅说明已提供有效格式的后端入口，不代表该入口已验证、已授权或已上线。
"""


def prepare(output: Path, origin: str | None = None, *, root: Path = ROOT) -> dict:
    origin = backend_origin(origin)
    reject_link_ancestors(root.absolute())
    source = root.resolve()
    requested_output = output.expanduser().absolute()
    reject_link_ancestors(requested_output)
    destination = requested_output.resolve()
    if destination == source or source in destination.parents:
        raise ValueError("Output directory must be outside the source repository.")
    if destination.exists():
        raise FileExistsError(f"Output already exists; no files were changed: {destination}")
    files = release_files(source)
    # All inputs are validated before creating the separate output directory.
    destination.mkdir(parents=True, exist_ok=False)
    for path in files:
        # Recheck before copying so a linked input is never deliberately followed.
        reject_link_ancestors(path)
        target = destination / path.relative_to(source / "frontend")
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(path, target, follow_symlinks=False)
    (destination / "vercel.json").write_text(
        json.dumps(deployment_config(origin), ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    (destination / README_NAME).write_text(deployment_readme(origin), encoding="utf-8")
    entries = []
    for path in sorted(destination.rglob("*")):
        if path.is_file():
            entries.append({"path": path.relative_to(destination).as_posix(),
                            "bytes": path.stat().st_size,
                            "sha256": hashlib.sha256(path.read_bytes()).hexdigest()})
    manifest = {
        "schema_version": "lexflow.vercel.frontend-release.v1",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "scope": "frontend_with_external_complete_backend",
        "ready_for_deploy": origin is not None,
        "missing_requirements": [] if origin else ["backend_origin"],
        "backend_origin": origin,
        "backend_verified": False,
        "file_count": len(entries),
        "total_bytes": sum(item["bytes"] for item in entries),
        "manifest_excluded_from_file_hashes": True,
        "deployment_instructions": README_NAME,
        "excluded": ["backend", "models", "environment_files", "local_databases",
                     "uploaded_originals", "runtime_history", "logs", "credentials",
                     "node_modules", ".next"],
        "files": entries,
    }
    (destination / MANIFEST_NAME).write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return manifest


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True,
                        help="New directory outside this source repository; existing directories are never overwritten.")
    parser.add_argument("--backend-origin", help="HTTPS origin of the complete LexFlow Docker entrypoint (without /api).")
    arguments = parser.parse_args()
    try:
        manifest = prepare(arguments.output, arguments.backend_origin)
    except (OSError, ValueError) as error:
        parser.exit(1, f"Preparation failed: {error}\n")
    state = "configured frontend package" if manifest["ready_for_deploy"] else "candidate package; backend_origin is missing"
    print(f"Prepared {state}: {manifest['file_count']} files, {manifest['total_bytes']} bytes. Nothing was uploaded or deployed.")


if __name__ == "__main__":
    main()
