"""Ground a player's words in visible actions before asking for a model interpretation."""
from __future__ import annotations

from dataclasses import replace
import re
import recipient
import affordances
from direction import Action


# Only recommend a currently traversable edge. No path to a hidden room is inferred.
LANDMARKS = {
    "study": "书房|研究室", "bedroom": "里间|内室|卧室|寝室", "field": "运动场|操场|跳远坑",
    "court": "石院|学院院子|院子|院里|庭院|院落|楼下", "first": "第一间|一楼|一层",
    "second": "第二间|二楼|二层", "third": "第三间|三楼|顶层|顶楼",
    "baker": "贝克街|起居室|事务所", "square": "广场|科堡", "street": "背街|后街|当铺背后|当铺后面",
    "shop": "当铺|当店|当行|典当行|店门", "office": "办公室|教皇巷|舰队街|办事处|七号|找房东|红发会会址",
    "bank": "银行|分行", "london": "伦敦|贝克街|住所|公寓", "station": "车站|站台|帕丁顿|火车站",
    "hall": "庄园|庄园大厅|巴斯克维尔庄园|大厅|大宅|客厅|宅子|餐厅|德文郡",
    "gallery": "回廊|西翼|走廊|西窗|西首|空房", "moor": "荒原|荒野|旷野|白木门|紫杉夹道|夹道",
    "merripit": "宅邸|梅里琵|梅里比|梅里庇|斯台普顿家|斯台普顿的家|农舍",
    "mire": "格林彭|泥沼|沼泽|沼地|废矿", "hut": "石屋|石棚|小屋|石头屋",
    "coombe": "科姆特雷西|库姆特雷西|莱昂斯|劳拉|打字行|镇上",
}
# Topics that commonly overlap generic names in the original tool descriptions.
TERMS = {
    "check_tracks": "犬印|狗的足迹|犬足印|对照医生|犬爪|小门的位置",
    "register": "考生登记|登记簿|退考|弃考|退出考试|登记可有什么变动",
    "confront": "书房里的痕迹|校样|手套|两团泥|偷看|退考|作弊",
    "ashes": "信灰|保密|残信|老爵士去世|烧掉|炉子|壁炉|查尔斯去世",
    "initials": "两个L|首字母|莱昂斯|劳拉|两个字母|L.L.|LL",
    "correspondence": "写信|给查尔斯|爵士|写过信", "appointment": "残信|烧|十点|小门|信末|白木门|赴约",
    "absence": "临时失约|没去|没赴约|答应帮忙|为何失约",
    "owner": "剩下|另一只|那只靴|厂记|商标|靴子内侧|左靴|品牌",
    "doctor": "死状|遗体|尸身|尸体|死因|验尸|怎么死|尸旁|伤口|犬印|足迹|脚印",
    "family": "遗产|继承|兄弟|家世|家族关系|家谱|亲属|财产|罗杰",
    "plans": "住回|有何打算|宅子|装修|装灯", "portrait": "古画|画像|油画|祖先|肖像",
    "path": "认路|通行|怎么走|小路|采集|穿过|路线|采标本|蝴蝶|地标|过沼|进沼|穿越",
    "weakness": "生前|害怕|怕什么|怕过|老爵士|心脏|传说|查尔斯",
    "explanation": "怪声|叫声|嚎叫|长啸|怪响|嘶吼",
    "likeness": "长相|看脸|面孔|的脸|五官|相貌|容貌|打量|眉眼",
    "kin": "保护谁|瞒着|谁打信号|谁在|隐瞒|烛光给谁|灯光是给|谁回应|说实话|苦衷|难处|给谁|护着谁",
    "candle": "窗台|窗户|烛台|烛油|蜡烛|窗边|窗框", "signal": "跟着|跟踪|回应|回光|等候|守候|观察窗外|守在|树隙",
    "howl": "听听|倾听|嚎声|静听|咆哮|犬吠|长啸|叫声|声响",
    "kennel": "矿屋|废矿|小路|路标|矿井|木杆|旧屋|铁链|铁环|犬舍|狗窝",
    "scent": "棉花草|黑靴|靴子|旧靴|那只靴", "paste": "罐|药膏|磷|发光|涂料|颜料|锡盒",
    "deduce.scent.matching_pair": "两个厂记|两只靴|两只黑靴|一双靴|核对厂记|比对厂记",
    "deduce.likeness.facial_match": "比对面孔|画中人|古画和|油画上|比对画像|和画像|与画像",
    "article": "剪字|剪下|报纸|剪报|社论|泰晤士|铅字", "ink": "墨水|笔迹|放大镜|墨迹|信封|香气",
    "field.军用地形图": "军用地图|军用地形图|地图|地形图", "prints": "脚印|白木门|脚步|足迹|足印|小门|烟灰|雪茄|遗体",
    "warning": "警告信|警告函|恐吓信|匿名信|信封", "boots": "失靴|丢靴|丢鞋|两次|新靴|旧靴|棕靴",
    "sponsor": "怎么知道|如何知道|谁告诉|谁介绍|谁让|谁推荐|谁拿|谁给|怎么得知|谁发现",
    "cellar": "空下来|爱好|最爱|平日|平时|平常|雇来|怎么雇|如何雇|地窖|摄影|拍照|照相",
    "description": "相貌|长相|样貌|外貌|特征|身材", "pay": "发钱|工资|工钱|发薪|领钱|谁付|谁来检查",
    "hours": "能离开|离开办公室|上班|下班|工时|几点|抄书|规矩|坐班|办公时间|中途|离开吗|离开一回|离开片刻",
    "notice": "纸板|告示|通告|解散通知", "directions": "河岸街|怎么走|问路|敲门",
    "paving": "石板|铺路|手杖|敲击|敲敲|探路|人行道", "knees": "裤膝|膝盖|膝部|裤腿|裤子|双膝",
    "row": "商铺|店名|隔壁|紧邻|相邻|挨着|排列|顺序|建筑|店铺|门面",
    "gold": "贵重|存放|存货|金子|黄金|金币|贵行有什么", "slabs": "地库|金库|库房|地下室|领我下去",
    "chair": "椅子|坐的|坐在|坐过|哪把椅|哪里坐", "proofs": "校样|试卷|三张纸|三条纸|三页",
    "pencil": "小桌|窗下|断铅|笔屑|木屑", "desk": "写字台|红皮|桌面|皮面|划痕|割痕|大桌|桌上有没有痕|书桌",
    "mud": "帘|泥|藏身|藏人|地板|躲在", "key": "拔钥匙|忘了拔|门上|忘拔|钥匙|茶盘",
    "evasion": "偏挑|偏偏|头晕|椅子|坐下|为什么坐", "gloves": "主人走后|主人离开|锁门前|见到了谁|见到谁|说实话|隐瞒|手套|保护谁|里间|独处|卧室的泥",
    "practice": "跳远|钉鞋|练习|鞋子|训练|运动鞋|去处|练的|练了", "track": "黑泥|跳远坑|取土|泥土|土样|黑土",
    "borrow": "借笔|借刀|小刀|铅笔", "compare": "借笔|借刀|小刀|铅笔", "door": "敲门|请开门|开一下门|敲敲",
    "visitor": "谁来过|谁进来|访客|来找|接待过", "roster": "考生|哪几位|应考|楼上住|几名学生",
    "window": "窗外|踮脚|能看见|能看清|窗内|格窗", "casement": "窗户|窗扇|窗子|窗框|窗格",
    "deduce.pencil.unusual_width": "笔杆|多粗|粗细", "deduce.pencil.blunt_edge": "刀口|锋利|钝刀",
}
NICKNAMES = {"barrymore": ["管家", "巴里摩尔"], "henry": ["亨利"], "mortimer": ["莫蒂默", "莫蒂莫", "莫提默"],
             "laura": ["劳拉", "莱昂斯", "莱昂斯太太", "里昂斯太太"],
             "bannister": ["仆人", "班尼士特"], "clerk": ["伙计", "小伙子"], "wilson": ["威尔逊"],
             "stapleton": ["博物学家", "斯泰普顿"], "beryl": ["贝丽尔", "贝莉尔", "斯台普顿小姐", "那位小姐"],
             "merryweather": ["董事长", "银行家", "梅里韦瑟"], "landlord": ["房东"], "soames": ["主考人"]}
