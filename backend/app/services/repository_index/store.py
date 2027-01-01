"""One SQLite database per case/index. Only explicitly staged bytes are parsed."""

import json
import re
import sqlite3
from collections import Counter
from contextlib import closing, contextmanager
from hashlib import sha256
from itertools import groupby
from pathlib import Path, PurePosixPath

from .. import software_dialects
from . import fingerprints, search

ACTIVE = ("indexing", "searching")
MAX_FILES = 20000
MAX_SOURCE = 512 * 1024**2
MAX_BATCHES = 1024
MAX_FUNCTIONS = 120000
MAX_MARKS = 12000000
PREVIEW_BYTES = 65536


class Busy(ValueError):
    pass


def dump(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def _cache_version():
    return fingerprints.VERSION + "/" + search.VERSION


def version():
    # A dialect revision triggers a migration, without changing legacy object keys.
    return _cache_version() + "/" + software_dialects.VERSION + "/" + fingerprints.HEADER_VERSION


def key(path, digest):
    return sha256(
        dump([_cache_version(), PurePosixPath(path).suffix.lower(), digest]).encode()
    ).hexdigest()


def label(group, part, parts):
    return group if parts == 1 else f"{group}-{part:03d}"


def finish_directory(db, side, origin):
    """Remove obsolete slices only after receiving the final slice of a group."""
    if not origin or not origin.get("group") or origin["part"] != origin["parts"]:
        return
    group, parts = origin["group"], origin["parts"]
    expected = {label(group, n, parts) for n in range(1, parts + 1)}
    previous = {
        name: json.loads(meta)
        for name, meta in db.execute("SELECT batch,origin FROM batches WHERE side=?", (side,))
    }
    for name in expected:
        old = previous.get(name, {})
        if (
            old.get("group") != group
            or old.get("parts") != parts
            or old.get("upload_id") != origin.get("upload_id")
        ):
            raise ValueError("目录尚未上传完整，请重新选择目录")
    for name, meta in previous.items():
        if name not in expected and meta.get("group") == group:
            db.execute("DELETE FROM files WHERE side=? AND batch=?", (side, name))
            db.execute("DELETE FROM batches WHERE side=? AND batch=?", (side, name))


def stats(db):
    return dict(
        db.execute("""SELECT count(*) files, coalesce(sum(side='A'),0) total_a,
        coalesce(sum(size),0) source_bytes FROM files""").fetchone()
    ) | {
        "ignored": db.execute("SELECT coalesce(sum(ignored),0) FROM batches").fetchone()[0],
        **dict.fromkeys(
            (
                "processed",
                "functions",
                "truncated",
                "reused",
                "no_candidates",
                "failed",
                "limited",
                "queries",
                "verified",
                "candidates",
                "automatic_checks",
                "automatic_verified",
                "on_demand",
                "searched",
                "fingerprints",
                "partial_queries",
                "adaptive",
            ),
            0,
        ),
    }


_REASONS = {
    "identical": "A、B 整文件字节相同",
    "duplicate": "同侧多处出现",
    "upstream": "U 也有该内容",
    "suppressed": "与 U 共有的函数指纹未参与排名",
    "block": "A、B 函数外连续段落相同（统一换行，去文件头 BOM）",
    "failed": "解析失败",
    "limited": "仅部分解析或指纹受限",
    "hot": "高频指纹未展开",
    "empty": "空文件",
    "no_function": "未提取到函数",
    "short": "含不足以生成指纹的短函数",
    "indexed": "已提取函数指纹",
    "ignored": "未入库",
    "extension": "文件类型不支持",
    "directory": "目录已排除",
    "client_extension": "浏览器跳过不支持的文件类型",
    "client_directory": "浏览器跳过排除目录",
    "client_size": "浏览器跳过超限文件",
}


def _entry(kind, digest, locations, reasons, **extra):
    return {
        "kind": kind,
        "digest": digest,
        "locations": locations,
        "reasons": reasons,
        "reason": " · ".join(_REASONS[r] for r in reasons),
        **extra,
    }


def _file_groups(db):
    # File facts are independent of candidate scoring, even on parsing failure.
    mass = {
        k: (hot, up)
        for k, hot, up in db.execute("""SELECT cache_key, max(m.hot), max(m.upstream)
            FROM ri_functions f JOIN ri_mass m ON f.id=m.fn GROUP BY cache_key""")
    }
    rows = db.execute("""SELECT side,batch,path,digest,size,cache_key,info FROM files
        JOIN objects USING(cache_key) ORDER BY digest,side,batch,path""")
    for digest, group in groupby(rows, lambda r: r["digest"]):
        locations, parses, issues, flags = [], {}, set(), set()
        for row in group:
            k = row["cache_key"]
            if k not in parses:
                info = parses[k] = json.loads(row["info"])
                issues.update(info["issues"])
                if info["failed"]:
                    flags.add("failed")
                elif info["partial"]:
                    flags.add("limited")
                if not info["functions"] and not info["failed"]:
                    flags.add("no_function")
                if info.get("short"):
                    flags.add("short")
                if info["fingerprints"]:
                    flags.add("indexed")
            hot, up = mass.get(k, (0, 0))
            if hot:
                flags.add("hot")
            if up and row["side"] in ("A", "B"):
                flags.add("suppressed")
            locations.append({field: row[field] for field in ("side", "batch", "path")})
        size = row["size"]
        sides = Counter(loc["side"] for loc in locations)
        if not size:
            flags.add("empty")
        elif sides["A"] and sides["B"]:
            flags.add("identical")
        if size and sides["U"] and (sides["A"] or sides["B"]):
            flags.add("upstream")
        if max(sides.values()) > 1:
            flags.add("duplicate")
        yield _entry(
            "file",
            digest,
            locations,
            [r for r in _REASONS if r in flags],
            size=size,
            issues=sorted(issues),
        )


def _block_groups(db):
    # Only additional cross-file anchors are useful. A file identical on
    # both sides already has its own unnormalized, byte-for-byte record.
    rows = db.execute("""SELECT side,batch,files.path,digest AS source_digest,
           json_extract(b.value,'$.digest') AS block_digest,
           json_extract(b.value,'$.start') AS start, json_extract(b.value,'$.end') AS end
        FROM files JOIN objects USING(cache_key) CROSS JOIN json_each(info,'$.blocks') b
        ORDER BY block_digest,side,batch,files.path,start""")
    for digest, group in groupby(rows, lambda r: r["block_digest"]):
        locations = [dict(row) for row in group]
        sides = {loc["side"] for loc in locations}
        if (
            not {"A", "B"} <= sides
            or len({loc["source_digest"] for loc in locations if loc["side"] != "U"}) < 2
        ):
            continue
        for loc in locations:
            del loc["block_digest"]
        yield _entry(
            "block", digest, locations, ["block", "upstream"] if "U" in sides else ["block"]
        )


def _skipped_groups(db):
    for side, batch, raw, n in db.execute(
        "SELECT side,batch,origin,ignored FROM batches WHERE ignored>0 ORDER BY side,batch"
    ):
        origin = json.loads(raw)
        counts = Counter(origin.get("ignored_by_reason", {}))
        # Browser exclusions and old batches may provide counts only. Never
        # guess a path or extrapolate a reason from the legacy sample list.
        if n > counts.total():
            counts["ignored"] = n - counts.total()
        for reason, number in sorted(counts.items()):
            if number <= 0:
                continue
            paths = sorted(
                path for path, r in origin.get("ignored_files", {}).items() if r == reason
            )
            locs = [{"side": side, "batch": batch, "path": p} for p in paths or [""]]
            tags = ["ignored"]
            if reason in _REASONS and reason != "ignored":
                tags.append(reason)
            yield _entry("ignored", None, locs, tags, skipped=number)


def _coverage_rows(db):
    yield from _file_groups(db)
    yield from _block_groups(db)
    yield from _skipped_groups(db)


def ref(file, fn):
    return {k: file[k] for k in ("side", "batch", "path", "digest")} | fn


def schema(db, name):
    db.execute("PRAGMA journal_mode=WAL")
    db.executescript("""
    CREATE TABLE files(id INTEGER PRIMARY KEY, side TEXT, batch TEXT, path TEXT,
       digest TEXT, cache_key TEXT, size INTEGER, done INTEGER DEFAULT 0,
       UNIQUE(side,batch,path));
    CREATE INDEX checkpoint ON files(done,side,id);
    CREATE TABLE batches(side TEXT,batch TEXT, origin TEXT, ignored INTEGER,
       PRIMARY KEY(side,batch));
    CREATE TABLE objects(cache_key TEXT PRIMARY KEY, data BLOB, info TEXT);
    CREATE TABLE job(name TEXT,version TEXT,state TEXT,phase TEXT,control TEXT,
       error TEXT,stats TEXT,revision INTEGER DEFAULT 0);
    CREATE TABLE results(id INTEGER PRIMARY KEY AUTOINCREMENT, doc TEXT);
    CREATE TABLE proofs(ak TEXT, bk TEXT, a INTEGER,b INTEGER, doc TEXT,
        PRIMARY KEY(ak,bk,a,b)) WITHOUT ROWID;
    """)
    search.create(db)
    db.execute(
        "INSERT INTO job(name,version,state,phase,stats) VALUES(?,?,'collecting','indexing',?)",
        (name, version(), dump(stats(db))),
    )


class Repository:
    def __init__(self, root: Path, case_id: int, index_id: str):
        if (
            not isinstance(case_id, int)
            or case_id < 1
            or not re.fullmatch("[a-f0-9]{32}", index_id)
        ):
            raise FileNotFoundError
        self.id = index_id
        self.path = Path(root).resolve() / str(case_id) / (index_id + ".sqlite3")
        if self.path.resolve() != self.path or self.path.with_suffix(".lock").is_symlink():
            raise FileNotFoundError

    @contextmanager
    def guard(self):
        # An OS-released lease survives commits and allows status reads and control writes.
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(self.path.with_suffix(".lock"), timeout=0)) as lease:
            try:
                lease.execute("BEGIN EXCLUSIVE")
            except sqlite3.OperationalError as exc:
                # A journal that cannot be opened (for example a long
                # Windows path) is an I/O error, not an active worker.
                if getattr(exc, "sqlite_errorcode", 0) & 255 not in (
                    sqlite3.SQLITE_BUSY,
                    sqlite3.SQLITE_LOCKED,
                ):
                    raise
                raise Busy("索引任务正在运行") from exc
            yield

    @contextmanager
    def connect(self, create=False):
        if not create and not self.path.is_file():
            raise FileNotFoundError
        uri = self.path.absolute().as_uri() + ("?mode=rwc" if create else "?mode=rw")
        with closing(sqlite3.connect(uri, uri=True, timeout=30)) as db:
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA synchronous=NORMAL")
            db.execute("PRAGMA cache_size=-16384")
            yield db

    def create(self, name):
        if not name.strip() or len(name) > 80:
            raise ValueError("索引名应为 1 至 80 字")
        with self.guard():
            if self.path.exists():
                raise Busy("索引已存在")
            with self.connect(create=True) as db, db:
                schema(db, name.strip())

    @staticmethod
    def _prune(db):
        for (old,) in db.execute("""SELECT cache_key FROM objects o WHERE NOT EXISTS
            (SELECT 1 FROM files f WHERE f.cache_key=o.cache_key)""").fetchall():
            search.remove(db, old)
            db.execute("DELETE FROM objects WHERE cache_key=?", (old,))
        db.execute("""DELETE FROM proofs WHERE ak NOT IN (SELECT cache_key FROM objects)
            OR bk NOT IN (SELECT cache_key FROM objects)""")

    @staticmethod
    def _reset(db):
        db.execute("DELETE FROM results")
        db.execute("UPDATE files SET done=0")
        db.execute(
            """UPDATE job SET state='collecting',phase='indexing',control=NULL,error=NULL,
            revision=revision+1,stats=?,version=?""",
            (dump(stats(db)), version()),
        )

    def _upgrade(self, db):
        previous = db.execute("SELECT version FROM job").fetchone()[0]
        if previous == version():
            return
        header_only = previous == _cache_version() + "/" + software_dialects.VERSION
        for f in db.execute("SELECT id,path,digest,cache_key FROM files").fetchall():
            current = key(f["path"], f["digest"])
            if current == f["cache_key"]:
                ext = PurePosixPath(f["path"]).suffix.lower()
                if ext == ".h" or (
                    not header_only
                    and fingerprints.LANGUAGES.get(ext) in {"C", "C++", "C/C++ header", "Python"}
                ):
                    db.execute("UPDATE objects SET info=NULL WHERE cache_key=?", (current,))
                continue
            db.execute(
                """INSERT OR IGNORE INTO objects(cache_key,data)
                SELECT ?,data FROM objects WHERE cache_key=?""",
                (current, f["cache_key"]),
            )
            db.execute("UPDATE files SET cache_key=? WHERE id=?", (current, f["id"]))
        self._prune(db)
        # Function positions can change after reparsing. Never replay a proof
        # referring to stale function ordinals on either side of the pair.
        db.execute("""DELETE FROM proofs WHERE ak IN (SELECT cache_key FROM objects WHERE info IS NULL)
            OR bk IN (SELECT cache_key FROM objects WHERE info IS NULL)""")
        self._reset(db)

    def stage(self, side: str, batch: str, files: dict[str, bytes], origin=None, *, existing=False):
        if (
            side not in ("A", "B", "U")
            or not batch.strip()
            or len(batch) > 120
            or not batch.isprintable()
        ):
            raise ValueError("批次名称或项目无效")
        batch = batch.strip()
        with self.guard():
            if not existing and not self.path.exists():
                with self.connect(create=True) as db, db:
                    schema(db, self.id)
            with self.connect() as db, db:
                db.execute("BEGIN IMMEDIATE")
                self._upgrade(db)
                db.execute("DELETE FROM files WHERE side=? AND batch=?", (side, batch))
                db.execute("DELETE FROM batches WHERE side=? AND batch=?", (side, batch))
                if files or origin is not None:
                    origin = origin or {"kind": "snapshot"}
                    db.execute(
                        "INSERT INTO batches VALUES(?,?,?,?)",
                        (side, batch, dump(origin), origin.get("ignored", 0)),
                    )
                for path, data in sorted(files.items()):
                    if not path or len(data) > fingerprints.MAX_BYTES:
                        raise ValueError("文件路径为空或单文件超过 512 KiB")
                    digest = sha256(data).hexdigest()
                    k = key(path, digest)
                    db.execute(
                        "INSERT OR IGNORE INTO objects(cache_key,data) VALUES(?,?)", (k, data)
                    )
                    db.execute(
                        "INSERT INTO files(side,batch,path,digest,cache_key,size) VALUES(?,?,?,?,?,?)",
                        (side, batch, path, digest, k, len(data)),
                    )
                finish_directory(db, side, origin)
                self._prune(db)
                self._reset(db)
                s = stats(db)
                if (
                    s["files"] > MAX_FILES
                    or s["source_bytes"] > MAX_SOURCE
                    or db.execute("SELECT count(*) FROM batches").fetchone()[0] > MAX_BATCHES
                ):
                    raise ValueError("单索引上限为 20000 文件、512 MiB、1024 批")

    @staticmethod
    def _index(db, f, s):
        k = f["cache_key"]
        obj = db.execute("SELECT info FROM objects WHERE cache_key=?", (k,)).fetchone()
        if obj["info"]:
            info = json.loads(obj["info"])
            s["reused"] += 1
        else:
            data = db.execute("SELECT data FROM objects WHERE cache_key=?", (k,)).fetchone()[0]
            info = fingerprints.extract(f["path"], data)
            funcs = info.pop("functions")
            info.update(
                functions=len(funcs),
                short=sum(not fn["fingerprints"] for fn in funcs),
                adaptive=sum(fn.get("window", 0) > fingerprints.WINDOW for fn in funcs),
                truncated=sum(int(fn["truncated"]) for fn in funcs),
                fingerprints=sum(len(fn["fingerprints"]) for fn in funcs),
            )
            search.index(db, k, funcs)
            db.execute("UPDATE objects SET info=? WHERE cache_key=?", (dump(info), k))
        s["processed"] += 1
        for field in ("functions", "truncated", "fingerprints", "adaptive"):
            s[field] += info[field]
        s["failed"] += int(info["failed"])
        s["limited"] += int(info["partial"])
        if s["functions"] > MAX_FUNCTIONS or s["fingerprints"] > MAX_MARKS:
            raise OverflowError("超过单索引 12 万函数或 1200 万指纹上限，请减少批次")

    @staticmethod
    def _search(db, f, s):
        def data(file):
            return Repository._source(db, file)

        queries = search.query(db, f["id"], by_content=True)
        source = data(f)
        for q in queries:
            left = ref(f, q.pop("function"))
            q["left"] = left
            s["queries"] += 1
            s["candidates"] += len(q["candidates"])
            s["no_candidates"] += int(not q["candidates"])
            s["partial_queries"] += int(q["partial"])
            found = False
            for pos, c in enumerate(q["candidates"]):
                g = db.execute("SELECT * FROM files WHERE id=?", (c.pop("file_id"),)).fetchone()
                right = ref(g, c.pop("function"))
                c.update(right=right, verification=None, checked=False)
                if pos >= 3 or found:
                    continue
                pair = (f["cache_key"], g["cache_key"], left["first"], right["first"])
                old = db.execute(
                    "SELECT doc FROM proofs WHERE ak=? AND bk=? AND a=? AND b=?", pair
                ).fetchone()
                if old:
                    proof = json.loads(old[0])
                else:
                    proof = fingerprints.verify(
                        left["path"], source, left, right["path"], data(g), right
                    )
                    db.execute("INSERT INTO proofs VALUES(?,?,?,?,?)", (*pair, dump(proof)))
                c.update(verification=proof, checked=True, check_mode="automatic")
                s["automatic_checks"] += 1
                if proof:
                    s["automatic_verified"] += 1
                    s["verified"] += 1
                    found = True
            db.execute("INSERT INTO results(doc) VALUES(?)", (dump(q),))
        s["searched"] += 1

    def run(self, started=None):
        with self.guard(), self.connect() as db:
            with db:
                db.execute("BEGIN IMMEDIATE")
                self._upgrade(db)
                job = db.execute("SELECT * FROM job").fetchone()
                if job["state"] == "ready":
                    if started:
                        started()
                    return
                phase = job["phase"]
                s = json.loads(job["stats"])
                db.execute("UPDATE job SET state=phase,control=NULL,error=NULL")
            if started:
                started()
            try:
                while True:
                    with db:
                        control = db.execute("SELECT control FROM job").fetchone()[0]
                        if control:
                            db.execute("UPDATE job SET state=control,control=NULL")
                            return
                        if phase == "indexing":
                            f = db.execute(
                                "SELECT * FROM files WHERE done=0 ORDER BY side,id LIMIT 1"
                            ).fetchone()
                            if f is None:
                                search.prepare(db, by_content=True)
                                phase = "searching"
                                db.execute("UPDATE job SET phase=?,state=?", (phase, phase))
                                continue
                            self._index(db, f, s)
                            done = 1
                        else:
                            f = db.execute(
                                "SELECT * FROM files WHERE done=1 AND side='A' ORDER BY id LIMIT 1"
                            ).fetchone()
                            if f is None:
                                db.execute(
                                    "UPDATE job SET state=coalesce(control,'ready'),control=NULL"
                                )
                                return
                            self._search(db, f, s)
                            done = 2
                        db.execute("UPDATE files SET done=? WHERE id=?", (done, f["id"]))
                        db.execute("UPDATE job SET stats=?", (dump(s),))
            except Exception as exc:
                msg = (
                    str(exc)
                    if isinstance(exc, OverflowError)
                    else "处理失败，可恢复任务或替换出错批次"
                )
                with db:
                    db.execute("UPDATE job SET state='failed',control=NULL,error=?", (msg,))
                raise

    def request(self, action):
        if action not in ("paused", "cancelled"):
            raise ValueError("操作无效")
        with self.connect() as db, db:
            if self._summary(db)["state"] not in ACTIVE:
                raise Busy("当前没有运行中的任务")
            if not db.execute(
                "UPDATE job SET control=? WHERE state IN ('indexing','searching')", (action,)
            ).rowcount:
                raise Busy("当前没有运行中的任务")

    def _summary(self, db):
        j = dict(db.execute("SELECT * FROM job").fetchone())
        if j["state"] in ACTIVE:
            try:
                with self.guard():
                    # The worker may have committed its final file between the first
                    # status read and the lease probe. Refresh the read-only snapshot
                    # under the lease before reporting an abandoned job.
                    if db.in_transaction:
                        db.rollback()
                    db.execute("BEGIN")
                    j = dict(db.execute("SELECT * FROM job").fetchone())
                    if j["state"] in ACTIVE:
                        j["state"] = "interrupted"
            except Busy:
                pass
        j.update(id=self.id, stats=json.loads(j["stats"]), batches=[])
        if j["version"] != version() and j["state"] not in ACTIVE:
            j.update(state="collecting", error="规则版本已更新，请重新运行")
        for b in db.execute("""SELECT b.side,b.batch,b.origin,count(f.id) files FROM batches b
            LEFT JOIN files f USING(side,batch) GROUP BY b.side,b.batch ORDER BY b.side,b.batch"""):
            origin = json.loads(b["origin"])
            origin.pop("ignored_files", None)
            j["batches"].append(dict(b) | {"origin": origin})
        return j

    def summary(self):
        with self.connect() as db:
            db.execute("BEGIN")
            return self._summary(db)

    @contextmanager
    def snapshot(self):
        with self.connect() as db:
            db.execute("BEGIN")
            state, v = db.execute("SELECT state,version FROM job").fetchone()
            if state != "ready" or v != version():
                raise Busy("请等待全仓检索完成")
            yield db

    @staticmethod
    def rows(db, limit=-1, offset=0):
        for i, doc in db.execute(
            "SELECT id,doc FROM results ORDER BY id LIMIT ? OFFSET ?", (limit, offset)
        ):
            yield {"id": i, **json.loads(doc)}

    def results(self):
        with self.snapshot() as db:
            return list(self.rows(db))

    @staticmethod
    def _row(db, row_id):
        row = db.execute("SELECT doc FROM results WHERE id=?", (row_id,)).fetchone()
        if not row:
            raise FileNotFoundError
        return json.loads(row[0])

    @staticmethod
    def _source(db, where):
        row = db.execute(
            """SELECT data FROM files JOIN objects USING(cache_key)
            WHERE side=? AND batch=? AND path=? AND digest=?""",
            tuple(where[k] for k in ("side", "batch", "path", "digest")),
        ).fetchone()
        if not row or sha256(row[0]).hexdigest() != where["digest"]:
            raise Busy("文件摘要不一致，请重新导入")
        return row[0]

    def preview(self, row_id, pos):
        with self.snapshot() as db:
            q = self._row(db, row_id)
            if not 0 <= pos < len(q["candidates"]):
                raise FileNotFoundError
            left = q["left"]
            right = q["candidates"][pos]["right"]
            a, b = self._source(db, left), self._source(db, right)
        proof = fingerprints.verify(left["path"], a, left, right["path"], b, right)

        if not q["candidates"][pos]["checked"]:
            # Store the requested check, preserving its distinction from both
            # the automatic pass and a signed-off human review.
            self.record_check(row_id, pos, proof)

        def excerpt(data, fn):
            chunk = data[fn["first"] : fn["last"]]
            return chunk[:PREVIEW_BYTES].decode("utf-8", "replace")

        return {
            "left": excerpt(a, left),
            "right": excerpt(b, right),
            "verification": proof,
            "truncated": any(f["last"] - f["first"] > PREVIEW_BYTES for f in (left, right)),
        }

    def record_check(self, row_id, pos, proof):
        with self.connect() as db, db:
            db.execute("BEGIN IMMEDIATE")
            row = self._row(db, row_id)
            candidate = row["candidates"][pos]
            if candidate.get("checked"):
                return
            candidate.update(checked=True, verification=proof, check_mode="on_demand")
            s = json.loads(db.execute("SELECT stats FROM job").fetchone()[0])
            s["on_demand"] = s.get("on_demand", 0) + 1
            if proof and sum(bool(item.get("verification")) for item in row["candidates"]) == 1:
                s["verified"] += 1
            db.execute("UPDATE results SET doc=? WHERE id=?", (dump(row), row_id))
            db.execute("UPDATE job SET stats=?", (dump(s),))

    def rerank(self, row_id):
        from . import rerank

        with self.snapshot() as db:
            q = self._row(db, row_id)

            def content(f):
                return self._source(db, f)[f["first"] : f["last"]]

            left = content(q["left"])
            rights = [content(c["right"]) for c in q["candidates"]]
        return rerank.rank(left, rights)

    @staticmethod
    def write_coverage(db, stream):
        counts = Counter()
        stream.write('{"items":[')
        for item in _coverage_rows(db):
            stream.write(("," if counts["all"] else "") + dump(item))
            counts["all"] += 1
            counts.update(item["reasons"])
        stream.write('],"counts":' + dump(counts) + ',"total":' + str(counts["all"]) + "}")

    def coverage(self, offset=0, limit=20, q="", reason="all"):
        """Filter before paging. Counts are groups for each applicable reason."""
        if offset < 0 or not 1 <= limit <= 100 or (reason != "all" and reason not in _REASONS):
            raise ValueError("覆盖清单分页或筛选条件无效")
        needle = q.strip().casefold()
        total, items, counts = 0, [], Counter()
        with self.snapshot() as db:
            for item in _coverage_rows(db):
                if needle and not (
                    needle in (item["digest"] or "")
                    or needle in item["reason"].casefold()
                    or any(needle in issue.casefold() for issue in item.get("issues", []))
                    or any(
                        needle in loc[field].casefold()
                        for loc in item["locations"]
                        for field in ("path", "batch")
                    )
                ):
                    continue
                counts["all"] += 1
                counts.update(item["reasons"])
                if reason != "all" and reason not in item["reasons"]:
                    continue
                if offset <= total < offset + limit:
                    items.append(item)
                total += 1
        return {"items": items, "total": total, "counts": dict(counts)}

    def page(self, offset, limit, q="", status="all"):
        with self.snapshot() as db:
            needle = q.strip().casefold()
            if not needle and status == "all":
                return {
                    "total": db.execute("SELECT count(*) FROM results").fetchone()[0],
                    "items": list(self.rows(db, limit, offset)),
                }
            # Match the named fields only. Do not match a digest, an issue
            # message, or a synthetic string spanning multiple references.
            verified = """EXISTS (SELECT 1 FROM json_each(doc,'$.candidates') AS hit
                WHERE json_type(hit.value,'$.verification')='object')"""
            condition = {
                "verified": verified,
                "empty": "json_array_length(doc,'$.candidates')=0",
                "pending": "json_array_length(doc,'$.candidates')>0 AND NOT " + verified,
                "all": "1",
            }[status]
            if needle:
                db.create_function(
                    "matches_ref",
                    3,
                    lambda *values: any(needle in value.casefold() for value in values),
                )
                condition += """ AND (matches_ref(json_extract(doc,'$.left.batch'),
                        json_extract(doc,'$.left.path'),json_extract(doc,'$.left.name'))
                    OR EXISTS (SELECT 1 FROM json_each(doc,'$.candidates') AS hit
                        WHERE matches_ref(json_extract(hit.value,'$.right.batch'),
                            json_extract(hit.value,'$.right.path'),json_extract(hit.value,'$.right.name'))))"""
            # Stream just ids to count once and avoid pulling all source locations into RAM.
            total, items = 0, []
            for (i,) in db.execute("SELECT id FROM results WHERE " + condition + " ORDER BY id"):
                if offset <= total < offset + limit:
                    items.append({"id": i, **self._row(db, i)})
                total += 1
            return {"total": total, "items": items}

    def report(self, stream, automatic=False):
        # Build a single consistent export on disk without materializing the entire case.
        with self.snapshot() as db:
            summary = self._summary(db)
            if automatic:
                # A deferred result was always unchecked and had no proof at
                # the close of the automatic pass. Recreate the original view.
                s = summary["stats"]
                s.update(verified=s["automatic_verified"], on_demand=0)
            stream.write('{"summary":' + dump(summary) + ',"files":[')
            sql = """SELECT side,batch,path,digest,size,info FROM files JOIN objects USING(cache_key)
                ORDER BY side,batch,path"""
            for n, f in enumerate(db.execute(sql)):
                stream.write(("," if n else "") + dump(dict(f) | {"info": json.loads(f["info"])}))
            stream.write('],"results":[')
            for n, result in enumerate(self.rows(db)):
                if automatic:
                    for hit in result["candidates"]:
                        if hit.get("check_mode") == "on_demand":
                            hit.update(checked=False, verification=None)
                            hit.pop("check_mode")
                stream.write(("," if n else "") + dump(result))
            stream.write('],"coverage":')
            self.write_coverage(db, stream)
            stream.write("}")

    def delete(self):
        with self.guard():
            if not self.path.is_file():
                raise FileNotFoundError
            # The index id cannot be reused by the HTTP API.
            try:
                self.path.unlink()
            except PermissionError as exc:
                raise Busy("索引仍在读取，请稍后再删除") from exc
            for suffix in ("-wal", "-shm", "-journal"):
                Path(str(self.path) + suffix).unlink(missing_ok=True)
        self.path.with_suffix(".lock").unlink(missing_ok=True)
