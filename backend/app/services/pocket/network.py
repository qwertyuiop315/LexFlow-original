"""请求从哪里来，手机在局域网里又该连哪里。"""

from __future__ import annotations

import ipaddress
import os
import socket

# 手机端只对这三段地址放行 http，给别的地址也连不上。
_PHONE_ACCEPTS = [
    ipaddress.ip_network(block) for block in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")
]


def caller(hops: list[str]) -> str:
    """限流时算在谁头上。hops 是请求一路经过的地址，从远到近。

    最远的一段是对方自己报的，可以造假，所以从近往远找第一个公网地址；全在内网时才用最远的。
    """
    return next((address for address in reversed(hops) if not _is_private(address)), hops[0])


def lan_addresses(hops: list[str], port: int) -> list[str]:
    """给手机扫码用的地址。

    只告诉本机和局域网里的人，公网部署一律不给。给之前先自己连一下：服务只对本机开放时，
    手机扫了也连不上，不如让页面直接说明原因。
    """
    deployed = os.getenv("LEXFLOW_ENV", "").strip().lower() in {"production", "prod"}
    if deployed or not all(_is_private(address) for address in hops):
        return []
    return [f"http://{host}:{port}" for host in _own_hosts() if _phone_can_reach(host, port)]


def _is_private(address: str) -> bool:
    try:
        return ipaddress.ip_address(address).is_private
    except ValueError:
        # 认不出来的一律当成公网。
        return False


def _own_hosts() -> list[str]:
    """先看上网走的是哪个地址；没有联网时再按主机名查。"""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
            # UDP 的 connect 只用来选网口，不会真的发数据；这个地址是文档专用的，不属于任何人。
            probe.connect(("192.0.2.1", 9))
            return [probe.getsockname()[0]]
    except OSError:
        pass
    try:
        return socket.gethostbyname_ex(socket.gethostname())[2]
    except OSError:
        return []


def _phone_can_reach(host: str, port: int) -> bool:
    if not any(ipaddress.ip_address(host) in block for block in _PHONE_ACCEPTS):
        return False
    try:
        socket.create_connection((host, port), timeout=0.5).close()
    except OSError:
        return False
    return True
