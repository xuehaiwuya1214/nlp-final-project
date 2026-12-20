"""Findings for the final study. Every published aggregate comes from the verified bundle."""
from chart import fmt, signed
from layout import head, para, table
from tables import experiment_setup, ratings, mechanisms, long_runs, NAMES, WORKS
from discussion import cases, transfer


def abstract(s):
    d=s["scores"]["script"]["board"]
    a=s["memory"]["addressed"]
    return ("我们设计并实现了面向交互式小说世界的多智能体系统“贝克街案卷”。系统以可追溯的事件连接角色记忆、行动条件与跨地点计划，使人物能依据各自的见闻作出选择，并让一次交涉改变后续行动机会。"
            "我们以三部福尔摩斯作品为例，在相同开场与生成模型下，对五种方法开展 45 局全自主模拟。"
            f'在满分为 5 的匿名评审中，本系统剧本均分为 {fmt(d["final"]["mean"])}，BookWorld 为 {fmt(d["bookworld"]["mean"])}，EvolvingWorld 为 {fmt(d["evolving"]["mean"])}。'
            f'本系统在世界因果和场景沉浸感上分别获得 {fmt(d["final"]["CA"])} 和 {fmt(d["final"]["IS"])} 分。明确收话人后，24 组知情测试中全部答对的组数由 {s["memory"]["projected"]["both"]} 增至 {a["both"]}。'
            '跨地点行动的执行更稳定，但对白连贯性和长程任务的完成率仍有待提高。')


def textual(s):
    d=s["scores"]["script"]["board"]
    c=s["scores"]["dialogue"]["board"]
    q=s["scores"]["script"]["direct"]["bookworld"]
    para(f'最终版的知识边界、世界因果和场景沉浸感均分最高。相对改进前，世界因果提高 {fmt(d["final"]["CA"]-d["live"]["CA"])} 分，另外两项差异均小于 0.02 分。与 BookWorld 直接比较时，最终版在九组剧本中有 {q["signs"]["mean"]["positive"]} 组得分较高。EvolvingWorld 的人物忠实度、互动节奏和剧本表达居首。')
    para(f'短对话仍是弱项。改进前的对白均分为 {fmt(c["live"]["mean"])}，最终版为 {fmt(c["final"]["mean"])}。对白自然度略升，回应质量和声口辨识下降。按近似等字数复评，最终版相对改进前的直接分差为 {signed(s["scores"]["volume"]["direct"]["live"]["delta"]["mean"])}。互动节奏也从 {fmt(d["live"]["PC"])} 降到 {fmt(d["final"]["PC"])}，说明路线执行的改善尚未转化为更流畅的对话。')


def paths(s):
    a=s["long"]["final"]["total"]
    b=s["continuation"]["long"]["final"]["total"]
    prev=s["long"]["live"]["total"]
    ext=s["continuation"]["long"]["live"]["total"]
    para(f'40 步内，最终版有 {a["reached"]} 局证据齐备，{a["correct"]} 局正确提交，低于改进前的 {prev["reached"]} 局和 {prev["correct"]} 局。每局行动地点由 {prev["sites"]:.1f} 处增至 {a["sites"]:.1f} 处，材料由 {prev["verified"]:.1f} 项降至 {a["verified"]:.1f} 项。我们保留故事时限，续跑至最多 60 步。最终版共用 {b["steps"]} 步正确提交 {b["correct"]} 局，改进前用 {ext["steps"]} 步正确提交 {ext["correct"]} 局。')
    para("《三个学生》前两局在第 40、38 步证据齐备，第 45、44 步正式提交。《红发会》第三局在第 44 步补问伙计的去向，第 49 步提出布防。第二局却在第 56 步用完故事内的时间。延长步数既能让角色整理已有材料，也能给补问留下机会，但仍受故事时钟限制。")


