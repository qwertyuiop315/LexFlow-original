"""Second, separately frozen synthetic set. Written after seeing the first
holdout's boundary failure, without using the post-fix matcher. All task
families and source projects differ. The renderer and edit labels are shared.
This is a targeted confirmation, not a new blind estimate for general code.
"""

from corpus import make as original
from corpus import render

TASKS = [
    (
        "harbor",
        "mooring",
        "days=x+2; beam=y+1; berth=days*beam; base=berth*4; towing=z*9; if x>8: towing+=12; charge=base+towing; charge+17",
        "extras=17; if 8<x: extras=29; rate=4*y+4; extras+=9*z; rate*(2+x)+extras",
    ),
    (
        "harbor",
        "draft_margin",
        "depth=x*10; load=y*7; trim=z*2; margin=depth-load; margin-=trim; if margin<6: margin=6; if margin>95: margin=95; margin-6",
        "limit=10*x-2*z-7*y-6; if limit>89: limit=89; if 0>limit: limit=0; limit",
    ),
    (
        "chimney",
        "flue_area",
        "h=x+6; w=y+9; cross=h*w; air=2*h+w; gap=z+1; shaft=air*gap; cross+shaft+3",
        "span=x+6; width=y+9; both=z+1; left=width*(span+both); right=span*both*2; 3+right+left",
    ),
    (
        "chimney",
        "cowl",
        "span=x+y; overlap=z+8; cover=span*3; cover+=overlap; waste=cover%6; net=cover-waste; net*2+3",
        "length=y*3+8; length+=z+x*3; tail=length%6; 3+2*(length-tail)",
    ),
    (
        "stadium",
        "ticket_price",
        "block=x*11; row=y+5; base=block+row; if z>14: base+=31; sale=base*3; discount=sale%7; sale-discount",
        "price=15+y*3; if 14<z: price+=93; price+=33*x; remainder=price%7; price-remainder",
    ),
    (
        "stadium",
        "entry_gate",
        "north=x%5; east=y%5; outer=7*north; inner=3*east; path=inner+outer; if z<4: path+=8; if path>20: path-=10; path",
        "code=(x%5)*7+(y%5)*3; bonus=0; if 4>z: bonus=8; code+=bonus; if 20<code: code-=10; code",
    ),
    (
        "lighthouse",
        "bearing",
        "angle=x*13; wind=y*11; drift=z+90; total=angle+wind; total+=drift; north=total%360; if north>180: north=360-north; north",
        "r=11*(x+y)+2*x+90+z; r=r%360; back=360-r; if r<back: back=r; back",
    ),
    (
        "lighthouse",
        "fog_cycle",
        "blink=x+3; dark=y+7; period=blink+dark; turns=z+1; count=period*turns; if count>90: count-=13; count+blink",
        "gap=10+y+x; seconds=gap*z+gap; adjustment=x+3; if 90<seconds: adjustment-=13; seconds+adjustment",
    ),
    (
        "printer",
        "toner",
        "black=x*5; color=y*8; waste=z*2; demand=black+color; demand+=waste; if demand>92: demand+=7; remain=400-demand; remain",
        "left=400-2*z; left-=5*x; left-=8*y; if left<308: left-=7; left",
    ),
    (
        "printer",
        "folds",
        "pages=x+12; sides=pages*2; bleed=y*3; sheets=sides+bleed; spare=z%4; sheets+=spare; if sheets<42: sheets=42; sheets*5",
        "price=120+10*x+15*y; price+=5*(z%4); if 210>price: price=210; price",
    ),
    (
        "ticketing",
        "priority",
        "age=x*9; severity=y*13; extra=z%9; score=age+severity; score+=extra; bias=score%2; if bias>0: score+=1; score*3",
        "value=13*(x+y); value-=4*x; value+=z%9; odd=value&1; 3*(value+odd)",
    ),
    (
        "ticketing",
        "wait_band",
        "jobs=x+y; delay=z*4; estimate=jobs*6; estimate+=delay; if estimate<8: estimate=8; if estimate>121: estimate=121; estimate+3",
        "minutes=3+4*z+6*y+6*x; if 124<minutes: minutes=124; if 11>minutes: minutes=11; minutes",
    ),
    (
        "kettle",
        "heat_loss",
        "current=x*9; room=y*4; gap=current-room; if gap<0: gap=0; idle=z+2; loss=gap*idle; loss+room",
        "ambient=4*y; hot=9*x; if hot<ambient: hot=ambient; elapsed=2+z; ambient+elapsed*(hot-ambient)",
    ),
    (
        "kettle",
        "fill_line",
        "cups=x+1; ml=cups*25; foam=y*7; ml+=foam; ceiling=400+z; if ml>ceiling: ml=ceiling; ml+8",
        "result=408+z; volume=33+7*y+25*x; if result>volume: result=volume; result",
    ),
    (
        "hiking",
        "altitude_gain",
        "first=y-x; second=z-y; if first<0: first=0; if second<0: second=0; gain=first+second; grade=gain*11; grade+5",
        "climb=0; if x<y: climb+=y-x; if z>y: climb+=z-y; 5+11*climb",
    ),
    (
        "hiking",
        "route_split",
        "easy=x*12; hard=y*27; pause=z*5; duration=easy+hard; duration+=pause; if duration>180: duration+=22; duration+6",
        "walk=3*(4*x+9*y); stop=5*z; extra=6; if walk+stop>180: extra=28; stop+extra+walk",
    ),
    (
        "compass",
        "sector",
        "coord=x*17; angle=y*19; shift=z*3; base=coord+angle; turns=base+shift; quadrant=turns%16; if quadrant==0: quadrant=16; quadrant",
        "sector=(x+3*(y+z))&15; answer=16; if sector>0: answer=sector; answer",
    ),
    (
        "compass",
        "needle",
        "positive=x+y; correction=z*3; direction=positive*2-correction; if direction<0: direction=0-direction; value=direction*7; value+11",
        "delta=21*z-14*(x+y); if delta<0: delta=0-delta; 11+delta",
    ),
    (
        "copper",
        "resistance",
        "length=x+7; turn=y*3; wire=length+turn; factor=z+5; output=wire*factor; if output>500: output+=9; output*2",
        "result=(7+3*y+x)*(10+z*2); if 1000<result: result+=18; result",
    ),
    (
        "copper",
        "winding",
        "n=x*8; m=y*6; total=n+m; slack=z+4; total+=slack; tails=total%3; if tails>0: total+=3-tails; total+2",
        "sum=2*(4*x+3*y)+4+z; pad=3-sum%3; if pad==3: pad=0; 2+sum+pad",
    ),
]


def make(*args):
    return {**original(*args), "split": "confirmation"}


def cases():
    for i, (project, family, program, alt) in enumerate(TASKS):
        peer_project, _, peer, other = TASKS[i ^ 1]
        assert peer_project == project
        for lang in ("c", "py"):
            n = program.count("; ") + 1
            clean = render(lang, program)
            renamed = render(lang, program, True)
            alternate = render(lang, alt)
            at = 1 + i % (n - 2)
            inserted = render(lang, program, True, [at])
            for kind, a, b in [
                ("rename", clean, renamed),
                ("insert", clean, inserted),
                ("delete", render(lang, program, False, [n - at]), renamed),
                ("two_gaps", clean, render(lang, program, True, [2, n - 2])),
                ("constant", clean, render(lang, program, True, change=True)),
                ("same_task", clean, alternate),
                ("other_task", clean, render(lang, other if i % 2 else peer)),
                ("other_form", alternate if i % 2 else clean, render(lang, other)),
            ]:
                yield make(project, family, lang, kind, a, b)
            yield make(project, family, lang, "upstream_exact", clean, renamed, clean)
            yield make(project, family, lang, "upstream_gap", clean, inserted, clean)
