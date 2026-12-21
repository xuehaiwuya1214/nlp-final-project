"""Mechanism and paired-run plots for the paper on event-mediated interaction."""
from pathlib import Path
from math import cos, sin, radians
import json
from statistics import mean

from art import (Art, cameo, clock, paper, lock, INK, MUTED, LINE, TEAL, JADE, GREEN,
                 RUST, GOLD, SAND, BLUE, SKY, PALE, GRAY, PLUM)

DATA = Path(__file__).resolve().parents[1] / "results" / "tempo"
S = json.loads((DATA / "summary.json").read_bytes())
CASES = {"students": "三个学生", "league": "红发会", "hound": "猎犬"}
BLOCKS = {(c,i):json.loads((DATA / "blocks" / f"{c}{i}.json").read_bytes())
          for c in CASES for i in range(1,4)}
WHITE, LILAC, ICE = "#FFFFFF", "#F2EAF6", "#F5F9FB"


def tag(a, x, y, letter, label, color=INK):
    a.dot(x+13,y,13,color)
    a.center(x+13,y+6,letter,17,WHITE,bold=True,latin=True)
    a.text(x+35,y+7,label,20,color,bold=True)


def slip(a,x,y,n,color=TEAL):
    a.group(x,y)
    a.path("M-12 -16 H7 L13 -10 V16 H-12 Z",color,1.6,WHITE)
    a.path("M7 -15 V-10 H12",color,1.45)
    a.center(0,7,n,17,color,bold=True,latin=True)
    a.end()


def lens(a, x, y, s=1):
    a.group(x,y,s)
    a.dot(0,0,13,SKY,BLUE,2.7)
    a.path("M-7 0 Q-6 -6 0 -7",BLUE,2)
    a.line(10,10,23,23,BLUE,5)
    a.end()


def motive():
    """Single-step intervention, tied to one of the released trace pairs."""
    b = BLOCKS["students",1]
    assert b["intervention"]["step"] == 2 and b["intervention"]["cue"] == "E18"
    assert len(b["intervention"]["extra_testimony"]) == 3
    assert any("第一条掉在地上" in e["text"] for e in b["runs"]["coupled"]["rows"])
    a=Art(355,"同一场展示中的物件状态与证人记忆")
    tag(a,7,20,"A","共同起点",BLUE)
    tag(a,332,20,"B","固定展示事件，只改变说明机会",TEAL)
    a.line(7,44,288,44,BLUE,2.2)
    a.line(333,44,891,44,TEAL,2.2)
    cameo(a,47,99,"holmes",.85)
    a.text(92,85,"请求按记忆摆放校样",19,INK,bold=True)
    a.text(92,114,"证人同意，开锁展示",17,MUTED)
    # Desks, sash window, lock and sheets mark the physical event.
    a.rect(21,147,238,115,ICE,"none",1,12)
    a.rect(41,160,60,62,SKY,BLUE,2)
    a.path("M71 160 V221 M41 190 H101 M36 223 H106",BLUE,2)
    a.path("M34 211 L120 211 109 222 H23 Z",INK,2,WHITE)
    a.path("M33 223 V249 M105 223 V249",INK,3)
    a.path("M139 192 H241 L229 206 H127 Z",INK,2,"#F1D9B6")
    a.path("M131 206 V252 M224 206 V252 M132 231 H223 V207",INK,2)
    a.line(168,218,184,218,RUST,3)
    paper(a,167,163,.42)
    a.group(238,169,.55)
    lock(a,0,0,True)
    a.end()
    a.center(142,290,"E18　众人看到三张校样",18,BLUE,bold=True)
    a.center(142,319,"听者尚未获得位置证词",17,MUTED)
    # These arrows stand for the two branches of the same replay.
    a.path("M262 207 H302 V94 H336 M302 207 V235 H336",MUTED,2.5)
    a.head(336,94,0,MUTED)
    a.head(336,235,0,MUTED)
    a.dot(302,207,5,WHITE,MUTED,2)
    cameo(a,377,94,"soames",.85)
    a.text(422,83,"展示后直接收回",19,INK,bold=True)
    a.text(422,113,"新增位置证词",17,MUTED)
    a.text(555,114,"0 条",19,INK,bold=True)
    a.path("M635 95 H735",MUTED,2.5,"none","5 6")
    a.head(735,95,0,MUTED)
    a.line(338,146,731,146,LINE,1.4,"5 5")
    cameo(a,377,230,"soames",.85)
    a.text(422,188,"证人自愿补充亲历",19,TEAL,bold=True)
    a.text(422,219,"“第一条掉在地上……”",17,INK)
    for x,n,label in [(451,1,"地上"),(555,2,"窗下"),(659,3,"写字台")]:
        slip(a,x,257,n)
        a.center(x,301,label,17,TEAL,bold=True)
    a.arrow(696,235,735,235,TEAL)
    a.rect(747,61,144,248,PALE,"none",1,14)
    lock(a,819,105)
    a.center(819,158,"均重新上锁",18,INK,bold=True)
    clock(a,819,208,25,18,12)
    a.center(819,262,"18:12",20,INK,bold=True,latin=True)
    a.center(819,289,"时钟相同",17,MUTED)
    a.text(337,342,"证词写入听者记忆，物件状态由引擎单独维护。",17,TEAL)
    a.save("turn-motive")