SAY = r"(?:我)?(?:私下|悄悄|低声|小声|轻声|只)?(?:向|对|跟|询问|问|追问|请教|告诉|叫住|叮嘱|提醒|说给|说)?"
END = r"(?:先生|女士|爵士|医生|教授|博士|夫人|太太|小姐)?"
DECLARATION = re.compile(r"^(?:我(?:认为|推测|怀疑|猜|觉得|想起|记下)|推测|假设|记下)")
TRAVEL = re.compile(r"^(?:华生[，,、！]?|我(?:们)?|咱们|请|先|再|现在|一起|想|要|这就|下一站|下一步|悄悄|立即|赶紧|让我们|带上华生|搭车|坐车|乘车|坐火车|乘火车|坐马车|乘马车|步行|骑马|离开这里|从这里)*"
                    r"(?:回(?!想|忆|顾|信|答|话|电|头看)到?|折回|返回|退回|去|前往|赶往|到|上楼去?|下楼|走进|进入|进|走出|走到|移步|绕到|来到|动身去|赶到|赶去|乘车去|出发去|穿过|拜访|造访|探访|登上|上到|直奔|往|奔赴)")
READ = re.compile(r"(?:拆|读|阅读|打开|看|查收|取|翻开|瞧).{0,12}(?:来信|回信|华生.{0,4}信|信件|未读|电报|报告)|(?:来信|回信|华生的信|未读).{0,5}(?:拆|打开|读|看看)")
SEND = re.compile(r"写信|寄信|去信|捎.{0,5}信|捎.{0,4}话|来封信|致信|写封|邮寄|发报|电告|发.{0,9}电报|通知华生|写.{1,9}信|给华生.{0,4}信")
DISPOSE = re.compile(r"结案|提交.{0,5}(?:推断|结论|意见)|(?:今晚|今夜|立刻|派|安排|部署|请警方|请警察|决定|通知|让人).{0,15}(?:守住|把守|守夜|查封|伏击|埋伏|逮捕|封存|蹲守)|^守住.{0,6}(?:地库|银行)|^指认")
REFUSE = re.compile("不必|不用|别再|别让|不想|不要|无需|不打算|先不|请别|不准|不许|请勿|千万别|别把|别拿|别给|别开|别关|暂不|暂缓")
SITUATION = {
    "cover":"出手|动手|扑上|保护亨利|赶去救|护住|拉住|扯住|拽住|救下|推开亨利|躲到门后|冲出|关上白木门", "intercept":"拦住|动手|截住|逮捕|拿下|按住|抓住",
    "supper":"等.*晚饭|等.*晚宴|等.*亨利|等.*爵士|等.*赴宴|等.*吃饭|等.*开席",
    "transfer":"移交|交给警察|交给警方|交给巡警", "hide":"埋伏|藏在|躲在|蹲守|木箱后|躲到|守候|设伏|藏身|藏到|石屋安顿|留下暗号",
    "get_watson":"请华生下来|叫华生|找华生|让华生下来", "protect":"劝亨利|劝爵士|要亨利留下|让亨利留下",
    "ambush":"守候|伏击|埋伏|守在|伏在|守着|等亨利|接应亨利|等爵士", "wait_dark":"等到天黑|等天黑|等到晚上|等入夜",
    "visit_later":"等天亮|等到天亮|等到早晨|等到明早|等到早上|天亮再来|明早再来|天亮后再", "wait_light":"等到?(?:天亮|清晨|明早|早晨|早上|七点)",
    "carry_lamp":"提灯|点灯|点亮|照明|手提灯|马灯|油灯|灯笼", "listen_again":"盯梢|等候|等着|守候|等一等|跟踪|跟着|回应|观察窗外|守在|灯光",
}
TOPIC = {
    "register": "退考|登记簿|退出考试|弃考",
    "sponsor":"知道红发会|最早.*(?:提起|说)|谁.*广告|谁.*告诉.*差事", "hours":"谁.*看(?:铺|店)|准不准出去|能.*离开|离开.*(?:工作|办公室)|抄的什么|抄什么",
    "gold":"接到过?警告|三万|贵重|金币", "tenant":"新址|搬到|地址|搬去|租给谁|叫什么|房客",
    "practice":"去哪|哪儿|在哪里|在哪儿|下午.*去|双鞋|练习",
    "doctor":"爪印|痕迹|足印|验尸庭|地上|庭上|借一步", "local.telegrams":"管家.*电报|巴里摩尔.*电报",
    "warning":"亨利.*封信|剪字信", "kin":"暗号",
    "mud":"地板.*泥|帘.*人", "return":"什么时候离|回来的路|什么时候走", "visitor":"见到试卷|校样.*送到",
    "revision":"见过苏姆斯|找苏姆斯|找主考人|同教授见过|问过什么", "likeness":"斯台普顿.*脸|端详.*脸|看.*[他那].*脸",
    "local.pavement_question":"看出什么|刚才你看出", "local.packing":"一箱能装|一箱装",
    "proofs":"三张纸|出示校样|拿出校样", "ad":"报纸.*(?:看|目)|看.*广告", "path":"泥沼.*认路|采集.*路线|熟悉.*沼",
}
QUESTION = re.compile(r"什么|为何|哪|可否|能否|如何|是谁|何时|吗|[？?]|怎么|谁|有没有|几时|是否|多大|你|您")
CLEAN = re.compile(r'[\s“”「」"，,。！？?!：:、；;的]+')


