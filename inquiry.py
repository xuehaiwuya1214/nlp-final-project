"""Investigation memory for the detective. No world, solution, future map or NPC state.

A question may come from a witnessed object, an interview or an operation
already offered at a visited place. The operation is a way to test it. None
of these questions asserts what an attempt will reveal.
"""
from __future__ import annotations

from collections import Counter, deque
from dataclasses import dataclass
import re

from direction import novel_terms
from grounding import draft_issue

# Authoring notes about how to investigate a *visible* affordance. Include
# unproductive checks, alternative witnesses and red herrings on purpose.
# The number measures relevance to the original commission, not a path order.
QUESTIONS = {
    "proofs": (4, "纸散了是他说的。若请他取出原件，照记忆摆上一遍呢？"),
    "desk": (2, "纸是能放回原处的，承托它的桌面呢？"),
    "pencil": (2, "窗下摆着小桌。那些边缝里会不会漏下什么？"),
    "return": (2, "倘若我站在屋里，能提前多久听到主人回来？"),
    "visitor": (2, "试卷送来和主人出门之间，有谁到访过？"),
    "chair": (1, "当时坐在哪儿，他还指得出来吗？"),
    "roster": (2, "把一张张考卷换成一个个活人看，谁有机会接近这间屋子？"),
    "key": (3, "主人自己的钥匙还在，门上那一把呢？"),
    "window": (2, "隔着这扇窗，路过的人究竟看得清多少？"),
    "evasion": (2, "同一把椅子，坐过它的人又会怎样说？"),
    "gloves": (2, "里间的情形，和他最后一次锁门的经过合得上吗？"),
    "practice": (2, "脚下的东西往往比口供诚实。他下午去哪儿，能让我看看穿的鞋吗？"),
    "track": (1, "运动场的土，捻在手里会是什么样子？"),
    "revision": (1, "若是登门请教，主客两人的说法能彼此印证吗？"),
    "borrow": (1, "借一支笔和削它的刀，就有个实在的比照了。"),
    "compare": (1, "先看看他惯用的笔和刀，再谈窗边那点东西吧。"),
    "ad": (2, "若把许诺和实际所得放在一起看呢？"),
    "notice": (4, "我听了半天这差事怎样结束，怎么还没亲眼读一读那块纸板？"),
    "hours": (4, "若店里忽有急事呢？这份差事每天占去几点到几点，中途走得开吗？"),
    "cellar": (3, "老板伏案的时候，伙计每天把工夫花在哪儿？"),
    "sponsor": (2, "这样一桩美差，最先动心的究竟是谁？"),
    "pay": (1, "一笔一笔算来，抄书的人究竟得了多少好处？"),
    "tenant": (1, "门上的名片好换，房东记得的租客又是谁？"),
    "directions": (2, "若只当个问路的过客，来应门的人会怎么招呼我？"),
    "knees": (2, "方才一面之缘，除了那张脸，他的穿戴还留下了什么印象？"),
    "row": (2, "换到街背后再走一遍，几家铺面该怎么排？"),
    "paving": (2, "眼睛看不透石板，杖尖敲来，耳朵能听出什么吗？"),
    "gold": (2, "能让银行董事不安的，会是一笔怎样的买卖？"),
    "slabs": (2, "要是董事肯带路，到存放财物的地方听听脚下的动静如何？"),
    "weekend": (1, "到了星期六，一扇关上的门要到什么时候才开？"),
    "warning": (2, "写信的人躲在了字后头。信纸本身呢？"),
    "boots": (3, "两次丢靴子，先后次序可颠倒不得。"),
    "owner": (3, "丢掉的东西没法端详，剩下的那一只总可以请主人拿给我看吧？"),
    "doctor": (3, "传闻且搁一搁。验看尸身的医生亲眼看到了什么？"),
    "family": (2, "爵位怎样传下来，家里有谁最清楚？"),
    "portrait": (1, "这老宅里还有一位无声的主人。画上画的是谁？"),
    "candle": (1, "站在回廊的几扇窗前，瞧见的景色都一样吗？"),
    "kin": (2, "与其替人猜疑，何不听听他自己怎样解释那点光？"),
    "prints": (3, "若循着记述，自己从那道小门走一遍呢？"),
    "path": (2, "在这样的荒原上采集标本，去得了，凭什么认路回来？"),
    "explanation": (2, "那一声长啸，常在这片荒原走动的人怎么说？"),
    "kennel": (2, "草丛里的细杆，沿过去会通到哪儿？"),
    "scent": (2, "路标指着远处，脚边那丛草倒容易叫人忽略。"),
    "paste": (2, "把那只小罐挪到背光处，看起来还一样吗？"),
    "likeness": (2, "若撇开画里的装束，只看眉眼和嘴形呢？"),
}

