# 三部作品、五种多智能体方法的自主实验

[计分协议](PROTOCOL.md) · [总表与原始记录](../../results/study/README.md) · [离线阅读页](../../results/study/index.html) · [课程报告](../../report/贝克街案卷-课程报告.pdf)

## 一、离线重算报告数据

在项目根目录执行。此步骤不访问网络，不读取模型密钥和个人账本。课程提交压缩包与完整 Git 仓库都可用。

```sh
python -B -X utf8 -m experiments.study
python -B -X utf8 -m experiments.study.browse --verify
python -B -X utf8 -m unittest discover -s tests
```

第一条命令从实时人物资料和英文索引重新生成材料映射，检查开局及内核摘要、轨迹顺序和响应关联，按预先确定的长度规则重新取样。它会重建匿名评阅的输入摘要、检查各条引用、重算计分、结案条件及单项测试结果，逐个核对 `summary.json`、`materials.csv` 和 `scores.csv`。第二条命令重建阅读页并比较内容。第三条命令执行自动测试。浏览器交互测试可另用安装了 Playwright 和 Chrome 的环境运行 `node tests/reading_room.js`。

在生成机上，[导出程序](publish.py)另取本地请求账本和角色调用记录，核对最终版及改进前版本的人物原话、信件与对应角色响应。公开的核验信息包括调用标识、正文摘要、已呈现的剧本、评分输入摘要及用量。模型私有草稿、未拆信件的全文、服务凭据及本地账本均留在生成机。离线核对可验证发布文件间的一致性，无法凭摘要独立恢复远端响应或判断评语对错。

## 二、五种方法如何对齐

