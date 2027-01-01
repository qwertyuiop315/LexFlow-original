"""Synthetic, non-executable P0 fixtures. No source is pulled from a repository.

Each row gives a project, task family and two hand-written formulations of
that task. The notation is a sequence of integer assignments followed by a
result. The reference domain is x,y,z in 0..30. Only the renderer below
creates C and Python source. Both formulations and languages stay in the
same split. Different formulations are controls, not assertions about
authorship of independently collected real code.
"""

import hashlib
import json
import re
from collections import defaultdict

DEV = {"bakery", "raster", "rail", "board", "lantern"}

# Project, task, reference formulation, separately written alternative.
TASKS = [
    (
        "bakery",
        "batch_cost",
        "dough=x*7+y; filling=y*3+z; batch=dough+filling; tax=batch*2; batch+tax+5",
        "eggs=12*y; flour=x*21; subtotal=eggs+flour; z*3+5+subtotal",
    ),
    (
        "bakery",
        "leftovers",
        "trays=x+3; stocked=trays*8; sold=y+z*2; spare=stocked-sold; spare+4",
        "result=28; result-=2*z; result+=x*8; result-y",
    ),
    (
        "raster",
        "row_offset",
        "pitch=x*4; stride=pitch+8; start=y*stride; pixel=z*4; start+pixel",
        "cells=2*y; cells+=x*y; cells+=z; 4*cells",
    ),
    (
        "raster",
        "pack_channels",
        "red=x&31; green=y&31; blue=z&31; high=red<<10; low=green<<5; high|low|blue",
        "color=x; color*=32; color+=y; color*=32; z+color",
    ),
    (
        "rail",
        "platform_time",
        "early=x+12; late=y+5; wait=early-late; if wait<0: wait=0; wait+z*2",
        "value=z*2; gap=x-y+7; if gap>0: value+=gap; value",
    ),
    (
        "rail",
        "carriages",
        "front=x*17; middle=y*19; rear=z*23; seats=front+middle; seats+rear-6",
        "base=x+y+z; extra=y+3*z; full=17*base; full+2*extra-6",
    ),
    (
        "board",
        "edge_distance",
        "left=x-y; if left<0: left=0-left; above=z-y; if above<0: above=0-above; left+above",
        "a=y-x; b=y-z; if x>y: a=x-y; if z>y: b=z-y; b+a",
    ),
    (
        "board",
        "square_sum",
        "width=x+2; height=y+3; area=width*height; border=2*width+2*height; area+border+z",
        "outer=(4+x)*(5+y); inner=outer-4; inner+z",
    ),
    (
        "lantern",
        "fade",
        "power=x*8; cost=y*3; rest=power-cost; if rest<z: rest=z; rest+1",
        "light=1+z; delta=8*x-z-3*y; if delta>0: light+=delta; light",
    ),
    (
        "lantern",
        "pulse",
        "low=x%7; high=y%7; cycle=low+high; offset=cycle*3; (offset+z)%7",
        "ticks=x+y; ticks+=ticks*2; ticks+=z; ticks%7",
    ),
    (
        "parcel",
        "shipping",
        "boxes=x+1; weight=boxes*y; fee=weight*9; minimum=z+14; if fee<minimum: fee=minimum; fee",
        "actual=9*y; actual+=x*actual; floor=z+14; if floor>actual: actual=floor; actual",
    ),
    (
        "parcel",
        "volume",
        "length=x+1; width=y+2; height=z+3; floor=length*width; walls=floor*height; walls+floor",
        "piece=4+z; pair=2*piece+y*piece; pair*x+pair",
    ),
    (
        "tide",
        "level",
        "above=x-y; below=y-z; peak=above; if below>peak: peak=below; peak*4+3",
        "crest=4*(y-z); rising=4*x-4*y; if rising>crest: crest=rising; 3+crest",
    ),
    (
        "tide",
        "window",
        "current=x*4; prev=y*3; older=z*2; total=current+prev; total+=older; total%11",
        "base=x+y+z; scaled=base*3; scaled-=z; (x+scaled)%11",
    ),
    (
        "mint",
        "change",
        "paid=x*25; notes=y*5; coins=paid+notes; due=z+31; diff=coins-due; if diff<0: diff=0; diff",
        "balance=0; cash=5*(5*x+y); bill=31+z; if bill<cash: balance=cash-bill; balance",
    ),
    (
        "mint",
        "rolls",
        "ones=x%10; fives=y%10; tens=z%10; loose=ones+fives; loose+=tens; loose%10",
        "count=z; count+=x; count+=y; count%10",
    ),
    (
        "quilt",
        "diagonal",
        "a=x*x; b=y*y; c=z*z; square=a+b+c; length=x+y+z; length*length-square+4",
        "left=x*y; right=(y+x)*z; 2*(right+left+2)",
    ),
    (
        "quilt",
        "seam",
        "width=x+5; length=y+5; border=width*2+length*2; cut=z*3; border-cut+11",
        "edges=2*(x+y); edges+=31; edges-=3*z; edges",
    ),
    (
        "orchard",
        "harvest",
        "apples=x*13; pears=y*7; crop=apples+pears; loss=crop%5; crop-loss+z",
        "weight=7*(x+y); weight+=6*x; extra=z-weight%5; extra+weight",
    ),
    (
        "orchard",
        "spacing",
        "n=x+1; span=y*2; gaps=n-1; space=gaps*span; padding=z*2; space+padding+7",
        "pair=x*y; pair+=z; pair*=2; 7+pair",
    ),
    (
        "switches",
        "toggle_mask",
        "a=x^y; b=y^z; toggled=a^b; visible=toggled&15; visible|32",
        "low=15&z; low^=x&15; 32+low",
    ),
    (
        "switches",
        "flags",
        "first=x&7; middle=y&7; last=z&7; field=first|(middle<<3); field|(last<<6)",
        "bits=z%8; bits*=8; bits+=y%8; 8*bits+x%8",
    ),
    (
        "meter",
        "allowance",
        "budget=x*6; used=y*4; left=budget-used; if left<0: left=0; if left>z: left=z; left",
        "value=2*(3*x-2*y); if z<value: value=z; if value<0: value=0; value",
    ),
    (
        "meter",
        "tariff",
        "unit=x+7; subtotal=unit*y; flat=z+19; due=subtotal+flat; if y>8: due+=6; due",
        "fee=19; if 8<y: fee=25; fee+=z; fee+=7*y; x*y+fee",
    ),
    (
        "mosaic",
        "offset",
        "tiles=x*y; row=tiles+z; odd=row%2; offset=row*5; if odd>0: offset+=3; offset",
        "index=z+y*x; pad=(index&1)*3; pad+5*index",
    ),
    (
        "mosaic",
        "outline",
        "wide=x*2+1; tall=y*2+1; inner=wide*tall; outer=(wide+z)*(tall+z); outer-inner",
        "rim=2*(x+y+1); rim+=z; rim*z",
    ),
    (
        "ledger",
        "running_total",
        "start=x*12; debits=y*8; credit=z*5; account=start-debits; account+=credit; account*3+2",
        "net=3*x-2*y; net*=12; net+=15*z; 2+net",
    ),
    (
        "ledger",
        "reserve",
        "gross=x+y+z; reserve=gross%13; available=gross-reserve; units=available*2; units+y",
        "both=z+x; both+=y; offset=y-2*(both%13); 2*both+offset",
    ),
    (
        "signal",
        "energy",
        "a=x-y; b=y-z; first=a*a; second=b*b; cost=first+second; cost*3+7",
        "square=x*x+z*z; cross=y*(x+z-y); square-=2*cross; 7+3*square",
    ),
    (
        "signal",
        "blend",
        "near=x*5; far=z*3; mid=y*2; mixed=near+mid+far; bias=x+z; mixed-bias+9",
        "sum=x+y+z; sum+=x; sum*=2; 9+sum",
    ),
]