# Additional perspectives only if their premises are actually in the ledger.
LINKS = {
    "mud": ("desk.cut_direction", "那道划痕朝卧室一头加深。过了门槛，地板上呢？"),
    "track": ("desk.hollow_clay", "写字台上的泥团中空，运动场的土也能捏成这样吗？"),
    "practice": ("track.spike_test", "尖棍拔出来是那副模样。人穿着鞋在场上走一圈呢？"),
    "roster": ("window.eye_level", "连我也得踮脚，那些应考的人各有多高？"),
    "chair": ("proofs.second_slip", "窗边既有一张纸，那里的椅子又是谁坐过？"),
    "cellar": ("hours.shop_cover", "肯替人看店的伙计，平日里最喜欢做什么？"),
    "hours": ("hours.shift", "知道上工和下工的钟点了。可他中途能不能走开？"),
    "portrait": ("family.reported_resemblance", "与其听人形容一张脸，何不看看那幅原画？"),
    "path": ("kennel.wands", "草丛里的细杆排成一条路。这里的采集者靠什么认路？"),
    "owner": ("boots.black_still_missing", "要认出失物，得先知道留下的那只靴子有什么记号。"),
}

# Clarify what a request means even when the detective ignores the nudge.
# These are questions to put to a person, never their answers.
INTENT = {
    "proofs": "请本人当场取出校样，按发现时的位置摆给你看",
    "practice": "问下午做了什么，并征得同意看看当时穿的鞋底",
    "owner": "请求亲眼看余下那只旧黑靴的内侧标记",
    "hours": "问清上工和下工的钟点，以及中途可否离开",
    "cellar": "了解伙计的日常嗜好，闲下来常去哪里做什么",
    "path": "问本人能走到沼地多深，靠什么辨路",
    "family": "请他说明爵位的家族关系和继承次序",
    "key": "请他回忆钥匙怎样留在门上",
    "slabs": "请本人带你下去查验地库的石板",
    "borrow": "请求借出铅笔和小刀两样东西",
    "compare": "请求借出铅笔和小刀两样东西",
}


def label(action, seen):
    if action.kind != "ask" or action.key not in INTENT:
        return action.label
    aim = INTENT[action.key]
    if action.key == "hours":
        if "hours.shift" in seen:
            aim = "只追问中途有事能不能走开"
        elif "hours.no_leave" in seen:
            aim = "只核实每天几点开始、几点结束"
    if action.key == "practice" and "practice.training" in seen:
        aim = "征求同意，亲眼看看下午穿的鞋底"
    return action.label + "（" + aim + "）"


@dataclass(frozen=True)
class Question:
    key: str
    place: str
    text: str
    source: str
    score: int
    way: tuple = ()


