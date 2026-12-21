# 贝克街案卷

贝克街案卷是一个面向交互式小说世界的多智能体系统。我们以三部福尔摩斯小说为例，保留开场前已经发生的事实，让人物从各自掌握的信息出发行动。你可以扮演福尔摩斯，也可以让模型接替调查。**两种方式共用一局世界，只切换福尔摩斯的控制者。** 其余人物依据各自的记忆、所见与目标决定怎样行动、是否开口、透露哪些信息。

## 混合版与三版对照

在 `hybrid` 分支，双击 **[Start-Hybrid.cmd](Start-Hybrid.cmd)** 进入实时调查。世界智能体在人物共同目击一次行动后提名回应者，角色可以追问、补充或保持沉默。侦探沿自己的调查计划移动和查验，世界引擎根据实际发生的事件更新各人的记录。

| 目的 | 入口 |
|---|---|
| 使用混合版实时交互或自主调查 | [Start-Hybrid.cmd](Start-Hybrid.cmd) 或 `python -B -X utf8 -m experiments.hybrid.demo --online --open`。需要百炼密钥，按量计费 |
| 离线对比三个版本 | 下载后在浏览器打开 [三版对照页](results/hybrid/index.html)。点击评语中的行号核对原句，页面下方可逐步查看福尔摩斯能听到哪些发言 |
| 核对三版分数与机制 | [评测结果与复现](results/hybrid/README.md) · [内核](experiments/hybrid/game.py) · [逐次取消提名](results/hybrid/probes.json) |

三篇各取一次开局。近似等篇幅下，混合版剧本均分为 3.60，世界因果为 3.75。按前八步比较，场景调度版的互动节奏领先。两种口径下的剧情进度不同，详细分数和逐案差异见对照页。以下课程报告与前两轮实验保留原有结果。

## 上一轮场景调度实验

[场景调度版课程报告 PDF](report/贝克街案卷-场景调度版.pdf) · [可编辑 Word](report/贝克街案卷-场景调度版.docx) · [场景调度实验](results/tempo/README.md) · [逐句对照阅读](results/tempo/index.html)

场景调度版将一次交互分为提名、角色回应和实际执行。世界智能体根据在场者的共同经历提名下一位参与者，角色可以拒绝，世界引擎核对物件、许可和时间。三部作品的九组自主模拟中，调度版对定向问题的获答率由 77.4% 提高到 96.6%，近似等字数对白直接比较提高 0.50 分。基础版在固定篇幅内的因果评分更高，因此保留两种启动方式及原有前端。

| 用途 | 入口 |
|---|---|
| 体验场景调度版 | [Start-Scene-Lab.cmd](Start-Scene-Lab.cmd) 或 `python -B -X utf8 -m experiments.tempo.demo --online --open`。需配置模型密钥 |
| 运行基础版 | [Start-Demo.cmd](Start-Demo.cmd)，下方的启动说明适用于基础版 |
| 不调用模型，阅读第二轮轨迹 | 下载仓库后打开 [results/tempo/index.html](results/tempo/index.html)，可以核对两次换序、评语与对应原句 |
| 复核第一轮 | [第一轮报告](report/贝克街案卷-课程报告.pdf) · [五方实验](results/study/README.md) · [逐句评审和长程轨迹](results/study/index.html) |

![角色智能体、世界智能体与世界引擎的职责和事件流](report/figures/turn-model.svg)

将仓库下载到本地，直接用浏览器打开 `results/study/index.html`，可以按作品、开局和维度查看匿名评语对应的原句。展开「定位报告中的实例」可跳到当时的行动、人物发言与模型调用。打开「机制检验」可交换收话人、改变信件送达时间或撤销角色配合，查看已归档的成对结果。离线阅读不需要密钥，包含剧情细节。

[多智能体内核](docs/method.md) · [原著与案件数据](data/README.md) · [历史对照实验](docs/experiment.md) · [长程调查记录](results/longform/README.md)

![贝克街案卷首页，选择三个学生、红发会或巴斯克维尔的猎犬](docs/home.png)

## 启动

需要 Python 3.10 及以上版本和现代浏览器。应用只使用 Python 标准库。Windows 可双击 [Start-Demo.cmd](Start-Demo.cmd)，也可以在项目根目录运行以下命令。

```sh
python -B -X utf8 server.py --port 0 --open
```