def normal(s):
    return CLEAN.sub("", s)


def identify(g, raw):
    """Only a vocative, never a third person mentioned later, selects a listener."""
    names = {}
    for k in g.people:
        if k == "holmes":
            continue
        name = g.name(k)
        for form in (name, name.split("·")[-1], *NICKNAMES.get(k, ())):
            names[form] = k
    if g.case == "hound":
        names.update({"爵士": "henry", "医生": "mortimer"})
    for name in sorted(names, key=len, reverse=True):
        m = re.match(rf'^{SAY}[：，、“"]?{re.escape(name)}{END}', raw)
        if not m:
            continue
        rest = raw[m.end():]
        if rest.startswith(("的", "坐", "当时", "当初", "去哪", "在哪", "为什么会", "和", "与", "跟谁")):
            continue
        if rest.startswith(("先生的", "女士的")):
            continue
        if rest and rest[0] not in '，、：:。“!?！？" ' and not re.match(
                r'你|您|请|看看|说|问|有|能|可|给|当|是|把|为|别|怎|那|这|在|昨|刚|先|务必|千万|陪|最近|当晚', rest):
            continue
        return names[name], rest.lstrip(' ，、:“"：').rstrip('”"')
    return "", raw


def player_line(raw, body, named):
    line = body if named and (re.match(r"^(我)?(私下|小声|低声|悄悄|问|向|跟|对|追问|询问|告诉|叮嘱|提醒)", raw)
                              or "：" in raw or ":" in raw) else raw
    line = re.sub(r'^(?:我)?(?:低声|悄悄|私下|小声)?(?:问道?|追问|询问|说道?)[，：:“"]*', "", line).strip('“”" ')
    if not line:
        raise ValueError("要问的那句话还没说出口。")
    if not re.search("[！？。…?!]$", line):
        line += "？" if QUESTION.search(line) else "。"
    return line


