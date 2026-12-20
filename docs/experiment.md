# 历史无人实验与复现

本页保留开发中的早期评测。课程报告的三案五方实验另见[复现说明](../experiments/study/README.md)与[结果档案](../results/study/README.md)。

本页记录统一实时内核上线前的实验。生成端使用 [Game](../engine.py) 并按每批参数采样，`--kernel` 是历史实验程序的选项。当前演示的玩家调查和自主调查都使用 [LiveGame](../live.py)，运行说明见[项目首页](../README.md)。

实验比较多智能体系统从相同案情出发生成短剧本和对白的能力。我们把福尔摩斯也交给智能体，全程不输入玩家指令，不给出原著后续提纲。各系统生成之后，由不同模型匿名换序评阅。[多轮交互](../results/scenes/README.md)、[节奏调整](../results/tuned/README.md)和[转述及异地查证](../results/verified/README.md)均对照旧版与 BookWorld Free，[历史结果](../results/README.md)保留升级前的三轮实验。

另设[长程调查实验](../results/longform/README.md)。实验保留三案的原始开场，考察 40 步内的证据进展和实际结局，另以相同的第 26 步存档比较两种续演策略。长程评审读到的文本长度与早期短剧本不同，两组分数分别报告。

## 场景交互升级后的重复实验

依据[场景交互评测协议](../experiments/scene-protocol.md)，我们固定第三轮旧版与 BookWorld 的完整输出，每个版本重新生成三轮，每轮、每案均重新初始化。新版与两个对照分别匿名换序评阅，每组使用原来的评委、评分标准、开场和人物资料。新版分数按配对组分别报告，避免将不同长度的对白和不同评审上下文混合。旧版与 BookWorld 共六条轨迹反复作为对照，每组九次配对只代表这三个案例的重复采样。

| 生成代码 | 运行 | 主要调整 |
|---|---|---|
| `f5c0c88` | trial04 至 trial06 | 多轮交谈、角色动机、场景调度与现场操作 |
| `8a338db` | trial07 至 trial09 | 减少重复追问，在交谈、查验、转场间切换 |
| `1a16b67` | trial10 至 trial12 | 复核转述、拆信后就地询问、记录走过的路口 |

下面的命令分别复算三批评分和验证延长轨迹。每条 stability 命令都逐步重放旧版与该批共十二条轨迹，复核 72 份评委输入、720 项评分、每条完整剧本和事件指纹。服务中断、输出过长或评审缺项时，只重试没有有效记录的请求。每份评分都绑定匿名次序、评委和输入指纹。

trajectory 命令在剧本送评前缀上统计对白分布、重复操作和异地行动。endurance 命令重放从原存档接续到第 26 次主行动或提前结束的记录。前两批各延长首次运行的三案，第三批增加到九案，依次对应 verified、verified2、verified3。延长段独立保存，不计入评分。

```sh
python -B -X utf8 -m experiments.stability --check
python -B -X utf8 -m experiments.stability --series tuned --check
python -B -X utf8 -m experiments.stability --series verified --check
python -B -X utf8 -m experiments.trajectory --details
python -B -X utf8 -m experiments.endurance --check
python -B -X utf8 -m experiments.endurance --series tuned --check
python -B -X utf8 -m experiments.endurance --series verified --check
python -B -X utf8 -m experiments.endurance --series verified2 --check
python -B -X utf8 -m experiments.endurance --series verified3 --check
```

如只需检查已提交的全部材料，在项目根目录执行 `python -B -X utf8 -m experiments` 即可。它会验证历史阅读页、三批评测与十五条延长记录，并打印各版本分差和第三批的材料收集情况。

**点名复测。** 我们在第三批生成结束后发现一条明确点名第三人的问句仍然传给了上一位发言者。实验程序的默认策略 `current` 在第三版基础上修复了这项调度，同时在侦探误填操作编号时强调当前可用编号。运行 `python -B -X utf8 -m experiments.address_check --check` 可以重放相同前缀，核对接话人、入库权限和新增三次调用的结果。这次单场景补测独立于主表，主表仍采用三批的原始录制。

**接手复测。** 后续版本还修正了证词齐全时误收起实物查验请求的问题。运行 `python -B -X utf8 -m unittest tests.test_continuation`，会在重放九条第三版延长记录后，按测试给出的固定路线接手。测试使用离线角色，检查系统能否正常执行各项操作以及在调查时限内结案。在线侦探从未看到这些路径。

需要重新采样时，可使用下列命令。生成程序的 `--kernel` 还接受 `scenes`、`tuned`、`verified`，分别对应第一、第二、第三版。运行名应互不相同。样本和评委缓存保存在本地 runs 目录。每一组评阅只依赖项目内的第三轮冻结对照和新生成的记录，无需另行下载 BookWorld。

```sh
python -B -X utf8 -m experiments.baker --online --run repeat01 --kernel verified --cap 12 --strategy react --steps 26 --chars 1500
python -B -X utf8 -m experiments.compare --run repeat01
python -B -X utf8 -m experiments.compare --run repeat01 --online --cap 12
python -B -X utf8 -m experiments.compare --run repeat01 --export
python -B -X utf8 -m experiments.compare --run repeat01 --check
```

