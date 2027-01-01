"""Deterministic multi-repository source snapshot assembly."""

from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from io import BytesIO
from zipfile import ZIP_DEFLATED, BadZipFile, ZipFile, ZipInfo

from fastapi import HTTPException

from .. import software_github as github
from ..software_worker import sources


def resolve(groups, upload, *, attribution=False):
    requests = []
    slots = []
    for i, (file, url, more) in enumerate(groups):
        if not more:
            if file and url:
                raise HTTPException(422, "每侧仅可选择一种来源。")
            if file:
                slots.append((upload(file), None))
                continue
            if not url and i == 2:
                continue
        if file or not url or len(more) > 3:
            raise HTTPException(422, "每侧请提供一至四个 GitHub 链接。")
        keys = [github.repository(v) for v in [url, *more]]
        if len({repo.lower() for repo, _ in keys}) != len(keys):
            raise HTTPException(422, "同侧仓库不能重复。")
        requests.extend(keys)
        slots.append(keys)
    with ThreadPoolExecutor(max_workers=3) as pool:
        tasks = {k: pool.submit(github.fetch, k) for k in dict.fromkeys(requests)}
        results = []
        manifests = []
        for slot in slots:
            manifests.append([])
            if isinstance(slot, tuple):
                results.append(slot)
                continue
            if len(slot) == 1:
                results.append(tasks[slot[0]].result())
                continue
            buf = BytesIO()
            total = 0
            count = 0
            try:
                with ZipFile(buf, "w") as z:
                    for key in sorted(slot):
                        snap, origin = tasks[key].result()
                        root = origin["url"].split("github.com/")[1].replace("/", "--")
                        if any(entry["folder"].lower() == root.lower() for entry in manifests[-1]):
                            raise ValueError("仓库目录名冲突，请拆分比较。")
                        manifests[-1].append(
                            dict(
                                **origin,
                                sha256=sha256(snap[1]).hexdigest(),
                                folder=root,
                            )
                        )
                        before = count
                        if attribution:
                            from ..software_attribution import read_snapshot

                            files, skipped = read_snapshot(*snap)
                            if skipped:
                                raise ValueError("多仓归因材料读取不完整，请逐仓比较。")
                            selected = sorted(files.items())
                        else:
                            selected = sorted(sources(*snap))
                        for path, blob in selected:
                            total += len(blob)
                            count += 1
                            name = f"repos/{root}/{path}"
                            if total > 4194304 or count > 256 or len(name) > 240:
                                raise ValueError("多仓合计超过 256 个文件、4 MiB 或路径上限。")
                            z.writestr(ZipInfo(name), blob, compress_type=ZIP_DEFLATED)
                        if count == before:
                            raise ValueError("有仓库没有可分析的源码。")
            except BadZipFile as exc:
                raise HTTPException(422, "无效仓库快照。") from exc
            except ValueError as exc:
                raise HTTPException(422, str(exc)) from exc
            results.append((("repositories.zip", buf.getvalue()), None))
    return results, manifests