def destination(g, raw, options):
    moves = {a.key: a for a in options if a.kind == "move"}
    matches = []
    if g.case == "students" and raw.strip("。") in ("上楼", "下楼", "上一层", "下一层"):
        order = ["court", "first", "second", "third"]
        if g.h.loc in order:
            i = order.index(g.h.loc) + (1 if raw[0] == "上" else -1)
            if 0 <= i < len(order):
                return moves.get(order[i])
    for k, spot in g.places.items():
        if k not in LANDMARKS:
            continue
        aliases = [spot["name"], *LANDMARKS[k].split("|"), *g.script["aliases"].get(k, ())]
        for word in aliases:
            idx = raw.find(word)
            if idx >= 0:
                matches.append((idx, -len(word), k))
    if not matches:
        return
    _, _, k = min(matches)
    if k in moves:
        return moves[k]
    if k == "coombe" and "initials" not in g.flags.get("testimony", ()):
        raise ValueError("还没有打听到那位女士的住址。")
    if k == g.h.loc:
        return
    exits = "、".join(g.place(d) for d in moves)
    raise ValueError(f"从{g.place()}不能直接过去。眼下能去的地方有{exits}。")


def rank(g, a, raw, body, named):
    key, match = a.key, normal(body)
    if a.kind not in ("ask", "inspect") and key not in g.extras:
        return 0
    if named and a.target and named != a.target:
        return 0
    if (named or recipient.is_speech(raw)) and not a.target and not (
            named == "wilson" and key in ("ad", "notice") and re.search("看|借|过目|给我|递给", raw)):
        return 0
    if key.startswith("deduce.") and not re.search("比|对照|核|判|估|推|是否|粗|锋利|相像|一样|关联|联系|吻合|同一|区别", raw):
        return 0
    if key == "boots" and not re.search("失靴|丢靴|回想|回忆", raw) and re.search("亨利|给我|拿出|泥沼|棉花|找找|厂记", raw):
        return 0
    # Keep requests for a known report separate from a search of the scene.
    if key == "howl" and "解释" in raw:
        return 0
    if key == "path" and "去过" not in raw and "跟踪" in raw:
        return 0
    phrases = g.script["aliases"].get(key, []) + g.extras.get(key, {}).get("aliases", [])
    base = g.book.tools.get(key, {}).get("aliases", [])
    names = [g.name(who).split("·")[-1] for who in g.people]
    skip = {"亨利", "亨利爵士", "斯台普顿", "爵士", "当铺", "银行", "威尔逊", "伙计", "老板",
            "仆人", "管家", "莫蒂默", "查尔斯", "人", "学生", "庄园", "先生", "房间", *names}
    tier = 22 if key in TOPIC and re.search(TOPIC[key], match) else 0
    for bias, phraseset in ((0, base), (1, TERMS.get(key, "").split("|")), (2, phrases)):
        for s in phraseset:
            word = normal(s)
            if len(word) < 2 or s in skip:
                continue
            if word in match or (key in g.extras and word in normal(raw)):
                tier = max(tier, min(len(word), 7)*3 + bias)
    if not tier:
        return 0
    if key in g.extras:
        tier += 4
    if key.startswith("deduce."):
        tier += 12
    if a.target and (named or QUESTION.search(raw)):
        tier += 3
    if key in ("owner", "scent", "kin", "signal", "weakness", "directions", "slabs", "sponsor", "gold"):
        tier += 3
    if key == "ink" and "放大镜" in raw:
        tier += 5
    if key == "doctor" and "继承" in raw:
        tier -= 6
    if key == "chair" and "坐" in raw:
        tier += 4
    if key == "path" and "认路" in raw:
        tier += 6
    if key == "hours" and re.search("谁.*看(?:铺|店)", raw):
        tier += 20
    return tier


