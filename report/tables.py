"""Report tables and analysis driven by verified responses in results/study/."""
from layout import head, para, fig, table
from chart import COMPS, fmt, signed

NAMES = dict(**COMPS, final="最终版")
WORKS = dict(students="三个学生", league="红发会", hound="猎犬")


def per(n, k):
    return f"{n/k:.1f}"


def experiment_setup(s):
    head("5　实验设计", new=True)
    head("5.1　对照方法与实现", sub=True)
    para("在开发局定位路线中断等问题后，我们固定最终版代码与评测协议。三部作品各独立启动三次，每次让五种方法从相同的三段开场出发，共生成 45 局。主人公全程由模型控制。每局从空的调查记录开始，重新生成所有角色的后续行动。")
    para("内部对照包括统一玩家与自主模式之前的在线版本（早期版）和本轮修改前的实时版本（改进前）。最终版加入定向传递关系、按地点保存的查证机会、跨地点执行记录，并调整旅途中人物的交谈与发言核验。三个版本均用 ReAct，另以最终版运行三局 Plan-and-Solve。")
    para("BookWorld 使用作者代码的 Free 模式，由世界智能体调度各角色，接入本地 BGE 向量检索和兼容的解析接口。EvolvingWorld 使用作者的远程推理模式，保留角色与世界更新逻辑，补充中文输出要求。我们将人物经历、起点、动机和地点资料转换为各自的输入结构。两者独立推进世界，参与文本评测。处置判定依赖本项目的工具和材料编号，只在内部版本间比较。")
    head("5.2　控制模型和阅读量", sub=True)
    para("全部方法使用 Qwen3.8 Flash，每次请求的思考预算为 512 个词元。各框架沿用各自的动作单位和生成长度设置。共同开场、模型思考和后台计划不计入文本。首次同时达到 1,500 个非空白字符及 8 次署名发言时锁定候选前缀，或在对应上限处截取。表 2 统计取得候选前缀的实际开销。")
    keys = dict(prior="357f79d",live="34bd17e",bookworld="a003716",evolving="1de2655",final=s["runtime"][:7])
    limits = dict(prior="40 步",live="40 步",bookworld="6 轮",evolving="5 场，每场 12 次",final="40 步")
    data = [["方法","版本","单局上限","请求数","输入 / 千","输出 / 千"]]
    for a,n in NAMES.items():
        b=s["generation"][a]
        u,k=b["window"],b["runs"]
        data.append([n,keys[a],limits[a],per(u["calls"],k),per(u["input"],1000*k),per(u["output"],1000*k)])
    table(2,"平均每局取得候选文本的模型开销。输入、输出均以千词元计，输出含思考。",data,
          [3.3,2.06,3.85,1.77,2.43,2.45],numeric=(3,4,5),size=9.5,pad=1.8)
    times=lambda opponent: s["generation"]["final"]["window"]["calls"]/s["generation"][opponent]["window"]["calls"]
    para(f'取得候选文本时，最终版的平均请求数是 BookWorld 的 {times("bookworld"):.2f} 倍、EvolvingWorld 的 {times("evolving"):.2f} 倍。角色决策、措辞和核验分次进行，因而增加了调用开销。')
    head("5.3　匿名换序评审", sub=True)
    para("剧本取最接近 1,400 字符的完整记录前缀，包含不同地点的行动、对白与旁白。对白只取前 8 次署名发言。若一方不足，则按同组最短者统一降低目标。考虑位置和篇幅偏好[8]，每对材料交换 A、B 顺序各评一次，另按接近 450 字符的发言前缀对最终版与四个对手补做比较。")
    para("DeepSeek V4.1 Flash 读取相同的开场、人物资料及匿名文本，逐项给出 1 至 5 分、行号和评语。1 分表示关键前提受损，3 分表示基本成立，5 分要求多处细节相互支持。评审温度为 0.1。对缺项、引用越界等无效响应重试，所有符合格式的评分均保留。")
    para("每组五种方法共有十个无序对。两个文本任务各评两种排列，九组开局共 360 次有效评阅，补充比较 72 次。主表在每个维度上依次平均两个位置、四个对手、同作三次开局和三部作品。各项结果按九组开局作描述性比较。")


