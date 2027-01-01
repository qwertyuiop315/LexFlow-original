"""匿名源代码包：不带提交历史、账号链接和旧报告；还能认出作者时不产出文件。"""

import importlib.util
import subprocess
from pathlib import Path
from zipfile import ZipFile

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "scripts/pack-anonymous-source.py"


@pytest.fixture(scope="module")
def packer():
    spec = importlib.util.spec_from_file_location("pack_anonymous_source", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def repository(tmp_path):
    root = tmp_path / "repository"
    (root / "docs/history").mkdir(parents=True)
    (root / "README.md").write_text(
        "资源包在[发布页](https://github.com/some-account/app/releases)下载。\n\n- 以前的报告：[旧报告](history/old.md)\n- 部署：[说明](deployment.md)\n",
        encoding="utf-8",
    )
    (root / "docs/history/old.md").write_text("张三写的旧报告\n", encoding="utf-8")
    (root / "run.sh").write_text("echo 好\n", encoding="utf-8")
    (root / "run.sh").chmod(0o755)

    def git(*arguments):
        subprocess.run(
            ["git", "-c", "user.name=张三", "-c", "user.email=zhangsan@example.com", *arguments],
            cwd=root,
            check=True,
            capture_output=True,
        )

    git("init")
    # Keep the fixture independent of Windows checkout settings and NTFS mode bits.
    git("config", "core.autocrlf", "input")
    git("remote", "add", "origin", "https://github.com/some-account/app.git")
    git("add", ".")
    git("update-index", "--chmod=+x", "run.sh")
    git("commit", "-m", "第一次提交")
    (root / "notes.txt").write_text("张三没有提交的草稿\n", encoding="utf-8")
    return root, git


def test_only_committed_files_without_history_or_account_links(packer, repository, tmp_path):
    root, _ = repository
    target = tmp_path / "LexFlow-源代码.zip"

    assert packer.pack(target, {"某某大学"}, root)["files"] == 2

    with ZipFile(target) as archive:
        assert sorted(archive.namelist()) == ["lexflow/README.md", "lexflow/run.sh"]
        assert (
            archive.read("lexflow/README.md").decode("utf-8")
            == "资源包在发布页下载。\n\n- 部署：[说明](deployment.md)\n"
        )
        assert archive.getinfo("lexflow/run.sh").external_attr >> 16 & 0o100


@pytest.mark.parametrize(
    ("name", "content", "found"),
    [
        ("about.md", "作者：张三\n", "about.md:1：有「张三」"),
        (
            "about.md",
            "第一行\n联系 ZhangSan@Example.com\n",
            "about.md:2：有「zhangsan@example.com」",
        ),
        (
            "about.py",
            "HOME = 'https://github.com/some-account/app'\n",
            "about.py:1：有「some-account」",
        ),
        ("某某大学.txt", "空\n", "某某大学.txt：文件名里有「某某大学」"),
    ],
)
def test_stops_when_the_author_can_still_be_recognised(
    packer, repository, tmp_path, name, content, found
):
    root, git = repository
    (root / name).write_text(content, encoding="utf-8")
    git("add", name)
    git("commit", "-m", "带上了身份")
    target = tmp_path / "LexFlow-源代码.zip"

    with pytest.raises(packer.IdentityFound, match=found.split("：", 1)[1]) as stopped:
        packer.pack(target, {"某某大学"}, root)

    assert str(stopped.value) == found
    assert not target.exists()