def globe(a,x,y,r):
    a.group(x,y,r/30)
    a.dot(0,0,30,GREEN,TEAL,2.2)
    a.path("M0 -30 C-21 -21 -21 21 0 30 C21 21 21 -21 0 -30 M-29 0 H29 M0 -30 V30 "
           "M-25 -15 Q0 -7 25 -15 M-25 15 Q0 7 25 15",TEAL,1.5)
    a.dot(-14,-12,4,RUST,WHITE,1)
    a.dot(14,12,4,RUST,WHITE,1)
    a.end()


def route(a,x,y,s=1):
    a.group(x,y,s)
    a.path("M-26 -20 L-6 -26 10 -19 27 -24 V19 L10 25 -6 17 -26 23 Z",INK,1.7,WHITE)
    a.path("M-6 -26 V17 M10 -19 V25",LINE,1.6)
    a.path("M-17 10 L-4 -1 7 6 19 -11",TEAL,2.5,"none","4 4")
    a.dot(-17,10,3.2,TEAL)
    a.dot(19,-11,4,RUST)
    a.end()


def bubbles(a,x,y):
    a.group(x,y)
    a.path("M-22 -20 H8 Q15 -20 15 -13 V0 Q15 5 8 5 H-6 L-15 13 V5 H-22 Q-27 5 -27 0 V-14 Q-27 -20 -22 -20Z",BLUE,2,WHITE)
    for xp in [-16,-6,4]:
        a.dot(xp,-8,2.5,BLUE)
    a.path("M4 -3 H23 Q29 -3 29 3 V13 Q29 17 23 17 V23 L15 17 H4 Q-1 17 -1 11 V3 Q-1 -3 4 -3Z",TEAL,2,GREEN)
    a.end()


