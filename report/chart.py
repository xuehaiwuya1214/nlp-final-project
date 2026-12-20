"""Editable scientific figures, regenerated exclusively from published study blocks."""
from __future__ import annotations

from decimal import Decimal, ROUND_HALF_UP
import json
import math
from pathlib import Path
from statistics import fmean

from art import Art, BLUE, TEAL, RUST, MUTED, INK, LINE, PALE, GRAY, SAND, PLUM

DATA = Path(__file__).resolve().parents[1]/"results"/"study"
CASES = ("students", "league", "hound")
WORK = ("三个学生", "红发会", "猎犬")
COMPS = dict(prior="早期版", live="改进前", bookworld="BookWorld", evolving="EvolvingWorld")
TRACKS = ("script", "dialogue", "volume")
COLORS = (BLUE, TEAL, RUST)


def fmt(n):
    out = Decimal(str(round(n, 7))).quantize(Decimal(".01"), rounding=ROUND_HALF_UP)
    return str(abs(out) if out.is_zero() else out)


def signed(n):
    return ("+" if n > .0000001 else "") + fmt(n).replace("-", "−")


def read(key):
    return json.loads((DATA/(key+".json")).read_bytes())


def direct(b, track, arm):
    samples = [r for r in b["reviews"] if r["track"] == track and set(r["order"]) == {"final", arm}]
    assert len(samples) == 2
    def score(r, key):
        side = "AB"[r["order"].index(key)]
        return fmean(v[0] for v in r["scores"][side].values())
    return fmean(score(r,"final")-score(r,arm) for r in samples)


def point(a, x, y, k):
    c = COLORS[k]
    if k == 0:
        a.dot(x,y,4.5,"white",c,2.2)
    elif k == 1:
        a.rect(x-4.2,y-4.2,8.4,8.4,c)
    else:
        a.path(f"M{x-5} {y+3.5} l5 -8.5 l5 8.5 Z", c, 1.1, c)


def impact(blocks, stats):
    a = Art(326, "最终版与各方法在相同开局中的直接评分差")
    a.text(9,22,"最终版减对手",19,bold=True)
    for j,(x,title) in enumerate(((234,"剧本 · 七维"),(483,"对白 · 等发言数"),(732,"对白 · 近似等字数"))):
        a.center(x+26,22,title,19,bold=True)
    a.line(6,34,894,34,LINE)
    values = {(arm,t): [direct(b,t,arm) for b in blocks] for t in TRACKS for arm in COMPS}
    span = max(1.0,math.ceil(max(abs(x) for row in values.values() for x in row)*2)/2)
    for col, track in enumerate(TRACKS):
        mid = 234+249*col
        for k in (-1,0,1):
            x = mid+76*k
            a.line(x,43,x,250,GRAY if not k else LINE,1.6,"" if not k else "4 5")
            a.center(x,270,("−" if k==-1 else "")+f"{span*abs(k):g}",16,MUTED,latin=True)
        a.center(mid+118,270,"均差",16,MUTED)
    for row,(arm,label) in enumerate(COMPS.items()):
        y = 69+52*row
        a.text(8,y+6,label,18,INK,bold=True,latin=row>1)
        if row:
            a.line(6,y-26,894,y-26,LINE,1)
        for i,t in enumerate(TRACKS):
            mid = 234+249*i
            coords = values[arm,t]
            m = fmean(coords)
            assert abs(m-stats["scores"][t]["direct"][arm]["delta"]["mean"]) < .000001
            x = mid+76*m/span
            a.line(x,y-20,x,y+20,INK,3)
            for v,b in zip(coords,blocks):
                j = CASES.index(b["case"])
                point(a,mid+76*v/span, y+(j-1)*13+(b["replicate"]-2)*3, j)
            a.text(mid+143,y+6,signed(m),17,INK,bold=True,align="end",latin=True)
    a.line(6,284,894,284,LINE)
    for j,x in enumerate((23,155,265)):
        point(a,x,308,j)
        a.text(x+13,314,WORK[j],17,COLORS[j])
    a.line(357,298,357,317,INK,3)
    a.text(370,314,"直接交手均差",17)
    a.text(890,314,"负值偏向对手，正值偏向最终版",17,MUTED,align="end")
    a.save("impact")