class Inquiry:
    """Sparse callbacks, separate from witness memory and the evidence ledger."""
    def __init__(self):
        self.open = {}
        self.links = {}
        self.offered = Counter()
        self.visits = Counter()
        self.last = -10
        self.last_new = 0
        self.count = 0
        self.proposed = -10
        self.current = None
        self.focus = None
        self.departures = set()
        self.followed = set()
        self.hypothesis_test = None

    def walk(self, start, dest):
        todo, found = deque([(start,)]), {start}
        while todo:
            path = todo.popleft()
            if path[-1] == dest:
                return path[1:]
            for site in self.links.get(path[-1], ()):
                if site not in found:
                    found.add(site)
                    todo.append((*path, site))
        return ()

    def refresh(self, place, options, entries, step):
        seen = {e.material: e.event for e in entries if e.material}
        self.links[place] = tuple(a.label[1:] for a in options if a.kind == "move")
        self.open[place] = {}
        for a in options:
            key = a.key
            if a.kind not in ("ask", "inspect", "read"):
                continue
            source = "可见操作"
            if key in LINKS and LINKS[key][0] in seen:
                anchor, q = LINKS[key]
                score, source = 5, seen[anchor]
            elif key in QUESTIONS:
                score, q = QUESTIONS[key]
            elif key.startswith("deduce."):
                score, q = 4, "且慢，把先前的记录放在一处，" + a.label.removeprefix("仔细比对") + "可对得上？"
            elif a.kind == "read":
                score, q = 3, "信到了，远处的人会不会另有见闻？"
            else:
                continue
            if key == "hours" and "hours.no_leave" in seen:
                if "hours.shift" in seen:
                    continue
                score, q, source = 5, "差事的规矩有了。每天究竟从几点做到几点？", seen["hours.no_leave"]
            if key == "cellar" and "cellar.camera" in seen:
                continue
            if key == "path" and "path.crossing" in seen:
                continue
            if key == "practice" and "practice.training" in seen:
                score, q, source = 5, "一场练习过后，鞋底会留下什么？", seen["practice.training"]
            if self.visits[key] and not key.startswith("deduce."):
                score -= 1
            self.open[place][key] = Question(key, place, q, source, score)
        if len(seen) > self.count:
            self.last_new = step - 1
            self.count = len(seen)

    def choose(self, place, allowed, step, *, manual=False, responsive=False):
        keys = {a.key for a in allowed if a.kind in ("ask", "inspect", "read")}
        paths = {a.label[1:] for a in allowed if a.kind == "move"}
        stalled = step - self.last_new >= 3
        if not manual and (step < 2 or step - self.last < (3 if stalled else 4)
                           or sum(self.offered.values()) >= 8):
            return None
        candidates = []
        for site, contents in self.open.items():
            route = self.walk(place, site)
            if site != place and (not route or route[0] not in paths or not (manual or stalled)):
                continue
            for key, q in contents.items():
                if not route and key not in keys:
                    continue
                if not manual and self.offered[key]:
                    if not responsive or not stalled or self.offered[key] >= 2 or key in self.followed:
                        continue
                score = q.score - len(route) - self.visits[key]
                if not manual and score < (1 if stalled else 3):
                    continue
                candidates.append(Question(key, site, q.text, q.source, score, route))
        return max(candidates, key=lambda q: (q.score, -len(q.way)), default=None)

    def attend(self, scene, options, step, *, responsive=False):
        place = scene["地点"]
        cue = self.choose(place, options, step, responsive=responsive)
        self.current = None
        if cue:
            self.last = step
            self.offered[cue.key] += 1
            self.focus = cue
        elif self.focus and step - self.last <= 3 and self.focus.way:
            cue = self.open.get(self.focus.place, {}).get(self.focus.key)
            if cue:
                cue = Question(cue.key, cue.place, cue.text, cue.source, cue.score, self.walk(place, cue.place))
        if not cue:
            return
        if cue.way:
            action = next((a for a in options if a.kind == "move" and a.label[1:] == cue.way[0]), None)
        else:
            action = next((a for a in options if a.key == cue.key), None)
        if not action:
            return
        scene["忽然想到，未必值得追究"] = cue.text
        scene["一种核实办法，也可舍弃"] = ("由走过的路回到" + cue.place + "，先" if cue.way else "") + action.label
        self.current = (cue, action, self.last == step)

    def record(self, a):
        self.visits[a.key] += 1
        if self.current and self.current[1].key == a.key:
            self.followed.add(a.key)
        if self.focus and self.focus.key == a.key:
            self.focus = None

    def before_leaving(self, place, options):
        """Reconsider a costly departure once. Returning to an empty room is fine."""
        if place in self.departures or len(self.departures) >= 3:
            return []
        local = self.open.get(place, {})
        available = [a for a in options if a.kind in ("inspect", "ask")
                     and a.key in local and not self.visits[a.key] and local[a.key].score >= 3]
        if not available:
            return []
        self.departures.add(place)
        return sorted(available, key=lambda a: -local[a.key].score)[:2]

    def alternatives(self, place):
        """Remembered leads, including ones away from here, in no case-specific order."""
        candidates = []
        for site, items in self.open.items():
            path = self.walk(place, site)
            if site != place and not path:
                continue
            for key, q in items.items():
                if self.visits[key] > 1 or key.startswith("deduce.") and self.visits[key]:
                    continue
                candidates.append((q.score - self.visits[key], q))
        return [q for _, q in sorted(candidates, key=lambda x: -x[0])][:8]

    def pursue(self, scene, options, step):
        """Use only exits actually available now. A goal expires, and never forces travel."""
        if not self.hypothesis_test:
            return
        q, expiry = self.hypothesis_test
        here = scene["地点"]
        if step > expiry or q.key not in self.open.get(q.place, {}):
            self.hypothesis_test = None
            return
        path = self.walk(here, q.place)
        if here != q.place:
            method = next((a for a in options if path and a.kind == "move" and a.label[1:] == path[0]), None)
        else:
            method = next((a for a in options if a.key == q.key), None)
        if not method:
            return
        scene["上次复盘时自己想验证的问题"] = q.text
        scene["按记得的路可试，未必仍可行"] = " → ".join(path) if path else method.label
        return method


def safe_thought(case, line, source):
    """Question only. The proposed association cannot introduce a new answer."""
    if not 7 <= len(line) <= 55 or not line.endswith("？") or re.search(
            r"[。！；：‘’“”]|凶手|真凶|犯人|罪犯|谋杀|盗窃|作案|犯案|罪证|原来|一定|显然|无疑|正是|必定|果然|证明|难怪", line):
        return False
    return not novel_terms(line, source) and not draft_issue(case, line, source)
