from inspect import getsource
from itertools import product

import pytest

from app.services.software_p7 import logic


def inversions(values):
    count = 0
    for i, value in enumerate(values):
        for other in values[i + 1 :]:
            if value > other:
                count += 1
    return count


def sorted_inversions(values):
    from bisect import bisect_right

    ordered = []
    total = 0
    for n in values:
        pos = bisect_right(ordered, n)
        total += len(ordered) - pos
        ordered.insert(pos, n)
    return total


def zero_ranges(values):
    total = 0
    for i in range(len(values)):
        for j in range(i + 1, len(values) + 1):
            total += sum(values[i:j]) == 0
    return total


def prefix_ranges(values):
    seen = {0: 1}
    prefix = count = 0
    for item in values:
        prefix += item
        count += seen.get(prefix, 0)
        seen[prefix] = seen.get(prefix, 0) + 1
    return count


def longest_run(values):
    from itertools import groupby

    lengths = [sum(1 for _ in group) for _, group in groupby(values)]
    return max(lengths, default=0)


def scan_run(values):
    longest = current = 0
    previous = None
    for item in values:
        current = current + 1 if item == previous else 1
        previous = item
        longest = max(current, longest)
    return longest


@pytest.mark.parametrize(
    "left,right",
    [
        (inversions, sorted_inversions),
        (zero_ranges, prefix_ranges),
        (longest_run, scan_run),
    ],
)
def test_equivalent_outputs_distinct_expressions(left, right):
    for size in range(7):
        for values in product((-1, 0, 1), repeat=size):
            assert left(values) == right(values)
    inputs = [(f.__name__ + ".py", getsource(f).encode()) for f in (left, right)]
    result = logic.analyze(inputs, True)["expression"]
    assert not result["partial"] and not result["pairs"]
    for source in inputs:
        assert logic.analyze([source, source], True)["expression"]["pairs"]


def test_java_type_binding_and_legacy_replay():
    source = b'class A { User fetch(String key) { User item = User.find(key).orElseThrow(() -> new Error("unknown",key)); return item.read(key).update(key); } }'
    other = source.replace(b"User.find", b"_0x1111.run").replace(b"item", b"_0x3333")
    inputs = [("A.java", source), ("B.java", other)]
    old = logic.analyze(inputs, True, range_version="ranges-v1")["expression"]
    assert not old["pairs"] and "idiom" not in old["filters"]
    new = logic.analyze(inputs, True, range_version="ranges-v2")["expression"]
    assert new["version"] == "ranges-v2" and new["pairs"]
    assert not logic.analyze([*inputs, inputs[0]], True)["expression"]["pairs"]


def test_swap_is_only_filtered_when_entire_method_is_idiomatic():
    source = (
        b"class A { void f(int[] a,int x,int y){int tmp=a[x];a[x]=a[y];a[y]=tmp;} }"
    )
    result = logic.analyze([("A.java", source)] * 2, True)["expression"]
    assert result["filters"]["idiom"] and not result["pairs"]
    extended = source.replace(b"=tmp;", b"=tmp;audit(a,x,y);")
    assert logic.analyze([("A.java", extended)] * 2, True)["expression"]["pairs"]
