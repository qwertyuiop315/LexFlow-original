"""测试公共设置。

- 每个测试进程用自己的临时数据库，先跑完全部迁移，不碰开发库。
- 默认不允许连外网：测试结果不应取决于第三方服务，也不该把测试内容发出去。
  确实要连真实服务的测试用 ``@pytest.mark.network`` 标出，并自带开关。
"""

from __future__ import annotations

import importlib.util
import os
import shutil
import socket
import subprocess
import sys
import tempfile
from collections.abc import Iterator
from pathlib import Path

import pytest

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

_TEMPLATE_ENV = "LEXFLOW_TEST_DB_TEMPLATE"


def _prepare_database() -> Path:
    """迁移只跑一次，并行的测试进程各自复制一份。"""

    workdir = Path(tempfile.mkdtemp(prefix="lexflow-tests-"))
    template = os.environ.get(_TEMPLATE_ENV)
    if not template:
        template = str(workdir / "template.db")
        subprocess.run(
            [sys.executable, "-m", "alembic", "upgrade", "head"],
            cwd=BACKEND_DIR,
            env={**os.environ, "DATABASE_URL": f"sqlite:///{template}"},
            check=True,
            capture_output=True,
        )
        os.environ[_TEMPLATE_ENV] = template
    database = workdir / "test.db"
    shutil.copyfile(template, database)
    return database


# 必须在导入 app 之前设好：数据库连接在模块加载时就建立了。
os.environ["DATABASE_URL"] = f"sqlite:///{_prepare_database()}"
for _name in ("HTTPS_PROXY", "HTTP_PROXY", "ALL_PROXY", "https_proxy", "http_proxy", "all_proxy"):
    os.environ.pop(_name, None)

_LOOPBACK = {"127.0.0.1", "::1", "localhost", "testserver"}


def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    if importlib.util.find_spec("tree_sitter"):
        return
    missing = pytest.mark.skip(reason="没装语法解析库，先运行 uv sync --group software")
    for item in items:
        if item.path.name.startswith("test_software_"):
            item.add_marker(missing)


class ExternalNetworkBlocked(OSError):
    """测试试图连接外部服务。"""


@pytest.fixture(autouse=True)
def _block_external_network(
    request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch
) -> Iterator[None]:
    if request.node.get_closest_marker("network"):
        yield
        return

    real_connect = socket.socket.connect

    def guarded_connect(self: socket.socket, address: object) -> None:
        host = address[0] if isinstance(address, tuple) else None
        if host is not None and host not in _LOOPBACK:
            raise ExternalNetworkBlocked(f"测试不允许连接外部地址：{host}")
        real_connect(self, address)  # type: ignore[arg-type]

    def guarded_lookup(host: object, *args: object, **kwargs: object) -> object:
        if host not in _LOOPBACK and host is not None:
            raise ExternalNetworkBlocked(f"测试不允许解析外部地址：{host}")
        return real_lookup(host, *args, **kwargs)  # type: ignore[arg-type]

    real_lookup = socket.getaddrinfo
    monkeypatch.setattr(socket.socket, "connect", guarded_connect)
    monkeypatch.setattr(socket, "getaddrinfo", guarded_lookup)
    yield