- **实时调查**使用百炼 `qwen3.8-flash`。程序优先读取环境变量 `DASHSCOPE_API_KEY`，也可以在终端隐藏输入密钥。加 `--online` 可要求以实时模式启动。
- **历史回放**可在默认启动时直接按回车进入。加 `--offline` 会忽略环境中的密钥。回放使用已保存的模型输出，只能观看、暂停、单步和查阅记录。播放结束后仍保持只读。
- **费用与进度**　服务只监听本机。实时调查会把相关输入和角色上下文发至百炼，按量计费。可用 `--cap` 将本项目账本的累计上限调低，默认及最高为 45 元。费用按用量估算，实际金额以服务商为准。关闭服务后会话失效。

## 从玩家切换到自主调查

1. 选一桩委托，点击建议、展开「全部行动」或输入一句话。例如在《红发会》询问“威尔逊先生，您抄书期间能离开那间屋吗？”用“我怀疑……”可以记下待核实的推测。
2. 打开右上角「案卷」，选择「自动一步」让智能体决定福尔摩斯的下一步。选择「自主调查」可连续推进。点击「暂停并接手」，当前回合结束后即可继续提问，人物记忆、位置、证物与时钟全部保留。
3. 在「案卷」展开「本局已记录 N 次模型返回」，核对你和千问各自控制了几步，按回合查看福尔摩斯听见的角色对白。草稿数包括重写和场外交谈，总数还包括决策和核验。固定开场、查看手记或部分现场操作可以不产生调用。
4. 等待超过三秒时，页面会显示当前模型任务的大致阶段。若服务失败或额度不足，系统回滚本步状态并提示重试。已经发出的请求仍可能计费。

实时局中选择「观看 Qwen 录制」可单独浏览早期实验。回到书桌再选同一案件，即可回到实时书签。

## 三个案件

| 案件 | 可以尝试的调查 | 观察重点 |
|---|---|---|
| 三个学生 | 当面询问班尼斯特，再私下核实座椅与校样的细节 | 人物立场、听众和可作证的范围 |
| 红发会 | 先调查当铺与银行的位置，再决定在哪里谈布防 | 谁听到了计划，消息能否及时送达 |
| 巴斯克维尔的猎犬 | 从帕丁顿出发，选择在伦敦查证或去庄园与华生会合 | 异地调查、书信、旅行耗时与证词来源 |

[LiveGame](live.py) 复用 [Game 的回合执行器](engine.py)。[角色智能体](agents.py) 共享模型权重，分别维护个人状态。[世界智能体](direction.py) 解释行动、协调发言和场景进展，[世界引擎](world.py) 检查位置、时间、物件和证据。开场、场景素材、物证和结案条件经过人工整理。开场后的其他角色台词和信件须能追溯到本轮对应角色的模型输出。

## 实验与复核

| 材料 | 如何解读 |
|---|---|
| [五方自主实验](results/study/README.md) | 课程报告采用这批结果。五种方法各重新启动九局，逐对换序评分。原著材料、剧本片段、模型响应标识、长程轨迹和单项干预可以离线核对。 |
| [统一内核在线试跑](results/live/README.md) | 包含三案的玩家操作、全程自主调查和两次中途接手，可逐步核对角色发言与模型调用。 |
| [BookWorld Free 对照](results/README.md)与[交互策略迭代](results/iterations.md) | 历史无人实验使用 Qwen3.8 Flash 生成，DeepSeek V4.1 Flash 匿名换序评阅，满分 5 分。第三轮双方重新生成三案。第 4 至 12 轮沿用第三轮对照文本，分别评估不同版本的短剧本与对白。 |
| [长程调查](results/longform/README.md) | 单独记录早期无人调查的证据进展、时限和结案情况。可阅读[《红发会》完整样本](results/longform/stage04/league.md)。 |
| [旧版路线回归](results/play/README.md) | 固定输入、预写回复、零模型调用。包括《猎犬》的 67 步操作。代码隔离在 [tests/legacy](tests/legacy/)，仅用于重现旧版行为。 |

五方实验固定当前内核 `a5c2edb`。历史各组数据对应各自生成时的实现，可打开 [results/index.html](results/index.html) 查看早期实验。

以下命令可离线核查原文索引、运行单元测试、重算报告结果及复核历史实验。

```sh
python -B -X utf8 validate.py
python -B -X utf8 -m unittest discover -s tests
python -B -X utf8 -m experiments.study
python -B -X utf8 -m experiments.study.browse --verify
python -B -X utf8 -m experiments.live_audit --check
python -B -X utf8 -m experiments
```

三案取材于 Arthur Conan Doyle 的英文作品，底本、Project Gutenberg 声明及段落映射见[取材说明](data/README.md)。外部方法来自 [BookWorld](https://aclanthology.org/2025.acl-long.773/) 和 [EvolvingWorld](https://aclanthology.org/2026.findings-emnlp.1366/)。[正式实验说明](experiments/study/README.md)列出固定版本、接口调整和在线复现命令。
