"""Fresh synthetic controls after freezing the v4 statement-boundary guard.

Small integers only. Each alternative uses an algebraically equivalent formula.
As in the original corpus, we parse sources but never execute their contents.
"""

from corpus import make, render

TASKS = [
    (
        "glaze",
        "surface_cost",
        "top=x*y; rim=x+y; bevel=rim*3; area=top+bevel; cost=area*z; cost+8",
        "width=x+3; height=y+3; area=width*height-9; 8+z*area",
    ),
    (
        "quarry",
        "two_trips",
        "out=x+z; back=y+z; fee=out*5; charge=back*4; subtotal=fee+charge; subtotal-16",
        "rate=z*9; weight=4*(x+y); x+weight+rate-16",
    ),
    (
        "turnstile",
        "queue_time",
        "slow=x*13; fast=y*5; waiting=slow+fast; cost=waiting*z; rebate=y*z; cost-rebate",
        "factor=4*y+13*x; factor*z",
    ),
    (
        "vineyard",
        "yield",
        "a=x-3; b=y-2; crop=a*b; damage=z*4; net=crop-damage; net+10",
        "crop=x*y; loss=2*x+3*y+4*z; crop+16-loss",
    ),
    (
        "tuning",
        "pitch_error",
        "low=x-y; high=y-z; spread=low+high; scaled=spread*spread; energy=scaled+15; energy+y",
        "d=z-x; d*d+y+15",
    ),
    (
        "webbing",
        "load",
        "cross=x*2; ribs=y+3; weight=cross*ribs; base=z*y; total=weight+base; total+x",
        "band=2*x+z; y*band+7*x",
    ),
    (
        "torchlight",
        "brightness",
        "direct=x*7; shade=y*3; glow=direct-shade; gain=glow*z; boost=x*z; boost+gain",
        "gain=8*x-3*y; z*gain",
    ),
    (
        "fountain",
        "flow",
        "left=x*z; right=y*z; loss=z*3; amount=left+right; effective=amount-loss; effective*4",
        "pipes=x+y-3; pipes*(4*z)",
    ),
    (
        "tramline",
        "rush_price",
        "adults=x*9; kids=y*4; base=adults+kids; stops=z+1; total=base*stops; total-2",
        "unit=9*x+4*y; unit+unit*z-2",
    ),
    (
        "trolley",
        "fare",
        "first=x*8; other=y*4; fare=first+other; gross=fare+z; if z>12: gross+=5; gross-9",
        "price=z-9; if 12<z: price+=5; 4*(y+2*x)+price",
    ),
    (
        "hangar",
        "clearance",
        "lowest=x; if y<x: lowest=y; adjusted=lowest-z; safe=adjusted*3; safe+17",
        "chosen=y; if x<y: chosen=x; 17+3*chosen-3*z",
    ),
    (
        "ribbon",
        "wrap",
        "width=x+1; length=y+5; loop=width+length; side=loop*2; extra=z*3; side+extra",
        "ties=12+3*z; ties+2*(y+x)",
    ),
]


def cases():
    for i, (project, family, program, alternative) in enumerate(TASKS):
        for lang in ("c", "py"):
            clean = render(lang, program)
            renamed = render(lang, program, True)
            alt = render(lang, alternative)
            neighbor = render(lang, TASKS[(i + 1) % len(TASKS)][2])
            other = render(lang, TASKS[(i + 1) % len(TASKS)][3])
            at = 1 + i % (len(program.split("; ")) - 1)
            added = render(lang, program, True, [at])
            for kind, a, b, base in [
                ("rename", clean, renamed, None),
                ("insert", clean, added, None),
                ("delete", render(lang, program, False, [at]), renamed, None),
                ("two_gaps", clean, render(lang, program, True, [1, 3]), None),
                ("constant", clean, render(lang, program, True, change=True), None),
                ("same_task", clean, alt, None),
                ("other_task", clean, neighbor, None),
                ("other_form", clean, other, None),
                ("alternative_a", alt, neighbor, None),
                ("alternative_b", alt, other, None),
                ("upstream_exact", clean, renamed, clean),
                ("upstream_gap", clean, added, clean),
            ]:
                yield {**make(project, family, lang, kind, a, b, base), "split": "audit"}