def leaders(board, dims):
    return [(i,j) for i,a in enumerate(NAMES,1) for j,k in enumerate(dims,1)
            if max(d[k] for d in board.values())-board[a][k]<1e-7]


def ratings(s):
    head("6　实验结果",new=True)
    head("6.1　剧本与对白的整体表现",sub=True)
    for j,track in enumerate(("script","dialogue")):
        board = s["scores"][track]["board"]
        if not j:
            dims=["CF","KB","CA","CR","PC","IS","WQ","mean"]
            names=["方法","人物","知情","因果","自主","节奏","沉浸","表达","均分"]
            widths=[3.1]+[1.6]*8
            text="剧本七维评分（满分 5）。各列最高分加粗，均分按未舍入的各项得分计算。"
        else:
            dims=["VO","RE","NA","mean"]
            names=["方法","声口辨识","回应质量","对白自然度","均分","平均字符数"]
            widths=[3.1,2.65,2.65,2.85,1.8,2.82]
            text="等发言次数的对白评分（满分 5）。末列含角色名及标点，不参与计分。"
        rows=[names]
        for a,name in NAMES.items():
            r=[name]+[fmt(board[a][k]) for k in dims]
            if j:
                r.append(f'{s["lengths"][track][a]["mean"]:.0f}')
            rows.append(r)
        table(j+3,text,rows,widths,numeric=range(1,len(names)),size=9.5,pad=1.8,line=14.0,highlight=leaders(board,dims))
    fig(5,"impact","九组开局的直接分差，三列按剧本、等发言数对白、近似等字数对白分别绘制。",
        "每个点为同一次开局两种排列的平均分差。深色竖线取九组均值，重合的点相互遮盖。")
    para("表 3 各列依次衡量人物忠实度、知识边界、世界因果、自主与新意、互动节奏、场景沉浸感和剧本表达。表 4 只保留对白。图 5 只取两种方法直接交手的评阅，反映对手改变时的相对表现。")


