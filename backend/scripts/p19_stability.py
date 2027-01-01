"""P19.1 metamorphic checks for a frozen-vote selector, without benchmark labels."""

from itertools import permutations
from string import ascii_letters, digits

from scripts.p17_bench import validate
from scripts.p17_predict import KEYS

_FULLWIDTH = {ord(c): ord(c) + 0xFEE0 for c in ascii_letters + digits}


def _validate_rows(rows):
    if not rows:
        raise ValueError("缺少待复算题面。")
    seen = set()
    for row in rows:
        if (
            not isinstance(row, dict)
            or set(row) != {"id", "focus", "evidence"}
            or not isinstance(row["evidence"], dict)
            or set(row["evidence"]) - {"L1"} != set(KEYS)
            or not all(
                isinstance(t, str) and t.strip()
                for t in (row["id"], row["focus"], *row["evidence"].values())
            )
            or row["id"] in seen
        ):
            raise ValueError("需要不含标注、题号唯一且含五条材料的题面。")
        seen.add(row["id"])


def check(rows, decide, *, fullwidth=True):
    """Replay 120 orders (identity included) plus one changed-width input when applicable.

    The callback receives fresh unlabeled rows. Only the selection is replayed. The
    fullwidth check changes ASCII letters and digits in the focus and evidence text,
    preserving source ids and the optional L1 catalog entry.
    """
    _validate_rows(rows)
    changed = {}
    width_cases = 0
    width_changed = []
    answered = 0
    total = 0
    for row in rows:
        uid = row["id"]
        source = row["evidence"]
        reference = None
        for order in permutations(KEYS):
            mapping = dict(zip(KEYS, order, strict=True))
            values = {k: source[v] for k, v in mapping.items()}
            if "L1" in source:
                values["L1"] = source["L1"]
            votes = validate(row, decide({**row, "evidence": values}))
            for side in ("support", "oppose"):
                votes[side] = sorted(mapping[k] for k in votes[side])
            total += 1
            if reference is None:
                reference = votes
                answered += not votes["abstain"]
            elif votes != reference:
                changed[uid] = changed.get(uid, 0) + 1
        if fullwidth:
            widened = {
                **row,
                "focus": row["focus"].translate(_FULLWIDTH),
                "evidence": {
                    k: v.translate(_FULLWIDTH) if k != "L1" else v for k, v in source.items()
                },
            }
            if widened != row:
                width_cases += 1
                if validate(row, decide(widened)) != reference:
                    width_changed.append(uid)
    return {
        "cases": len(rows),
        "answered": answered,
        "permutations": total,
        "changed": sum(changed.values()),
        "changed_by_case": changed,
        "fullwidth_cases": width_cases,
        "fullwidth_changed": width_changed,
        "stable": not changed and not width_changed,
    }
