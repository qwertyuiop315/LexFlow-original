"""Aggregate static measurements only. No loaders, execution or disassembly."""

from hashlib import sha256
from struct import error, unpack_from


def regions(data):
    def number(pos, fmt):
        return unpack_from("<" + fmt, data, pos)[0]

    if data.startswith(b"MZ"):
        start = number(60, "I")
        if start < 64 or data[start : start + 4] != b"PE\0\0":
            raise ValueError
        arch = number(start + 4, "H")
        count = number(start + 6, "H")
        size = number(start + 20, "H")
        base = start + 24 + size
        if (
            not 1 <= count <= 96
            or size < 2
            or number(start + 24, "H") not in (267, 523)
            or base + 40 * count > len(data)
        ):
            raise ValueError
        return (
            "PE",
            arch,
            [
                (number(i + 20, "I"), number(i + 16, "I"))
                for i in range(base, base + 40 * count, 40)
                if number(i + 36, "I") & 0x20000000 and number(i + 16, "I")
            ],
        )
    if data.startswith(b"\x7fELF") and data[4] in (1, 2) and data[5] == 1:
        wide = data[4] == 2
        fmt = "Q" if wide else "I"
        base = number(32 if wide else 28, fmt)
        step = number(54 if wide else 42, "H")
        count = number(56 if wide else 44, "H")
        if not 1 <= count <= 1024 or step < (56 if wide else 32) or base + step * count > len(data):
            raise ValueError
        return (
            "ELF64" if wide else "ELF32",
            number(18, "H"),
            [
                (number(i + (8 if wide else 4), fmt), number(i + (32 if wide else 16), fmt))
                for i in range(base, base + step * count, step)
                if number(i, "I") == 1 and number(i + (4 if wide else 24), "I") & 1
            ],
        )
    raise ValueError


def anchors(body):
    # Content-defined windows stay comparable when a build shifts section offsets.
    # Stride-independent anchor selection, capped per region to bound memory.
    import re

    count = 0
    pattern = b"[" + bytes(range(1, 256, 16)) + b"]"
    for hit in re.finditer(pattern, body):
        chunk = body[hit.start() : hit.start() + 64]
        if len(chunk) == 64 and len(set(chunk)) >= 8:
            digest = sha256(chunk).digest()
            if digest[0] < 32:
                yield digest
                count += 1
                if count >= 8192:
                    return


def profile(snapshot):
    name, data = snapshot
    try:
        kind, arch, ranges = regions(data)
        if not ranges:
            raise ValueError
        end = 0
        parts, keys, local = [], set(), set()
        for offset, size in sorted(ranges):
            if offset < end or size <= 0 or offset + size > len(data):
                raise ValueError
            end = offset + size
            body = data[offset:end]
            if len(local) < 32768:
                local.update(anchors(body))
            parts.append(sha256(body).hexdigest())
            for pos in range(0, len(body) - 63, 64):
                chunk = body[pos : pos + 64]
                if len(set(chunk)) >= 8:
                    keys.add(sha256(chunk).digest())
    except (error, IndexError, ValueError):
        raise ValueError("请提供具有有效可执行区域的 PE 或小端 ELF 文件。") from None
    return (
        {
            "name": name,
            "format": kind,
            "architecture": arch,
            "size": len(data),
            "sha256": sha256(data).hexdigest(),
            "regions": parts,
            "blocks": len(keys),
            "anchors": len(local),
        },
        keys,
        local,
    )


def compare(left, right):
    a, x, u = profile(left)
    b, y, v = profile(right)
    compatible = (a["format"], a["architecture"]) == (b["format"], b["architecture"])
    return {
        "profiles": [a, b],
        "identical": a["sha256"] == b["sha256"],
        "compatible": compatible,
        "identical_regions": len(set(a["regions"]) & set(b["regions"])),
        "shared": len(x & y),
        "anchor_similarity": round(len(u & v) / len(u | v), 6) if compatible and u and v else None,
        "shared_anchors": len(u & v),
        "similarity": round(len(x & y) / len(x | y), 6) if compatible and x and y else None,
        "limit": "比较可执行区域内的 64 字节对齐块和按内容采样的窗口，过滤低多样性块。编译选项、链接布局或公共运行库会影响结果。",
    }