def trajectory(blocks, tails):
    reps = sorted({b["replicate"] for b in blocks})
    width = 11.68
    n = len(blocks)
    height = 118+44*n
    a = Art(height,"成对轨迹中的材料增长、首次证据齐备和自主提交")
    l = 185
    def x(step):
        return l + (step-.5)*width
    # Every horizontal line has the same step scale, including the follow-up.
    boundary = l+40*width
    a.rect(boundary,39,20*width,45+n*44,SAND)
    a.line(10,35,891,35,LINE)
    a.line(15,19,37,19,BLUE,6)
    a.text(45,25,"改进前",17,BLUE,bold=True)
    a.line(145,19,167,19,TEAL,6)
    a.text(176,25,"最终版",17,TEAL,bold=True)
    a.rect(277,13,8,12,MUTED)
    a.text(297,25,"材料增加",17)
    a.dot(408,19,6,"white",RUST,2.5)
    a.text(424,25,"首次齐备",17)
    a.path("M538 11 l8 8 l-8 8 l-8 -8Z",INK,1,INK)
    a.text(555,25,"正确提交",17)
    misses = any(not z["correct"] and z["concluded"] for b in blocks
                 for arm in ("live","final") for z in b["arms"][arm]["progress"])
    misses |= any(not z["correct"] and z["concluded"] for r in tails.values() for z in r["progress"])
    if misses:
        a.path("M680 13 l11 11 M680 24 l11 -11",RUST,3)
        a.text(706,25,"结束时未正确提交",17,RUST)
    else:
        a.text(887,25,"细线为已执行步数",17,MUTED,align="end")
    a.text(10,62,"作品 / 开局",17,MUTED)
    for step in (1,10,20,30,40,50,60):
        a.center(x(step),62,step,17,INK,latin=True)
        a.line(x(step),70,x(step),75+n*44,LINE,1.2,"3 4")
    a.line(boundary,39,boundary,height-34,RUST,1.5,"6 6")
    for j,b in enumerate(blocks):
        y = 96 + j*44
        rep,c = b["replicate"], b["case"]
        if rep==reps[0]:
            if j:
                a.line(9,y-22,888,y-22,LINE)
            group = CASES.index(c)
            a.text(10,y+(len(reps)-1)*22+6,WORK[group],18,INK,bold=True)
        a.center(117,y+6,str(rep),18,MUTED,latin=True)
        for name,offset,color,short in [("live",-8,BLUE,"前"),("final",8,TEAL,"新")]:
            tr = b["arms"][name]
            seq = tr["progress"][:]
            if not seq[-1]["concluded"]:
                seq += tails[f'series{rep}/{name}/{c}']["progress"]
            yy = y+offset
            a.center(157,yy+5,short,14,color)
            a.line(l,yy,x(len(seq))+4,yy,color,1.5)
            first, previous = False, 0
            for z in seq:
                xx = x(z["step"])
                if z["verified"]>previous:
                    a.rect(xx-3.8,yy-5.6,7.6,11.2,color)
                previous = z["verified"]
                if z["can_solve"] and not first:
                    a.dot(xx,yy,5.7,"white",RUST,2.7)
                    first = True
                if z["correct"]:
                    a.path(f"M{xx} {yy-6.8} l6.8 6.8 l-6.8 6.8 l-6.8 -6.8 Z",INK,1,INK)
                if z["concluded"] and not z["correct"]:
                    a.path(f"M{xx-5} {yy-5} l10 10 M{xx-5} {yy+5} l10 -10",RUST,3)
    a.center((l+boundary)/2,height-9,"主实验 · 第 1 至 40 步",17,MUTED)
    a.center(boundary+10*width,height-9,"续跑 · 第 41 至 60 步",17,RUST)
    a.save("trajectories")


if __name__ == "__main__":
    blocks = [read(f"blocks/{case}{i}") for case in CASES for i in (1,2,3)]
    impact(blocks, read("summary"))
    trajectory(blocks, {r["parent"]:r for r in read("continuations")})
