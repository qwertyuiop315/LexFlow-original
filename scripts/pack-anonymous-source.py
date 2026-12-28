"""打一份匿名的源代码包，供匿名评审使用。

只装已经提交的文件，不带提交历史和旧报告；指向代码仓库账号的链接只留文字。
打完再找一遍提交者的名字、邮箱、仓库账号和 --forbid 给的词，找到就列出位置并停下，不产出文件。

    python scripts/pack-anonymous-source.py LexFlow-源代码.zip --forbid 队员姓名 --forbid 学校名
"""

import argparse
import hashlib
import io
import re
import subprocess
import tarfile
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parents[1]
LEFT_OUT = ("docs/history/",)
# 解压出来的目录名。安卓的构建工具在 Windows 上不接受中文路径
FOLDER = "lexflow"
# 提交记录里的工具和平台，不是人
NOT_PEOPLE = {"claude", "github"}


class IdentityFound(Exception):
    """包里还有能认出作者的内容。"""


def git(root: Path, *arguments: str) -> bytes:
    return subprocess.run(["git", *arguments], cwd=root, check=True, capture_output=True).stdout


def account(root: Path) -> str | None:
    """代码仓库的账号名，例如 https://github.com/账号/仓库 里的那一段。"""
    remotes = subprocess.run(
        ["git", "remote", "get-url", "origin"], cwd=root, capture_output=True, text=True
    ).stdout.strip()
    found = re.search(r"[/:]([^/:]+)/[^/]+?(?:\.git)?/?$", remotes)
    return found[1] if found else None


def identities(root: Path) -> set[str]:
    """提交记录里能认出人的词：名字和邮箱。"""
    log = git(root, "log", "--format=%an%n%ae%n%cn%n%ce").decode("utf-8", "replace")
    words = {line.strip() for line in log.splitlines() if line.strip()}
    return {
        word
        for word in words
        if word.lower() not in NOT_PEOPLE and not word.lower().startswith("noreply@")
    }


def without_links(text: str, owner: str | None) -> str:
    """去掉指向仓库账号的链接和指向没打包的目录的链接。"""
    if owner:
        text = re.sub(
            rf"\[([^\]]+)\]\(https?://[^)\s]*{re.escape(owner)}[^)\s]*\)",
            r"\1",
            text,
            flags=re.IGNORECASE,
        )
    left_out = "|".join(re.escape(name.split("/", 1)[1]) for name in LEFT_OUT)
    return re.sub(rf"^.*\]\((?:{left_out})[^)]*\).*\n", "", text, flags=re.MULTILINE)


def collect(root: Path, owner: str | None) -> list[tuple[str, bytes, bool]]:
    """已提交的文件：路径、内容、能不能执行。"""
    files = []
    with tarfile.open(fileobj=io.BytesIO(git(root, "archive", "--format=tar", "HEAD"))) as archive:
        for member in archive:
            if not member.isfile() or member.name.startswith(LEFT_OUT):
                continue
            content = archive.extractfile(member).read()
            if member.name.endswith(".md"):
                content = without_links(content.decode("utf-8"), owner).encode("utf-8")
            files.append((member.name, content, bool(member.mode & 0o100)))
    return files


def traces(files: list[tuple[str, bytes, bool]], words: set[str]) -> list[str]:
    """哪个文件里还有哪个词。"""
    found = []
    for name, content, _ in files:
        lowered = content.lower()
        for word in sorted(words):
            if word.lower() in name.lower():
                found.append(f"{name}：文件名里有「{word}」")
            position = lowered.find(word.lower().encode("utf-8"))
            if position >= 0:
                line = content.count(b"\n", 0, position) + 1
                found.append(f"{name}:{line}：有「{word}」")
    return found


def pack(target: Path, forbidden: set[str], root: Path = ROOT) -> dict:
    owner = account(root)
    files = collect(root, owner)
    left = traces(files, identities(root) | forbidden | ({owner} if owner else set()))
    if left:
        raise IdentityFound("\n".join(left))
    target.parent.mkdir(parents=True, exist_ok=True)
    when = tuple(
        int(part)
        for part in git(
            root, "log", "-1", "--format=%cd", "--date=format:%Y %m %d %H %M %S"
        ).split()
    )
    with ZipFile(target, "w", ZIP_DEFLATED) as archive:
        for name, content, executable in files:
            entry = ZipInfo(f"{FOLDER}/{name}", when)
            entry.compress_type = ZIP_DEFLATED
            entry.external_attr = (0o755 if executable else 0o644) << 16
            archive.writestr(entry, content)
    return {
        "files": len(files),
        "bytes": target.stat().st_size,
        "sha256": hashlib.sha256(target.read_bytes()).hexdigest(),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("target", type=Path, help="压缩包放哪里，例如 LexFlow-源代码.zip")
    parser.add_argument(
        "--forbid",
        action="append",
        default=[],
        metavar="词",
        help="不许出现的词，例如队员姓名、学校名，可以写多次",
    )
    options = parser.parse_args()
    if options.target.exists():
        parser.exit(1, f"{options.target} 已经在了，换个名字，或者先删掉它。\n")
    try:
        result = pack(options.target, {word.strip() for word in options.forbid if word.strip()})
    except IdentityFound as found:
        parser.exit(1, f"没有打包。下面这些地方能认出作者：\n{found}\n")
    print(
        f"{options.target}：{result['files']} 个文件，{result['bytes']:,} 字节\nSHA-256 {result['sha256']}"
    )