def model():
    a=Art(608,"多个角色、世界智能体与执行引擎通过有接收范围的事件耦合")
    # A single time slice placed above the expanded interactions.
    a.rect(5,4,890,84,ICE,"none",1,12)
    paper(a,20,15,.71)
    a.text(86,38,"原文与改编标注",18,INK,bold=True)
    a.text(86,66,"前史、地点、物件",17,MUTED)
    a.arrow(238,47,287,47,MUTED,2)
    for x,role in [(318,"bannister"),(357,"soames"),(396,"holmes")]:
        cameo(a,x,46,role,.62)
    a.text(429,39,"按人初始化",18,BLUE,bold=True)
    a.text(429,66,"动机、声口、私有经历",17,MUTED)
    a.arrow(617,47,658,47,MUTED,2)
    route(a,700,45,1.08)
    a.text(744,38,"初始化世界",18,TEAL,bold=True)
    a.text(744,66,"时空与事件队列",17,MUTED)
    # Folded sheets indicate shared policy, separate memory.
    for x,y,edge,fill in [(22,103,"#B1CADF",SKY),(14,111,"#87AECD",WHITE),(6,119,BLUE,"#F3F8FC")]:
        a.rect(x,y,328,286,fill,edge,1.6,14)
    a.rect(566,119,328,286,"#F0F9F6",TEAL,1.6,14)
    cameo(a,45,156,"soames",.71)
    a.text(82,151,"角色智能体",22,BLUE,bold=True)
    a.text(82,177,"Character Agent × N",18,BLUE,bold=True,latin=True)
    globe(a,607,156,22)
    a.text(644,151,"世界智能体",22,TEAL,bold=True)
    a.text(644,177,"World Agent",18,TEAL,bold=True,latin=True)
    for x,c in [(23,BLUE),(583,TEAL)]:
        a.line(x,193,x+294,193,c,1.25)
    # Episodic memory slots, personally accessible only.
    for j in range(3):
        a.rect(31+j*5,211+j*5,28,30,WHITE,BLUE,1.6,3)
        a.line(36+j*5,221+j*5,54+j*5,221+j*5,BLUE,1.2)
        a.line(36+j*5,228+j*5,49+j*5,228+j*5,BLUE,1.2)
    a.text(92,224,"检索本人的记忆",18,INK,bold=True)
    a.text(92,249,"亲见、转述、待核实判断",17,MUTED)
    route(a,50,296,.78)
    a.text(92,290,"选择意图与工具",18,INK,bold=True)
    a.text(92,315,"应答、保留、查验、移动",17,MUTED)
    bubbles(a,51,361)
    a.text(92,355,"生成台词或动作",18,INK,bold=True)
    a.text(92,380,"按角色措辞，核对来源",17,MUTED)
    # Local co-perception and optional selection on the right.
    a.dot(598,229,17,WHITE,TEAL)
    a.dot(617,229,17,"none",TEAL)
    a.path("M607 215 Q593 229 607 243 Q622 229 607 215",TEAL,1.1,JADE)
    a.text(648,224,"提取共同经历",18,INK,bold=True)
    a.text(648,249,"最近到场后的公开线索",17,MUTED)
    for x,y in [(590,281),(624,281),(607,310)]:
        a.line(x,y,607,293,TEAL,2)
        a.dot(x,y,7,TEAL if x==624 else WHITE,TEAL,2)
    a.text(648,290,"分配发言机会",18,INK,bold=True)
    a.text(648,315,"处理点名，提名或停止",17,MUTED)
    lens(a,601,356,.9)
    a.text(648,355,"建议下一步",18,INK,bold=True)
    a.text(648,380,"只用主角已知的可行动作",17,MUTED)
    # Two directions have different semantics and permissions.
    a.center(450,148,"① 提名或建议",18,TEAL,bold=True)
    a.arrow(563,164,338,164,TEAL,3,"7 6")
    a.center(450,192,"角色可以拒绝",17,MUTED)
    a.center(450,255,"② 提交意图",18,BLUE,bold=True)
    a.path("M335 274 H449 V468",BLUE,3)
    a.head(449,468,90,BLUE)
    a.text(434,341,"动作",17,BLUE,align="end")
    a.text(434,368,"对象",17,BLUE,align="end")
    a.text(434,395,"依据",17,BLUE,align="end")
    a.dot(449,274,4.7,BLUE)
    # Feedback from the same committed event is intentionally asymmetric.
    a.arrow(84,470,84,408,BLUE,3)
    a.text(104,446,"④ 个人可见事件",18,BLUE,bold=True)
    a.arrow(817,470,817,408,TEAL,3)
    a.text(797,446,"④ 共同可见事件",18,TEAL,align="end",bold=True)
    a.rect(6,470,888,131,"#FDF6E9",GOLD,1.7,14)
    a.text(25,504,"③ 世界引擎",21,RUST,bold=True)
    a.text(168,504,"World Engine",18,RUST,bold=True,latin=True)
    a.text(875,503,"校验前置条件，提交实际发生的变化",17,MUTED,align="end")
    a.line(24,517,875,517,GOLD,1.2)
    a.group(54,556,.8)
    lock(a,0,0)
    a.end()
    a.text(89,551,"权限与物件",18,INK,bold=True)
    a.text(89,577,"同意、持有、在场",17,MUTED)
    a.arrow(257,555,306,555,RUST,2.1)
    clock(a,343,556,23,10,10)
    a.text(383,551,"时钟与队列",18,INK,bold=True)
    a.text(383,577,"抵达、离场、投递",17,MUTED)
    a.arrow(548,555,597,555,RUST,2.1)
    paper(a,613,531,.64)
    a.text(676,551,"事件及接收者",18,INK,bold=True)
    a.text(676,577,"时间、地点、信息来源",17,MUTED)
    a.save("turn-model")


def contrast(block, track, key):
    scores = []
    for name, row in block["reviews"].items():
        if (name.startswith("fresh/") and row["track"] == track
                and set(row["order"]) == {"coupled","final"}):
            def value(arm):
                d = row["scores"]["AB"[row["order"].index(arm)]]
                return d[key][0] if key != "mean" else mean(x[0] for x in d.values())
            scores.append(value("coupled")-value("final"))
    assert len(scores)==2
    return mean(scores)