def mechanisms(s):
    head("6.2　角色按哪些信息行动（RQ1）", sub=True, new=True)
    para("我们设计了 24 组信息不对称测试，每部作品 8 组。每组固定约定内容和四个可选行动，只改变某人是否听见低语或拆开来信。半数测试在已有约定上修改安排。角色应执行亲自获知的最新安排，未得到更新时沿用旧约定或另行询问。三种输入各测 48 次，生成温度设为 0。开发组与测试组更换话题及收话人。")
    rows = [["角色看到的输入","低语正确","信件正确","合计正确","成对正确","未授权暴露"]]
    for k,l in (("shared","完整记录和听众信息"),("projected","仅个人记录"),("addressed","个人记录和传递关系")):
        z=s["memory"][k]
        rows.append([l,f'{z["speech"]}/24',f'{z["mail"]}/24',f'{z["correct"]}/48',f'{z["both"]}/24',f'{z["hidden_exposed"]}/24'])
    table(5,"测试组的行动选择。成对正确要求两种条件同时答对，末列统计不应获知的正文进入输入的次数。",
          rows,[4.45,2.2,2.2,2.2,2.2,2.64],numeric=range(1,6),size=9.2,pad=2.6,highlight=[(3,3),(3,4),(3,5)])
    fig(6,"addressee","华生亲耳听见变更或由苏姆斯听见，比较显式标记传递关系前后的选择。",
        "测试组的一对输入。华生只有在自己听到变更后才应改带法文词典。")
    para("只标明“低语”时，八次错误全部来自角色没有采用刚收到的新安排。补上“我就是收话人”一类说明后，24 组的两个条件均选择正确。完整记录组也全部答对，未采用输入中无权获知的消息。定向记录保留了同等任务表现，同时从输入中排除了这 24 条消息。")
    a=s["audience"]
    para(f'我们进一步重放最终版九局，核对 {a["lines"]} 次发言，其中包括 {a["private"]} 次低语。实际写入 {a["delivered"]} 条角色记忆，另有 {a["excluded"]} 个角色与发言的组合不在接收范围。逐项检查发现漏记 {a["missed"]} 条、误投 {a["unexpected"]} 条。个人视图共检索这些原话 {a["retrievals"]:,} 次，跨出接收范围 {a["retrieved_outside"]} 次。该检查覆盖程序的记录转发，台词中自行补出的事实仍需单独核对。')
    head("6.3　角色决定能否改变世界（RQ2）",sub=True)
    z=s["causal"]
    para(f'我们为三部作品的 {z["relations"]} 条比对规则逐一替换前提。每次先让角色实际观察全部材料，再仅把一项改成由华生说出相同的文字。{z["matched"]} 组中的工具列表和执行结果都随来源改变。在图 3 中，听到正确的右靴厂记可以引发追问，却无法直接完成两靴比对。')
    para(f'我们再从九局中截取涉及出示物件、借用文具或进入现场等操作的交涉。保留现场、请求和角色原话，在写入结果之前复制状态，只撤销角色的配合决定。共得到 {z["requests"]} 次有效检查，其中 {z["accepted"]} 次同意，实际新增 {z["committed"]} 次对应记录。原本成功的操作在撤销配合后仍生效 {z["withdrawn"]} 次，未获得同意却新增记录 {z["without_permission"]} 次。')
    para("这两项干预分别检查证据的来源和行为的授权。前一项穷举已编码的比对规则，后一项只改变真实轨迹中的一个执行条件。反事实分支在该次操作后立即停止，后续局势仍由原轨迹呈现。")


def long_runs(s):
    head("6.4　跨地点执行与长程任务（RQ3）",sub=True,new=True)
    rows = [["版本","证据齐备","已提交","处置正确","三个学生","红发会","猎犬"]]
    def line(label,z):
        d=z["total"]
        rows.append([label,*[str(d[k])+"/9" for k in ("reached","submitted","correct")]]+
                    [str(z["by_case"][c]["correct"])+"/3" for c in WORKS])
    for a in ("prior","live","final"):
        line(NAMES[a]+" · 40 步",s["long"][a])
    for a in ("live","final"):
        line(NAMES[a]+" · 60 步",s["continuation"]["long"][a])
    table(6,"三个内部版本的自主调查。后三列为正确处置数，续跑保留已终止各局的结果。",rows,
          [3.25,2.22,1.86,2.35,2.39,1.89,1.93],numeric=range(1,7),size=9.5,pad=1.7,line=14.2)
    fig(7,"trajectories","对比各开局中改进前和最终版的每一步材料增长、首次证据齐备及正确提交。",
        "同一作品的三次开局各占两行。竖条表示本步新增材料，右侧阴影为探索性续跑。")
    t=s["travel"]["evaluation"]
    a=s["agency"]["final"]
    para(f'我们重放改进前的 {t["steps"]} 步，提取主人公已选定的全部 {t["choices"]} 次异地目标。保持目标和当时所见地图不变，允许执行器查看全部合法出口后，走对第一步的次数由 {t["before"]} 次升至 {t["after"]} 次。最终版共选择 {a["chosen"]} 项计划，其中 {a["multi"]} 项实际跨越多步，{a["multi_reached"]} 项完成到访或尝试了目标操作。')
    plan=s["planning"]
    para(f'补充的 Plan-and-Solve 在三局中共触发 {plan["agency"]["plans"]} 次规划，{plan["long"]["total"]["reached"]} 局证据齐备，{plan["long"]["total"]["correct"]} 局正确提交。三局各取自一部作品，仅用于观察规划控制器的运行。')