def conclusion(s):
    head("8　讨论与结论")
    a=s["agency"]["final"]
    para(f'我们通过事件记录连接个人见闻、可执行动作和跨场景计划。最终版九局共 {a["steps"]} 步，世界智能体参与 {a["world"]["floor"]} 次话轮分配和 {a["world"]["reflect"]} 次行动建议。主要配角的 {a["speak"]} 次发言和 {a["letter"]} 封信均能关联到本人对应的模型响应。另有 {a["rejected_lines"]} 次发言因核验失败被撤下。系统能区分主动沉默和发言被撤下，因而能追查剧情停滞的原因。')
    para("三项实验揭示了不同阶段的困难。收话人标记帮助角色采用自己刚听到的新安排。将配合决定与物件状态关联后，撤销配合就会改变现场结果。保留目标让角色更稳定地走向目的地，但无法替它判断哪一条线索更重要。这也解释了为什么有必要把路线执行和最终处置分开评测。")
    para("本系统在场景沉浸感和世界因果上表现较好，跨场景探索却没有带来更多正确提交。实验覆盖同一作者的三部作品，由同一模型换序评阅，生成开销随方法而变。下一步将让角色在转场前明确仍待回答的问题，并把核验反馈定位到具体分句。")


def results(s):
    experiment_setup(s)
    ratings(s)
    textual(s)
    mechanisms(s)
    long_runs(s)
    paths(s)
    cases(s)
    transfer()
    conclusion(s)


def appendix(s):
    head("附录 A　分作品成绩与评审稳定性", new=True)
    head("A.1　分作品比较", sub=True)
    rows=[["方法","学生·剧本","学生·对白","红发·剧本","红发·对白","猎犬·剧本","猎犬·对白"]]
    for key,title in NAMES.items():
        rows.append([title]+[fmt(s["scores"][tr]["by_case"][c][key]["mean"])
                             for c in WORKS for tr in ("script","dialogue")])
    table(7,"每部作品三次开局的平均分。学生、红发、猎犬分别表示表 1 中的三部作品。",
          rows,[3.18]+[2.11]*6,numeric=range(1,7),size=9.1,pad=2.2)
    delta=[]
    for c in WORKS:
        b=s["scores"]["script"]["by_case"][c]
        delta.append(signed(b["final"]["mean"]-b["live"]["mean"]))
    para(f'最终版相对改进前的剧本分差依次为 {delta[0]}、{delta[1]} 和 {delta[2]}。总体均分接近，三部作品的变化方向却不完全一致。《红发会》第二局开头的追问衔接自然，第一局中向不同人物询问却接连切换了话题。每部作品只有三局，个别场景会明显影响均分。')
    head("A.2　交换评阅顺序的影响",sub=True)
    pairs=[["对手","剧本·先","剧本·后","剧本均差","对白·先","对白·后","对白均差"]]
    for key,title in NAMES.items():
        if key=="final":
            continue
        pairs.append([title]+[signed(s["scores"][tr]["direct"][key][pos]["mean"])
                             for tr in ("script","dialogue") for pos in ("ours_first","ours_second","delta")])
    table(8,"直接交手中的最终版减对手。先、后指最终版在同一对材料中的排列位置。",
          pairs,[3.18]+[2.11]*6,numeric=range(1,7),size=9.3,pad=2.2)
    d=s["scores"]["script"]["direct"]
    para(f'与 BookWorld 比较时，两个位置的剧本分差都为正。与 EvolvingWorld 比较时，最终版在前的均差为 {signed(d["evolving"]["ours_first"]["mean"])}，排在后的均差为 {signed(d["evolving"]["ours_second"]["mean"])}。只评一种顺序会得到相反的判断。交换顺序还伴随模型重新采样，两次读数之间的变化同时包含采样波动。')
    length=s["lengths"]["dialogue"]
    para(f'同取八次发言，最终版和 EvolvingWorld 平均分别有 {length["final"]["mean"]:.0f} 和 {length["evolving"]["mean"]:.0f} 个字符。将取样目标改为相近字数后，双方的对白均差从 {signed(s["scores"]["dialogue"]["direct"]["evolving"]["delta"]["mean"])} 缩小至 {signed(s["scores"]["volume"]["direct"]["evolving"]["delta"]["mean"])}。比较时还要考虑每次发言包含的信息量。')
    head("A.3　实验材料与复核",sub=True)
    para(f'五种方法的 45 局均保留开局摘要、生成版本、读者可见文本和用量。共发出 {s["judge"]["usage"]["calls"]} 次评审请求，其中 {s["judge"]["retries"]} 次为重试。三项评测共得到 4,032 个维度分数及相应记录序号。总分和分差用未舍入值计算，表中分数保留两位小数。')
    para("随作业提交的实验阅读页支持按作品、开局和评分维度定位原句，切换评阅顺序，查看每步的行动记录。选择“机制检验”可以核对成对测试和剧院排演的实际选择。材料清单列出原著段号、持有人和获得条件，便于核对场景改编。")