LEXEME = re.compile(rb"[a-zA-Z_]\w*|\d+|<<|>>|[-+*^%&|]=|[!=<>]=|\S")
ID = re.compile(r"\b[a-zA-Z_]\w*\b")


def render(language, program, renamed=False, trace_at=(), change=False):
    """Map an edit script to source bytes and token labels, without calling LexFlow."""
    c = language == "c"
    names = {"x": "argx", "y": "argy", "z": "argz"} if renamed else {}
    prefix = "int calc(int x, int y, int z)\n{" if c else "def calc(x, y, z):"
    parts = [("", prefix)]
    lines = program.split("; ")
    used = {"x", "y", "z"}
    for i, statement in enumerate(lines):
        if i in trace_at:
            parts.append(("insert", f"trace({'x' if i % 2 else 'y'})" + (";" if c else "")))
        if i == len(lines) - 1:
            statement = "return " + statement
        elif statement.startswith("if "):
            if c:
                condition, effect = statement[3:].split(": ")
                statement = f"if ({condition}) {effect}"
        else:
            name = ID.match(statement)[0]
            if name not in used:
                used.add(name)
                if c:
                    statement = "int " + statement
                if renamed:
                    names[name] = f"item{len(used)}"
        parts.append(("", statement + (";" if c else "")))
    if c:
        parts.append(("", "}"))

    def rename(line):
        return ID.sub(lambda m: names.get(m[0], m[0]), line)

    source = bytearray()
    spans = []
    for i, (tag, fragment) in enumerate(parts):
        fragment = rename(fragment)
        if i and fragment != "}":
            fragment = "    " + fragment
        if change and i:
            literal = re.search(r"\b\d+\b", fragment)
            if literal:
                replacement = str(int(literal[0]) + 1)
                start = len(source) + literal.start()
                spans.append(("change", start, start + len(replacement)))
                fragment = fragment[: literal.start()] + replacement + fragment[literal.end() :]
                change = False
        if tag:
            spans.append((tag, len(source), len(source) + len(fragment)))
        source.extend((fragment + "\n").encode())
    assert not change
    return source.decode(), spans


