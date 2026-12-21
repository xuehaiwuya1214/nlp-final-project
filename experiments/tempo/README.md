# 场景调度实验

[打开评阅记录](../../results/tempo/index.html) · [结果与口径](../../results/tempo/README.md) · [新版报告](../../report/贝克街案卷-场景调度版.pdf)

该实验保留原提交版及其已发布的复测脚本。新版本可在同一浏览器界面里运行，记录、运行预算和生成缓存各自独立。实验代码按 EvolvingWorld 的场景调度思路重新实现，原仓库只在外部对照与校验步骤使用。

## 运行候选系统

在项目根目录双击 `Start-Scene-Lab.cmd`，或执行下面的命令。启动器要求实时连接，使用现有演示服务的本地预算设置。配置环境变量 `DASHSCOPE_API_KEY` 或在终端隐藏输入密钥，空输入会退出。实时调查使用 Qwen，选择历史回放时仍只读原有录制。仅查看本轮轨迹可直接打开 [离线对照页](../../results/tempo/index.html)。

```powershell
python -B -X utf8 -m experiments.tempo.demo --online --open
```

玩家与自主调查共用 `CoupledGame`。控制权只改变福尔摩斯的输入。玩家模式下同伴仍会主动提问，玩家自己决定如何回应。浏览器只显示玩家在场或收到的消息。论文式评审另外使用读者剧本，其中可以出现其他地点发生的事情。

## 代码与对照