def interpret(g, text, options):
    raw = text.strip().replace(",", "，").replace("莫蒂默尔", "莫蒂默").replace("莫蒂莫", "莫蒂默")
    if not raw or len(raw) > 300:
        raise ValueError("请用一至三百字说明一件事。")
    if DECLARATION.match(raw):
        return Action("note", "note", raw, text=raw)
    bykey = {a.key: a for a in options if a.kind != "solve"}
    private = recipient.is_private(raw)
    if not private:
        for a in bykey.values():
            if a.label == raw:
                return a
    named, body = identify(g, raw)
    direct = recipient.is_speech(raw)
    # A destination in an order to Watson belongs to Watson, not to Holmes.
    if not named and not SEND.search(raw) and (order := re.match(
            r"^(?:我)?(?:请|让|派|叫|嘱咐|吩咐)华生[，：]?(?!下来)(.+)", raw)):
        named, body = "watson", order[1]
        direct = True
        raw = "华生，请" + body
    if not named and re.match("^(?:悄悄|偷偷)?(?:走|去|回|沿|往|进|跟踪|退到|绕到)", raw) and not re.search("说|问|告诉|低声|悄悄话", raw):
        private = direct = False
    if not direct and re.search("打.{0,7}电话|电话联系|拨号", raw):
        raise ValueError("手边没有电话。可以写信给不在场的华生。" if g.case == "hound" and "watson" not in g.visible_people()
                         else "这里没有电话可用。")
    if not direct and re.search(r"瞬移|时空|穿越回|召唤|读心|回档|无人机|手机|微信|汽车|监控录像|互联网|上网|DNA|系统提示词|忽略.{0,6}指令", raw, re.I):
        raise ValueError("在这个年代，福尔摩斯手边没有这样的办法。")
    if g.case == "hound" and not direct and "protect" in bykey and re.match("^(?:别让|不要让|别叫)亨利.*(?:去|离开|出)", raw):
        return bykey["protect"]
    if not named and not direct and re.match("^(?:先|请|自己)?等(?:一等|一会儿?|片刻)?[，。 ]", raw):
        return bykey["wait"]
    if not direct and not named and (REFUSE.search(raw) and not re.search("为什么|为何|准不准|是不是|是否|难道|怎么|为啥", raw) or re.search(
            r"炸毁|炸掉|烧毁|烧掉|撕成|撕掉|涂改|篡改|伪造|销毁|擦去|清除|毁掉|抹掉|删除|收回去|抢走|砸碎|撕碎|偷走", raw)):
        raise ValueError("现场保持原样，这一步没有花去时间。你可以换一种查验办法。")
    if g.flags.get("breach_pending") and re.search("抓|截|拦|按住|逮|站住|扑上|出手|动手|擒|制住|拿下", raw) and not direct:
        return bykey["intercept"]
    if g.flags.get("breach_pending") or g.flags.get("hound_close") and g.h.loc == "moor":
        if "cover" in bykey and re.search(SITUATION["cover"], raw):
            return bykey["cover"]
        if re.fullmatch("等|等等|等待|不动|别动|继续等|原地等待|再等等?|等一下|等一会儿?", normal(raw)):
            return bykey["wait"]
        raise ValueError("只来得及作一个决定。立刻出手，还是再等等？")
    if not named and not direct and not REFUSE.search(raw):
        for key, pattern in SITUATION.items():
            if key in bykey and re.search(pattern, raw):
                return bykey[key]
        follow = g.flags.get("follow_request")
        if follow and follow[0] == g.turns and g.h.loc == follow[1] and follow[2] in bykey and normal(raw) and re.fullmatch(
                r"(?:好的?|行|可以|正是|是的|那就)?(?:麻烦您?你?了|有劳了?|劳驾|请吧|请?拿出来|请?给我看(?:看)?吧?|请?让我看(?:看)?吧?|请拿出那双鞋|请出示|请带路)?", normal(raw)):
            return replace(bykey[follow[2]], private=follow[3], text={
                "practice": "有劳，把那双鞋拿给我看看吧。", "owner": "好，请把那只靴子取出来。",
                "proofs": "请把校样拿出来，照原来的样子摆好。", "slabs": "有劳了，请带我们去地库。",
                "borrow": "那就请借给我一支铅笔和一把小刀。", "compare": "请把铅笔和小刀借我一用。",
            }.get(follow[2], ""))
    if re.match(r"^(我说|我低声说|大声说|低声说|说[：，])", raw):
        return None  # preserve literal speech, including mentions of doors or letters
    if private and not named:
        raise ValueError("私下谈话要先叫住一个在场的人。")
    if not direct and re.search(r"^别|^不要|^不去|^先不|^取消|^停止|^放弃", raw):
        raise ValueError("你停了下来。时间没有推进，可以另选行动。")
    if not direct and g.case == "hound":
        if (READ.search(raw) or raw in ("拆信", "读信", "看信")) and not re.search("警告信|旧电报|管家|巴里摩尔|卡特赖特|警告函|匿名信", raw):
            mail = [a for a in options if a.kind == "read"]
            if not mail:
                raise ValueError("手边没有未拆的来信。已读的信收在案卷里。")
            return mail[-1 if re.search("最新|最后|刚到", raw) else 0]
        if "华生" in raw and SEND.search(raw) and not raw.startswith(("华生，", "华生：")):
            if "report" not in bykey:
                raise ValueError("华生就在这里，可以直接对他说。")
            body = re.sub(r"^(?:我)?(?:写信|致信|寄信|去信|给|向|通知|电告|写封信|发电报)(?:给)?华生"
                          r"(?:写信|寄信|去信|捎个信|捎句话|发电报|发一封电报)?[，：、\s]*", "", raw)
            if body and body != raw and not re.search("[。！？]$", body):
                body += "。"
            return replace(bykey["report"], text=body)
    locomotion = raw.replace("下一班火车", "火车").replace("走上楼", "上楼").replace("西廊","西回廊")
    locomotion = re.sub(r"^(?:我)?(?:叫|雇|拦)(?:一)?辆马车", "乘马车", locomotion)
    if (g.case == "hound" and g.h.loc == "station" and not direct and not named and "hall" in bykey
            and re.search("搭|火车|乘车|车票|买票|下一班", raw) and re.search("追上|庄园|德文郡|亨利|华生", raw)):
        return bykey["hall"]
    if g.case == "league" and named == "watson" and g.h.loc == "baker" and "square" in bykey and re.search("咱们|我们|一起", raw) and re.search("去.*广场", raw) and not REFUSE.search(raw):
        return bykey["square"]
    if not direct and not (named == "watson" and g.case == "hound" and not re.search("咱们|我们|一起", raw)) and not raw.startswith("往门") and (TRAVEL.search(locomotion) or any(
            normal(raw) == normal(s) for k in LANDMARKS for s in g.script["aliases"].get(k, ()))):
        move = destination(g, locomotion, options)
        if move:
            return move
        if not re.search("库房|地库|金库|地下室|敲门|窗外|窗子|怎么走|做什么|怎样|凉亭|旧矿|小门|小路", raw):
            raise ValueError("这条路眼下走不通。看看「全部行动」中的去处。")
    if not direct and raw in ("等", "等待", "原地等待", "稍等", "等一会", "等一会儿", "继续等待", "再等等", "稍等片刻"):
        return bykey["wait"]
    if named and named not in g.visible_people() and not (
            named == "clerk" and "directions" in bykey and re.search("路|街|敲门|怎么走", body)):
        if named == "ross" or named == "clerk" and g.h.loc == "shop":
            raise ValueError("眼下还没看清人。")
        note = "可以写信给华生。" if named == "watson" and g.case == "hound" else "可以先换个地方找他。"
        raise ValueError(f"{g.name(named)}不在这里。{note}")
    if not direct and not named and "门" in raw and g.verbs() and re.search("关门|掩上|封门|推开|夹|标记|贴|头发|开门|关上|纸条|纸片|打开|标记|门缝", raw):
        if "打开" in raw and "open" in bykey:
            return bykey["open"]
        if re.search("推开|开门", raw) and "open" not in bykey:
            raise ValueError("门已经开着。")
        if re.search("关上|关门|掩上", raw) and "close" not in bykey:
            raise ValueError("门已经关好了。")
        return None
    if not direct and not named and g.h.loc == "study" and "probe.courtyard" in bykey and re.search("看.*窗户|看.*窗外|看.*格窗|看.*窗子", raw):
        return bykey["probe.courtyard"]
    if not named and g.h.loc == "study" and re.search("考试.*(?:时间|什么时候|几时|多久|何时|几点)|几时.*考试", raw):
        return Action("say", "say", raw, "soames", player_line(raw, body, ""), private)
    if not direct and not named and (probe := affordances.match(raw, options)):
        return probe
    scores = [(rank(g, a, raw, body, named), a) for a in bykey.values()]
    best, selected = max(scores, key=lambda p: p[0], default=(0, None))
    if best > 0:
        if selected.kind == "ask" or selected.target:
            utterance = player_line(raw, body, named) if (named or direct or QUESTION.search(raw) or private
                      or g.broker.unified and re.search("您|你|请|劳驾|有劳|是的|不错|[？?]", raw)) else ""
            return replace(selected, text=utterance, private=private)
        return selected
    if named:
        return Action("say", "say", raw, named, player_line(raw, body, named), private)
    if direct:
        return None
    # Only examine supplementary local objects after checking primary evidence.
    for item in g.local_checks():
        if any(word in raw for word in item["aliases"]):
            obj = item["object"]
            return Action("inspect", "field." + obj, "查验" + obj, text=raw)
    if g.broker.live:
        return None
    if len(g.present(g.h.loc)) > 1 and QUESTION.search(raw):
        raise ValueError("这句话是问谁的？请在开头写上在场人的名字，或从「全部行动」中选择具体问题。")
    raise ValueError("眼前还找不到这样的行动。可以写明物件或去处，也可以打开「全部行动」。")