def lex(source, language):
    """Byte offsets for this corpus' restricted ASCII syntax, body only."""
    raw = source.encode()
    start = raw.index(b"{" if language == "c" else b"\n")
    return [m.span() for m in LEXEME.finditer(raw, start)]


def make(project, family, lang, kind, left, right, base=None):
    labels = []
    positive = kind in {"rename", "insert", "delete", "two_gaps", "constant"}
    for source, edits in (left, right):
        tags = []
        for a, b in lex(source, lang):
            tag = next((name for name, lo, hi in edits if lo <= a and b <= hi), None)
            tags.append(tag or ("match" if positive else "other"))
        labels.append(tags)
    if kind == "constant":
        labels[0][labels[1].index("change")] = "change"
    if positive:
        assert labels[0].count("match") == labels[1].count("match")
    return {
        "id": f"{project}/{family}/{lang}/{kind}",
        "split": "dev" if project in DEV else "holdout",
        "lang": lang,
        "kind": kind,
        "group": "positive" if positive else "upstream" if base else "control",
        "inputs": [left[0], right[0]] + ([base[0]] if base else []),
        "labels": labels,
    }


def cases():
    for i, (project, family, source, alt) in enumerate(TASKS):
        peer_project, _, peer, other = TASKS[i ^ 1]
        assert project == peer_project
        for language in ("c", "py"):
            n = source.count("; ") + 1
            clean = render(language, source)
            renamed = render(language, source, True)
            inserted = render(language, source, True, [n // 2])
            removed = render(language, source, False, [n // 2])
            two = render(language, source, True, [1, n - 2])
            alternative = render(language, alt)
            controls = [
                ("same_task", clean, alternative),
                ("other_task", clean, render(language, other if i % 2 else peer)),
                ("other_form", alternative if i % 2 else clean, render(language, other)),
            ]
            for kind, a, b in [
                ("rename", clean, renamed),
                ("insert", clean, inserted),
                ("delete", removed, renamed),
                ("two_gaps", clean, two),
                ("constant", clean, render(language, source, True, change=True)),
                *controls,
            ]:
                yield make(project, family, language, kind, a, b)
            yield make(project, family, language, "upstream_exact", clean, renamed, clean)
            yield make(project, family, language, "upstream_gap", clean, inserted, clean)


def frozen_manifest(generate=cases):
    """Digest labels together with sources; a changed generator must not silently rescore."""
    groups = defaultdict(list)
    for row in generate():
        groups[row["id"].split("/")[0]].append(row)
    return {
        project: {
            "split": items[0]["split"],
            "pairs": len(items),
            "sha256": hashlib.sha256(
                json.dumps(items, sort_keys=True, separators=(",", ":")).encode()
            ).hexdigest(),
        }
        for project, items in sorted(groups.items())
    }