| 名称 | 实现 | 干预 |
|---|---|---|
| final | `live.LiveGame` | 上一轮提交的实时内核，保留场景导演、工具、角色记忆、意图与证据检查 |
| evolving | `experiments.study.external` | [EvolvingWorld 原始模拟循环](https://github.com/HKUST-KnowComp/EvolvingWorld/blob/1de26550ccfff105f3ffe9f4b386716446291341/simulation/simulator.py)，远程模式，统一生成模型和开场 |
| relay | `policy.py` | 按实际目击的动作提名下一位回应者，角色自己决定是否开口。异地问答可再延续一轮 |
| scene | `scene.py` | 在 relay 上增加可选的场景目标、角色自主措辞与末轮点名答复 |
| coupled | `coupled.py` | 在 scene 上约束引导性问题和推测，增加实物展示期间由持有者自行决定的记忆说明 |

每次名额分配只向符合在场和可见条件的角色开放。场景目标只能从福尔摩斯当前可用的行动中选一个编号，他可以忽略建议。世界引擎执行移动、时钟、交付和实物状态变更。角色的口头说明按实际说出的片段登记为证词。

## 从 EvolvingWorld 借鉴了什么

[EvolvingWorld（Findings of EMNLP 2026）](https://aclanthology.org/2026.findings-emnlp.1366/) 同时处理角色和世界的更新，论文还构建了来自 57 部书的训练数据。本实验调用作者的远程推理路径，将生成模型统一到 Qwen。复现所用的上游版本是 `1de26550ccfff105f3ffe9f4b386716446291341`。

1. [场景准备](https://github.com/HKUST-KnowComp/EvolvingWorld/blob/1de26550ccfff105f3ffe9f4b386716446291341/simulation/simulator.py#L648-L752) 决定人物、地点和场面，更新每个入场人物的当前动机。我们的实现从已经发生的事件、在场关系和现有合法动作生成建议。人物要经过移动或到期事件才能到场。
2. [场内循环](https://github.com/HKUST-KnowComp/EvolvingWorld/blob/1de26550ccfff105f3ffe9f4b386716446291341/simulation/simulator.py#L782-L1050) 在每次互动后重新选择人物、群体或环境，也能结束场景。我们将选人扩展到查验、抵达和展示之后。调度器读取候选人共同经历的事件，被提名者再用自己的记忆决定是否回应。对话的最终措辞由该角色生成。
3. [角色反思和世界更新](https://github.com/HKUST-KnowComp/EvolvingWorld/blob/1de26550ccfff105f3ffe9f4b386716446291341/simulation/simulator.py#L1052-L1143) 分别修改人物与世界状态。我们保留可追溯的执行条件。发言只能作为具有来源的证词，检查、进入和交付由工具执行。未被听见的发言不进入缺席角色的记忆。

通过 [upstream.py](upstream.py) 使用原始响应离线重放上游作者代码，逐条核对公开文本。前后两轮共 18 局，其中 15 局在首场就达到阅读窗口。新一轮的 87 次互动对应 87 次世界更新判断，其中 23 次给出局部或全局变更标记。固定篇幅时，EvolvingWorld 的优势主要体现在场内连续互动，现有窗口很少覆盖跨场景反思。

## 评测设计

- 先固定原研究的九组文本。将原版内同一步、同地点的相邻记录连起来，保证字符和顺序完全相同。原版与重分段版分别对同一份 EvolvingWorld 剧本匿名换序打分。
- 第一组试跑覆盖三案，比较 final、evolving、relay、scene。定版后单独生成 coupled 的九条轨迹。主对照使用 final、evolving、coupled 三者，每案各三次。第一组的两个基线共用，额外列出第二、三组的结果。比较中同一输入只评一次。
- 生成器统一使用 `qwen3.8-flash`，思考预算 512。每次从共同的三段开场启动，首个达到 1500 非空白字符且包含八句具名对白的完整步作为窗口。两个外部回放审计批次均按原仓库配置，每场最多 12 次互动，总计最多五场。
- 剧本按最接近 1400 非空白字符的完整记录前缀评审。对白取前八句。补充分析可按约 450 字对齐对白。评审模型为 `deepseek-v4.1-flash-1017`，各组合用相反顺序各评一次。每项 1 至 5 分，逐项给出记录号和短评。先合并同一开场的两个顺序，再统计胜平负。多场景记录数和行动步数含义不同。
- 行为指标只比较共享引擎的版本。每对取双方窗口所覆盖的较短步数。共同目击查验要求至少有另一名目击者，接话要求原目击者在同一步、同地点的查验之后向福尔摩斯可听见的范围发言。点名问题只统计有对象且以问号结束的原话，按响应事件关联答复。入账材料是去重的材料编号，包含证词。
- `replay.py` 固定首次符合条件的出示事件及其之前的完整轨迹，关闭当场补充说明后重放到这一步。该组检验事件顺序、对象状态和新增证词，不外推后续剧情。
- `player.py` 使用测试者写的六条输入，单独核查玩家控制权、异地信息和非玩家角色的发言来源。它使用实时模式的思考策略，不进入自主评测得分。
- `narrate.py` 和 `presentation.py` 是独立的呈现实验。两者只读已经公开的事件，禁止改动台词。前者把调度版与三份原始材料分别比较，后者对两种内部方法施加同样的衔接和额外时态检查。原始实验分数始终取原轨迹。旁白改写不会进入角色记忆或网页实时调查。
- 长度检查和结构验证不改变评分量表。格式不完整或引用越界的请求会重试，已计费的失败尝试保留在用量统计中。新一轮估算包含开发变体、后续测试、失败重试及所有评阅。记录位于公开的 [protocol.json](../../results/tempo/protocol.json)。

## 离线核对

```powershell
python -B -X utf8 -m experiments.tempo
python -B -X utf8 -m experiments.tempo.viewer --check
python -B -X utf8 -m unittest discover -s tests -q
```

离线核对只读 `results/tempo` 与前次研究的公开结果，重算匿名评审输入摘要、记录编号、角色发言来源、问答关系和统计量。未随项目分发的模型原始响应和私人记忆只在导出时核查。

运行 `python -m experiments.tempo.viewer` 重新生成可离线阅读的 HTML。准备好 Node、Playwright 和 Chrome 后，可执行 `node experiments/tempo/check-reader.cjs` 检查所有评语对应的行号、顺序和不同屏幕宽度。

生成机另可在设置 `PYTHONHASHSEED=0` 后运行 `python -B -X utf8 -m experiments.tempo.portal`。该检查只向本机演示服务发送请求，按原调用编号取回先前保存的模型输出。本次核对覆盖 12 个会话、116 个行动和 1,260 份已记录的模型输出。九条自主轨迹按全场剧本核对，三条玩家轨迹按主角所见逐步核对。此步骤需要私有调用记录，不产生新评分。

## 本地重新生成

下面的步骤会调用付费服务。复现请使用单独的项目副本和新建的空账本。全部实验进程共用 `runs/tempo/usage.sqlite`，请求前按保守估值预留费用，合计上限见 `protocol.py`。调用中断后重跑相同命令即可从已完成步恢复。外部仓库应位于 `runs/EvolvingWorld`，提交号为 `1de26550ccfff105f3ffe9f4b386716446291341`。

```powershell
$env:PYTHONHASHSEED = '0'
python -B -X utf8 -m experiments.tempo.generate final --online
python -B -X utf8 -m experiments.tempo.generate evolving --online
python -B -X utf8 -m experiments.tempo.review archive --online
python -B -X utf8 -m experiments.tempo.generate relay --rep 1 --online
python -B -X utf8 -m experiments.tempo.generate scene --rep 1 --online
python -B -X utf8 -m experiments.tempo.review fresh --rep 1 --arms final evolving relay scene --tracks script dialogue --online
python -B -X utf8 -m experiments.tempo.generate coupled --online
python -B -X utf8 -m experiments.tempo.review fresh --arms coupled final evolving --tracks script dialogue volume --online
python -B -X utf8 -m experiments.tempo.generate final --rep 1 --extend --steps 18 --online
python -B -X utf8 -m experiments.tempo.generate coupled --rep 1 --extend --steps 18 --online
python -B -X utf8 -m experiments.tempo.review horizon --rep 1 --tracks script --online
python -B -X utf8 -m experiments.tempo.narrate --judge --online
python -B -X utf8 -m experiments.tempo.presentation --judge --online
python -B -X utf8 -m experiments.tempo.player --online
```

`python -B -X utf8 -m experiments.tempo --export --volume --reader --symmetric` 只供原始实验目录使用，导出将更新已发布文件。导出时还需提供上一轮 EvolvingWorld 的私有调用缓存，才能逐条重放上游模拟器并核对公开剧本。重新抽样的轨迹、窗口和分数会有差异。