| 实验名 | 固定代码 | 实际调用 |
| --- | --- | --- |
| 早期版 `prior` | [357f79d](https://github.com/xuehaiwuya1214/nlp-final-project/tree/357f79d5412df08cf615b59a9925e929e4c1c1a7) | 在线自主 `Game.step()`。从统一开局载入角色、地图、途中状态、材料和任务 |
| 改进前 `live` | [34bd17e](https://github.com/xuehaiwuya1214/nlp-final-project/tree/34bd17e171f3a76ab17d20b6056523027ebff4fc) | 初次统一主人公控制器的 `LiveGame` |
| BookWorld | [作者版本 a003716](https://github.com/alienet1109/BookWorld/tree/a00371637ca805bf4625d4610c74764f9d83bdc2) | `Server.simulate_generator`，Free 模式，`scene_mode=1`，中文，BGE-small-zh，精确 L2 检索 |
| EvolvingWorld | [作者版本 1de2655](https://github.com/HKUST-KnowComp/EvolvingWorld/tree/1de26550ccfff105f3ffe9f4b386716446291341) | `StorySimulator.run_snapshot`，remote 模式，以统一模型承担世界和人物推理 |
| 最终版 `final` | [a5c2edb](https://github.com/xuehaiwuya1214/nlp-final-project/tree/a5c2edbed921319f0903cb1f77e0f4b396052bb6) | 实时 `LiveGame`，与玩家共用执行器，全程自主模式 |

三套内部版本由 [native.py](native.py) 从不同代码快照初始化。旧版的 `act` 事件尚无控制人字段。该版本逐步执行无参数的 `step()`，跨步动作仍须能匹配先前的主人公模型调用、目标选择、注意记录及实际行动。

两个作者模拟器的输入与消息格式见 [external.py](external.py)。BookWorld 沿用[适配器](../bookworld.py)连接百炼、读取结构化动作，并将小规模内存索引换成本地向量检索。EvolvingWorld 使用同一生成模型，额外要求以中文表达并保留原字段、动作括号及环境角色。外部世界接收地点描述和带取得条件的观察资料，各自负责演化。它们不运行本项目的物件检查、判定器和答案表。比较的对象是统一开局下的模拟方法，EvolvingWorld 采用开源远程推理路径，未加载论文中的专门训练权重。

三类文本按 [windows.py](windows.py) 和 [review.py](review.py) 提取。只对已经发生的内容计分，删除内部思考标记，保留各自的表达风格。剧本与对白用同一背景，交换两种排列进行评阅。主表按模型、维度、开局逐层平均。直接交手只取对应双方的两次评阅。字符数按非空白 Unicode 字符计算，整条记录的边界会使数量略有浮动。各方法的请求数与词元开销见汇总的 `generation` 和报告表 2。

## 三、从头在线生成

以下步骤会调用收费服务，适合需要重新采样的情况。优先在单独的完整 Git 克隆运行，避免与当前结果混在一起。压缩包只提供当前源码和公开记录。在线重新采样还需要 Git 历史以读取两个旧版本。全程以仓库根目录为当前目录。

先安装可选依赖，下载两份作者代码及 BGE 权重。

```sh
python -m pip install -r requirements-benchmark.txt
git clone https://github.com/alienet1109/BookWorld.git runs/BookWorld
git -C runs/BookWorld checkout --detach a00371637ca805bf4625d4610c74764f9d83bdc2
git clone https://github.com/HKUST-KnowComp/EvolvingWorld.git runs/EvolvingWorld
git -C runs/EvolvingWorld checkout --detach 1de26550ccfff105f3ffe9f4b386716446291341
python -B -X utf8 -m experiments.retrieval
python -B -X utf8 -m experiments.study.common
```

保持 Python 的字符串哈希种子一致。PowerShell 使用 `$env:PYTHONHASHSEED = '0'`，Bash 使用 `export PYTHONHASHSEED=0`。未配置 `DASHSCOPE_API_KEY` 时，在线命令会在终端单独提示隐藏输入。实验共享 `runs/study/usage.sqlite` 的累计估算上限，默认 42 人民币。实际费用与模型可用性以百炼账户为准。

```sh
python -B -X utf8 -m experiments.study.generate --arm prior --batch series --repeat 3 --long --online
python -B -X utf8 -m experiments.study.generate --arm live --batch series --repeat 3 --long --online
python -B -X utf8 -m experiments.study.generate --arm final --batch series --repeat 3 --long --online
python -B -X utf8 -m experiments.study.generate --arm bookworld --batch series --repeat 3 --online
python -B -X utf8 -m experiments.study.generate --arm evolving --batch series --repeat 3 --online
python -B -X utf8 -m experiments.study.review --replicates 1 2 3 --tracks script dialogue volume --workers 4 --online
python -B -X utf8 -m experiments.study.generate --arm final --batch planning --plan --long --online
python -B -X utf8 -m experiments.study.continuation --arm live --online
python -B -X utf8 -m experiments.study.continuation --arm final --online
python -B -X utf8 -m experiments.study.access --online
python -B -X utf8 -m experiments.study.access --test --online
python -B -X utf8 -m experiments.study.transfer --online
```

本地种子控制模拟器中的本地采样。远端推理会随请求变化。发生中断时可用同一参数继续，有效输出会保留。用于开发的在线诊断、路线修复测试与调参试局均不加入正式比较。阅读页与报告收录本次实际结果。若重新运行，请为新一批结果另作分析。

## 四、从本地运行记录导出

以下命令在单独的重跑目录使用。它们生成新的结果文件，最后一条重新生成离线阅读页。

```sh
python -B -X utf8 -m experiments.study.publish --plans
python -B -X utf8 -m experiments.study.continuation --publish
python -B -X utf8 -m experiments.study.travel
python -B -X utf8 -m experiments.study.causal
python -B -X utf8 -m experiments.study.audience
python -B -X utf8 -m experiments.study --write
python -B -X utf8 -m experiments.study.browse
```

现场干预只在发生改变的那一步检查反事实结果。信件时机、来源替换、收话差异和路线执行均单列，不折算成文字评分。正式时限后仍未结束的实时版本，续跑时会先无调用重建前缀，再沿用原控制器发出新的模型请求，最多到第 60 步。路线实验默认使用九局正式轨迹。若生成机还保留了完整的三局开发记录，程序也会单列其结果。
