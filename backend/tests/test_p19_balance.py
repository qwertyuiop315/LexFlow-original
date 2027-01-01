import re
from collections import Counter

import pytest

from scripts import p19_data


@pytest.mark.parametrize("split,n", [("train", 16), ("dev", 4)])
def test_amount_and_date_shortcuts_balanced(split, n):
    higher = Counter()
    cross = Counter()
    for row in p19_data.rows():
        if row["split"] != split:
            continue
        if row["error_kind"] == "fact":
            good, bad = (int(re.search(r"(\d+)元", row[k])[1]) for k in ("chosen", "rejected"))
            assert good != bad
            higher[good > bad] += 1
        if row["error_kind"] == "sequence":
            first, last = sorted(
                (int(m), int(d)) for m, d in re.findall(r"(\d+)月(\d+)日", row["prompt"])
            )
            cross[first[0] != last[0]] += 1
            assert (first[0] != last[0]) == (first[1] > last[1])
    assert higher == cross == {False: n // 2, True: n // 2}
