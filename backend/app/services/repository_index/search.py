"""Case-local, disk-backed *candidate* retrieval; never a finding of copying.

Call prepare() after refreshing all files, before querying A. The owner of the
connection controls the transaction. No raw source, global cache or filesystem
access is needed. Fingerprints vote once per function, not once per occurrence.
"""

import re

# A hard limit on the combined A + B postings per fingerprint also bounds the
# join before materialising path aliases. Cap the TOTAL expansion per query
# separately. Do not silently pass discarded comparisons off as negative results.
MAX_DF = 128
MAX_EXPANSION = 4096
MAX_RETURNED = 50
MAX_FINGERPRINTS = 512
HEX = re.compile("[0-9a-f]{32}")
VERSION = "function-dice-v2-content"


def create(db):
    # executescript would implicitly commit the outer transaction.
    for sql in (
        """CREATE TABLE IF NOT EXISTS ri_functions(
            id INTEGER PRIMARY KEY, cache_key TEXT NOT NULL, ordinal INTEGER NOT NULL,
            name TEXT NOT NULL, start INTEGER, end INTEGER, first INTEGER, last INTEGER,
            truncated INTEGER NOT NULL, UNIQUE(cache_key, ordinal))""",
        """CREATE TABLE IF NOT EXISTS ri_postings(
            fn INTEGER NOT NULL, fp BLOB NOT NULL, line INTEGER, token INTEGER,
            PRIMARY KEY(fn, fp)) WITHOUT ROWID""",
        "CREATE INDEX IF NOT EXISTS ri_inverse ON ri_postings(fp, fn)",
        "CREATE INDEX IF NOT EXISTS ri_paths ON files(cache_key, side, path, batch)",
        """CREATE TABLE IF NOT EXISTS ri_owner(
            fn INTEGER PRIMARY KEY, a INTEGER, b INTEGER, u INTEGER)""",
        """CREATE TABLE IF NOT EXISTS ri_df(
            fp BLOB PRIMARY KEY, weight INTEGER, fanout INTEGER, upstream INTEGER
        ) WITHOUT ROWID""",
        """CREATE TABLE IF NOT EXISTS ri_mass(
            fn INTEGER PRIMARY KEY, total INTEGER, hot INTEGER, upstream INTEGER,
            expansions INTEGER)""",
    ):
        db.execute(sql)


def remove(db, cache_key: str):
    """Delete parsed data only when all references to the key have gone."""
    db.execute(
        """DELETE FROM ri_postings WHERE fn IN
                  (SELECT id FROM ri_functions WHERE cache_key=?)""",
        (cache_key,),
    )
    db.execute("DELETE FROM ri_functions WHERE cache_key=?", (cache_key,))


def index(db, cache_key: str, functions: list[dict]):
    """Replace a parse atomically within the caller's transaction."""
    remove(db, cache_key)
    for ordinal, fn in enumerate(functions):
        marks = fn["fingerprints"]
        clipped = len(marks) > MAX_FINGERPRINTS
        fid = db.execute(
            """INSERT INTO ri_functions(cache_key,ordinal,name,start,end,first,last,truncated)
               VALUES(?,?,?,?,?,?,?,?)""",
            (
                cache_key,
                ordinal,
                fn["name"],
                fn["start"],
                fn["end"],
                fn["first"],
                fn["last"],
                int(fn["truncated"] or clipped),
            ),
        ).lastrowid
        distinct = {}
        for fp, line, offset in marks[:MAX_FINGERPRINTS]:
            # The normal extractor sends canonical lower-case 128-bit digests.
            # A TEXT test key and a BLOB digest are distinct SQLite values.
            key = bytes.fromhex(fp) if HEX.fullmatch(fp) else fp
            pos = (offset, line)
            if key not in distinct or pos < distinct[key]:
                distinct[key] = pos
        db.executemany(
            "INSERT INTO ri_postings(fn,fp,line,token) VALUES(?,?,?,?)",
            ((fid, key, line, offset) for key, (offset, line) in distinct.items()),
        )


def prepare(db, *, by_content=False):
    """Recompute the whole case's live frequencies, independently of batch IDs.

    A and B are separate projects. The larger of their two document frequencies
    drives the inverse-frequency weight. Thus a template ubiquitous on only one
    side still has little influence. Production indexes count aliases once
    per parse and project. Keep path weighting for legacy standalone callers.
    A single known upstream occurrence suppresses the key.
    """
    for table in ("ri_mass", "ri_df", "ri_owner"):
        db.execute(f"DELETE FROM {table}")
    count = "max" if by_content else "sum"
    db.execute(
        f"""WITH refs AS (
               SELECT cache_key, {count}(side='A') AS a, {count}(side='B') AS b, max(side='U') AS u
               FROM files GROUP BY cache_key
           )
           INSERT INTO ri_owner
           SELECT f.id, refs.a, refs.b, refs.u
           FROM refs CROSS JOIN ri_functions f ON f.cache_key=refs.cache_key"""
    )
    # An ordered covering-index walk, not a scan per query fingerprint.
    db.execute(
        """INSERT INTO ri_df
           SELECT p.fp,
               CASE WHEN max(o.u)>0 OR sum(o.a + o.b)>? THEN 0
                    ELSE 1000000 / (1 + max(sum(o.a), sum(o.b))) END,
               CASE WHEN sum(o.b)>0 THEN sum(o.a + o.b) ELSE 0 END,
               max(o.u)>0
           FROM ri_postings p INDEXED BY ri_inverse
           CROSS JOIN ri_owner o ON o.fn=p.fn
           GROUP BY p.fp""",
        (MAX_DF,),
    )
    db.execute(
        """INSERT INTO ri_mass
           SELECT p.fn, sum(d.weight), sum(d.weight=0 AND d.upstream=0),
                  sum(d.upstream), sum(CASE WHEN d.weight>0 THEN d.fanout ELSE 0 END)
           FROM ri_postings p CROSS JOIN ri_df d ON d.fp=p.fp GROUP BY p.fn"""
    )