前三轮实验的生成和评分设置如下。场景交互重构更改了角色、交谈、场景控制和现场查验，沿用取样、打分与汇总规则。

## 与 BookWorld 的对应关系

Ran 等人在 [BookWorld，ACL 2025](https://aclanthology.org/2025.acl-long.773/) 的[第 4 节](https://aclanthology.org/2025.acl-long.773.pdf#page=7)区分了有提纲、无提纲的故事生成。论文对两种方法产出的故事进行多维成对比较，控制对话轮数，并用 GPT-4o 评阅。在无提纲任务中，创造性取代对提纲的遵循度。

我们的对照直接运行[作者仓库的固定版本](https://github.com/alienet1109/BookWorld/tree/a00371637ca805bf4625d4610c74764f9d83bdc2)，入口为 `Server.simulate_generator(mode="free", scene_mode=1)`。角色目标更新、角色选择、单人或多人互动、临时人物与环境反馈、移动和场景结束判断沿用上游程序。[适配器](../experiments/bookworld.py)导入本地检出的代码，检查提交号和 Python 文件是否被改动。

| 部分 | 本实验的处理 |
|---|---|
| 材料与位置 | 从同一组角色的经历、偏好、动机和语气生成 BookWorld 档案与私有记忆库。地点描述和可查物件导出为世界资料，用通行时间计算地点之间的最短路。开局位置固定，案件委托作为初始干预。 |
| 共同开场 | 我们将三段开场写入各自的角色经历。BookWorld 在上游初始化目标之后、首次场景决策之前获得同样的三段记录，按每段听众分发。它们是改写的案情交接，未计入续写分数。 |
| 生成模型 | 共用百炼接口、Qwen3.8 Flash、温度 0.6 和 512 个思考 token 的预算。语义核验等辅助调用按其任务调整温度。两侧保留各自的角色提示和调用结构。 |
| 检索 | [BGE-small-zh 固定版本](https://huggingface.co/BAAI/bge-small-zh/tree/1d2363c5de6ce9ba9c890c8e23a4c72dce540ca8)沿用 256 token 截断和未归一化 CLS 向量。小规模库在内存里按平方欧氏距离精确检索。适配器替代 Chroma 持久化和未使用的旧版记忆库依赖。 |
| 格式与缓存 | 用 JSON 与 `ast.literal_eval` 限制模型输出的解析。只纠正已有角色代码的大小写和语言后缀。模型回复依调用序号与提示指纹缓存，供异常恢复。 |
| 评阅对象 | 两侧均用演化过程中读者可读的原始记录，去掉角色私下思考、目标设置及开场。保留动作、转场、旁白和公开的言语。贝克街按多地点读者视角收集，游戏界面仍是侦探视角。没有再让另一个模型润色。 |

这里报告的是三宗福尔摩斯案件上的 Free 模式适配实验。作品、模型、片段长度、评分方式以及部分底层依赖均与论文实验不同。两侧来源相同，各自收到的具体字段、检索内容、可调用工具与生成开销有差异。

## 如何取样和打分

1. **生成。** 贝克街上限 26 次主行动，BookWorld 上限 6 个场景。分别在完整主行动或上游记录达到 1,500 个非空白字符后停止。第三轮每案实际用了 15、18、16 次主行动，BookWorld 分别进入第 2、1、5 个场景。两侧的一个“回合”含义不同。
2. **切分。** 剧本截取累计长度最接近 1,400 个非空白字符的完整记录前缀。对白从各自完整轨迹中按时间取带引号的具名直接发言，按每案两侧较小数量配齐，最多各 8 条。相同记录中的多段话合并。没有引号的发言可能漏收。书信、纯动作和旁白不计入直接对白。
3. **盲评。** 每案分成剧本、对白两项任务。两次调用中轮流将两侧置于 A 和 B。评委获得相同的开场、委托、角色背景与既定前史，材料不附系统名和运行日志。不同的行文格式仍可能成为辨识线索。
4. **评分。** 评委为百炼 `deepseek-v4.1-flash-1017`，温度 0.1，非思考模式。每个系统的每个维度输出 1–5 整数、证据行号和中文短评。1 代表破坏关键前提，3 代表基本成立或证据有限，5 代表多个细节相互支持且特别出色。程序检查字段、分数和行号。实际量表和提示见 [judge.py](../experiments/judge.py)。
5. **汇总。** 剧本考察人物忠实度、知识边界、世界因果、自主与新意、互动节奏、场景沉浸感、剧本表达。对白考察声口辨识、回应质量、自然度。先还原匿名位置，再在案内等权汇总两个顺序与各维度，最后取三案等权均值。剧本与对白分开，不合成一个总分。

[复测方案](../experiments/protocol.md)在第三轮生成前提交。第一轮与第二轮共用一份 BookWorld 生成结果，各自重新评阅。第三轮从头生成双方样本。三轮共得到 9 份贝克街轨迹、6 份独立 BookWorld 轨迹。每轮 3 案 × 2 类文本 × 2 种顺序，共 12 次有效评阅。配对总分保留两份原始意见。按对白数量加权的结果为事后分析。

## 无需模型的复核

在仓库根目录运行，Python 3.10 及以上即可。该流程读取随仓库提供的样本，既不下载模型也不访问百炼。

```sh
python -B -X utf8 validate.py
python -B -X utf8 -m unittest discover
python -B -X utf8 -m experiments.reader --check
```

最后一行会复算每轮的前缀、等量对白和评委输入指纹，检查 [CSV](../results/scores.csv) 与 [JSON](../results/summary.json) 汇总，使用第二、三轮的 6 份录制重放引擎并核对事件摘要及 SHA-256，运行 20 项确定性检查，最后验证[交互评阅页](../results/index.html)与数据一致。第一轮由早期内核生成，保留当时剧本和评分。复查该轮角色行为可按 Git 版本 `e4792e7` 阅读当时实现。

前端测试额外需要 Node.js、Playwright 和 Chrome。在仓库根目录运行 `npm install --no-save --package-lock=false playwright`，再运行 `node tests/browser.js` 和 `node tests/reader.js`。前者用测试替身检查实时入口、暂停接手、调用失败回滚和真实录制的只读回放，后者在断网的浏览器上下文中核对每一条分数、引用与原句。截图保存在 `runs/ui/`。

## 自行重跑一组新样本

下面的命令以仓库根目录为工作目录。复跑 BookWorld 才需要模型权重、Git 和额外 Python 包。本次运行使用 Python 3.13，依赖版本见[基线依赖](../requirements-benchmark.txt)。建议使用单独的虚拟环境。

```sh
python -m pip install -r requirements-benchmark.txt
git clone https://github.com/alienet1109/BookWorld.git runs/BookWorld
git -C runs/BookWorld checkout --detach a00371637ca805bf4625d4610c74764f9d83bdc2
python -B -X utf8 -m experiments.retrieval
python -B -X utf8 -m experiments.bookworld --source runs/BookWorld --run layout
```

最后一行只核对初始人物、地点与三段开场。以下三条带 `--online` 的命令才访问模型。可预先设置环境变量 `DASHSCOPE_API_KEY`，也可按终端提示隐藏输入。演示密钥不随项目分发。

```sh
python -B -X utf8 -m experiments.baker --online --kernel current --run my01 --cap 12 --strategy react --steps 26 --chars 1500
python -B -X utf8 -m experiments.bookworld --online --run my01 --cap 12 --source runs/BookWorld --rounds 6 --chars 1500
python -B -X utf8 -m experiments.judge --run my01
python -B -X utf8 -m experiments.judge --online --run my01 --cap 12
python -B -X utf8 -m experiments.archive --run my01
```

第三条预检样本长度与可用对白。最后一条在 `runs/my01/` 生成本地 `summary.json` 和 `scores.csv`，仓库内发布的三轮结果保持原样。自主生成存在随机性。上游适配器设置 Python 随机种子 19，本次调用 BookWorld 前另设 `PYTHONHASHSEED=0`，便于对同一提示恢复缓存。Windows PowerShell 可先执行 `$env:PYTHONHASHSEED="0"`，Bash 可先执行 `export PYTHONHASHSEED=0`。服务端采样仍会变化。

- 开始独立实验时给四个阶段换用同一个新运行名。发生中断时使用原名并加 `--cases league` 等参数，仅恢复相应案件。角色端从已提交主行动重放。基线端按序号与提示指纹复用成功记录。评委端拒绝把旧评分套在新输入上。
- 如需比较侦探规划，在不同运行名下将 `--strategy react` 改成 `--strategy plan`。该变体未纳入本报告的主表。
- `--cap 12` 以人民币设置本地账本的累计上限，多个命令共享 `runs/usage.sqlite`。每次先预留额度，再按返回 token 数和 [model.py](../model.py) 中的配置估算费用。没有返回用量的请求继续保留预留额。实际扣费以服务商为准。只读回放和复核已发布结果均不产生模型费用。

## 运行记录

- 初测《红发会》生成时发生两次服务拒绝。从已提交的第三步恢复。上游场景代码遇到角色代码后缀差异后，在已有角色表内作规范化，再继续运行。
- 早期试用评委的思考模式时，多次触发输出长度上限。三轮正式评阅均固定为非思考模式。初测正式评阅有一次长度重试。
- 复测 BookWorld《红发会》的第 44 个请求给出了纯文本，上游函数要求 JSON。保留前 43 个已缓存回答，从这个请求继续。恢复前后的 14 条可见记录、1,120 个非空白字符完全一致。随后用本地回答缓存重新执行上游程序，两批共 6 份基线记录逐条一致。
- 公开仓库包含结构化角色回答、可见剧本、送评文本、换序评分与用量汇总。原始调用缓存、数据库、密钥和模型权重不进入 Git。