def effect():
    a=Art(360,"逐局比较场景调度与基础调度。横轴为同局换序后评分的差值")
    a.text(8,25,"配对分差",20,INK,bold=True)
    titles = ("三个学生","红发会","猎犬")
    xs = (262,464,666)
    for x,title in zip(xs,titles):
        a.center(x,25,title,19,INK,bold=True)
        for z,v in [(-1,"−1"),(0,"0"),(1,"+1")]:
            a.center(x+z*76,52,v,16,MUTED,latin=True)
    a.center(836,25,"九局均值",18,INK,bold=True)
    a.center(836,52,"调度版减基础版",16,MUTED)
    rows = [("dialogue","mean","对白 · 八句"),("volume","mean","对白 · 等字数"),
            ("script","PC","互动节奏"),("script","KB","知识边界"),("script","CA","世界因果")]
    a.line(7,61,892,61,INK,1.6)
    for j,(track,key,label) in enumerate(rows):
        y=87+j*50
        if j%2==0:
            a.rect(7,y-24,885,49,ICE)
        a.text(15,y+6,label,18,INK,bold=True)
        values=[]
        for x,c in zip(xs,CASES):
            a.line(x-76,y,x+76,y,LINE,1.1)
            for v in (-1,0,1):
                a.line(x+76*v,y-22,x+76*v,y+22,MUTED if not v else LINE,1.5 if not v else 1.0,"" if not v else "2 3")
            for rep in [1,2,3]:
                val = contrast(BLOCKS[c,rep],track,key)
                assert -1<=val<=1
                values.append(val)
                xx,yy=x+76*val,y+(rep-2)*13
                if val>0:
                    a.dot(xx,yy,5.4,TEAL,WHITE,.7)
                elif val<0:
                    a.rect(xx-5,yy-5,10,10,RUST,WHITE,.7,1)
                else:
                    a.dot(xx,yy,4.6,WHITE,MUTED,1.8)
        d=S["main"][track]["pairs"]["coupled-final"][key]["delta"]
        assert abs(mean(values)-d)<1e-5
        a.center(836,y+7,f"{d:+.2f}".replace("-","−"),20,TEAL if d>0 else RUST,bold=True,latin=True)
    a.line(7,314,892,314,INK,1.6)
    a.dot(27,338,5.5,TEAL)
    a.text(42,344,"调度版较高",17,TEAL)
    a.rect(167,333,11,11,RUST,r=1)
    a.text(190,344,"基础版较高",17,RUST)
    a.dot(325,338,5,WHITE,MUTED,1.8)
    a.text(342,344,"相同",17,MUTED)
    a.text(887,344,"每格从上到下为同一作品的第 1、2、3 次开局",17,INK,align="end")
    a.save("turn-effect")


def pattern():
    a=Art(330,"前十八个主角行动中，主角实际听到的发言和获得新记录的时点")
    a.text(10,23,"主角行动序号",18,INK,bold=True)
    a.center(818,23,"最长无对白间隔",17,INK,bold=True)
    x0=192
    for n in range(1,19):
        x=x0+(n-1)*31.5
        a.center(x,23,n,16,MUTED,latin=True)
    a.line(6,34,890,34,INK,1.8)
    for j,c in enumerate(CASES):
        y=72+83*j
        a.text(8,y+7,CASES[c],17,INK,bold=True)
        if j%2:
            a.rect(92,y-37,798,80,ICE)
        for row,(arm,lab,col) in enumerate([("final","基础版",MUTED),("coupled","调度版",TEAL)]):
            u=y-17+row*37
            a.text(100,u+6,lab,17,col,bold=True)
            log=BLOCKS[c,1]["runs"][arm]["audit"]
            top=recent=before=0
            for n in range(1,19):
                v=log["progress"][n-1]["verified"]
                x=x0+(n-1)*31.5
                k=sum(e["kind"]=="speech" and e["step"]==n and "holmes" in e["to"] for e in log["links"])
                if k:
                    a.dot(x,u,6.5 if k==1 else 10,col)
                else:
                    a.line(x-4,u,x+4,u,LINE,2.5)
                if v>before:
                    a.line(x-8,u+13,x+8,u+13,RUST,3)
                before=v
                recent=0 if k else recent+1
                top=max(top,recent)
            assert top==S["continuation"][j][arm]["max_silent"]
            a.center(818,u+6,str(top)+" 步",18,col,bold=True)
        a.line(6,y+45,890,y+45,LINE,1.25)
    a.line(20,310,29,310,LINE,2.7)
    a.text(42,316,"无对白",17,MUTED)
    a.dot(157,310,6.5,TEAL)
    a.text(174,316,"一次发言",17,INK)
    a.dot(306,310,10,TEAL)
    a.text(327,316,"多次发言",17,INK)
    a.line(447,310,464,310,RUST,3)
    a.text(476,316,"取得新记录",17,RUST)
    a.text(888,316,"每篇均取第一次开局",17,MUTED,align="end")
    a.save("turn-pattern")


if __name__=="__main__":
    motive()
    model()
    effect()
    pattern()