# The running sum ensures that expensive postings are never even expanded,
# rather than imposing a LIMIT only after a large join. No tie uses row IDs.
_RANK = """
WITH seeds AS MATERIALIZED (
    SELECT p.fp, d.weight,
           sum(d.fanout) OVER (ORDER BY d.fanout, p.fp) AS cost
    FROM ri_postings p CROSS JOIN ri_df d ON d.fp=p.fp
    WHERE p.fn=? AND d.weight>0 AND d.fanout>0
), hits AS MATERIALIZED (
    SELECT target.fn, sum(s.weight) AS intersection, count(*) AS shared
    FROM seeds s
    CROSS JOIN ri_postings target INDEXED BY ri_inverse ON target.fp=s.fp
    CROSS JOIN ri_owner owner ON owner.fn=target.fn
    WHERE s.cost<=? AND owner.b>0 GROUP BY target.fn
)
SELECT f.*, b.id AS file_id, h.shared, m.hot,
       2.0*h.intersection / (? + m.total) AS score
FROM hits h
CROSS JOIN ri_mass m ON m.fn=h.fn
CROSS JOIN ri_functions f ON f.id=h.fn
{file_join}
ORDER BY score DESC, h.shared DESC, b.path, b.batch, f.first, f.last, f.name, f.ordinal
LIMIT ?
"""
_CANDIDATES = _RANK.format(
    file_join="CROSS JOIN files b INDEXED BY ri_paths ON b.cache_key=f.cache_key AND b.side='B'"
)
_REPRESENTATIVES = _RANK.format(
    file_join="""CROSS JOIN files b ON b.id=(
        SELECT id FROM files INDEXED BY ri_paths WHERE cache_key=f.cache_key AND side='B'
        ORDER BY path,batch LIMIT 1)"""
)


def _rank(db, fn, limit, by_content):
    hits = db.execute(
        _REPRESENTATIVES if by_content else _CANDIDATES,
        (fn["id"], MAX_EXPANSION, fn["total"], limit + 1),
    ).fetchall()
    if by_content and len(hits) < limit:
        # Only spare slots may show aliases for backward-compatible previews.
        # A large group belongs exclusively in the full location inventory.
        for hit in tuple(hits):
            aliases = db.execute(
                """SELECT id FROM files WHERE cache_key=? AND side='B'
                   ORDER BY path,batch LIMIT ? OFFSET 1""",
                (hit["cache_key"], limit - len(hits) + 1),
            ).fetchall()
            if len(aliases) <= limit - len(hits):
                hits.extend(dict(hit, file_id=row[0]) for row in aliases)
            if len(hits) == limit:
                break
    return hits


def _function(row):
    return {
        "name": row["name"],
        "start": row["start"],
        "end": row["end"],
        "first": row["first"],
        "last": row["last"],
        "truncated": bool(row["truncated"]),
    }


def query(db, file_id: int, limit: int = 10, *, by_content=False) -> list[dict]:
    """Rank B candidates for each A function by weighted binary Dice in [0,1]."""
    if not 1 <= limit <= MAX_RETURNED:
        raise ValueError(f"候选数应在 1 到 {MAX_RETURNED} 之间")
    functions = db.execute(
        """SELECT f.*, m.total, m.hot, m.upstream, m.expansions
           FROM files a CROSS JOIN ri_functions f ON f.cache_key=a.cache_key
           LEFT JOIN ri_mass m ON m.fn=f.id
           WHERE a.id=? AND a.side='A' ORDER BY f.ordinal""",
        (file_id,),
    )
    result = []
    for fn in functions:
        issues = []
        candidates = []
        if fn["truncated"]:
            issues.append("A 侧函数指纹已截断")
        if fn["hot"]:
            issues.append("过于常见的模板指纹未展开")
        if fn["total"] is None:
            issues.append("无可用于检索的函数指纹")
        if fn["expansions"]:
            if fn["expansions"] > MAX_EXPANSION:
                issues.append("已达到倒排表展开预算，仅核对较少出现的指纹")
            hits = _rank(db, fn, limit, by_content)
            if len(hits) > limit:
                issues.append(f"仅列出排名前 {limit} 的候选")
            hits = hits[:limit]
            if any(b["truncated"] for b in hits):
                issues.append("部分 B 侧候选的函数指纹已截断")
            if any(b["hot"] for b in hits):
                issues.append("部分 B 侧候选含未展开的模板指纹")
            candidates = [
                {
                    "file_id": b["file_id"],
                    "function": _function(b),
                    "score": round(b["score"], 9),
                    "shared": b["shared"],
                }
                for b in hits
            ]
        result.append(
            {
                "function": _function(fn),
                "candidates": candidates,
                "partial": bool(issues),
                "issues": issues,
                "upstream": fn["upstream"] or 0,
                "hot": fn["hot"] or 0,
            }
        )
    return result
