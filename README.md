# 贝克街案卷

以《三个学生》《红发会》《巴斯克维尔的猎犬》为例，模拟一个从小说开场继续发展的多智能体世界。你可以扮演福尔摩斯，也可以让他自主调查。每个角色只能根据自己掌握的信息回答和行动，场景中的移动、交谈、证物和书信会改变后续调查。

**[下载完整 Demo（ZIP，约 41 MB）](https://github.com/xuehaiwuya1214/nlp-final-project/releases/download/v1.0.0/BakerStreet-1.0.0.zip)**　·　[纯代码](https://github.com/xuehaiwuya1214/nlp-final-project/releases/download/v1.0.0/BakerStreet-code-1.0.0.zip)　·　[独立资源包](https://github.com/xuehaiwuya1214/nlp-final-project/releases/download/v1.0.0/BakerStreet-resources-1.0.0.zip)　·　[版本说明](https://github.com/xuehaiwuya1214/nlp-final-project/releases/tag/v1.0.0)

![贝克街案卷首页](docs/home.png)

## 开始调查

需要 Python 3.11 或更高版本与现代浏览器。演示和离线评测只使用 Python 标准库。

1. 下载完整 Demo 并解压，进入 `BakerStreet` 目录。Windows 可以双击 `Start-Demo.cmd`，也可以在这个目录打开终端运行 `python main.py`。
2. 终端提示时，输入自己的阿里云百炼密钥即可实时调查，输入内容会隐藏。直接回车可观看历史回放。已设置 `DASHSCOPE_API_KEY` 的环境默认使用该密钥。要指定只读回放，执行 `python main.py replay --open`。
3. 在浏览器选一桩委托。建议从《红发会》开始，询问威尔逊“您抄书期间可以离开那间屋子吗？”再检查他的衣袖和带来的纸板。
4. 在「案卷」选择「自动一步」或「自主调查」。点击「暂停并接手」可以在当前回合结束后继续扮演福尔摩斯。移动、证据和各角色的记忆都会保留。

实时调查使用百炼的 `qwen3.8-flash`，需要账号有对应模型的调用权限。角色可见的上下文和交互内容会发给模型服务，按实际用量计费。启动器默认使用 5 元的本地累计预算，可通过 `--cap` 调整。回放使用已存档的模型输出，支持单步、暂停和查阅记录，不调用模型。

### 拿到的是纯代码包

解压后仍然运行 `python main.py`。首次启动会从本仓库的固定发布版本下载资源，核对 SHA-256 后安装。资源齐全后无需再次下载。若网络受限，可在其他设备下载上方的独立资源包，将 `BakerStreet-resources-1.0.0.zip` 原样放在 `main.py` 旁边。

| 任务 | 在解压的 `BakerStreet` 目录执行 |
| --- | --- |
| 检查源码和证词权限，无需资源 | `python main.py check` |
| 启动实时交互 | `python main.py online --open --cap 5` |
| 让福尔摩斯在终端自主调查 | `python main.py simulate --case league --steps 96 --cap 5` |
| 验证原著索引并运行单元测试 | `python main.py test` |
| 复核归档实验并生成对照页 | `python main.py evaluate` |

三个案件对应 `students`、`league`、`hound`。评测完成后打开 `src/results/hybrid/index.html`，可逐条查看评语和对应的原始记录。

## 从仓库运行

`main` 使用 Hybrid 内核，已包含资源。获取完整仓库后在仓库根目录运行以下命令。Windows 也可以双击 `Start-Demo.cmd`。

```sh
python launcher/main.py
python launcher/main.py test
python launcher/main.py evaluate
```

服务只监听本机。运行时请在终端输入密钥或使用环境变量。不要把密钥写入源码、命令行参数或提交到仓库。本地调用账本和运行日志保存在被 Git 忽略的 `runs/` 中。

## 代码与实验

| 模块 | 入口 | 功能 |
| --- | --- | --- |
| 角色与知识 | [agents.py](agents.py)、[casebook.py](casebook.py) | 维护个人记忆、证词来源及可见范围 |
| 世界动态 | [world.py](world.py)、[engine.py](engine.py) | 检查行动条件，推进时间，更新现场和事件 |
| 交互调度 | [HybridGame](experiments/hybrid/game.py)、[角色回应](experiments/tempo/policy.py) | 根据共同目击的事件提名回应者，让角色自行选择回应方式 |
| 调查与复核 | [侦探规划](detective.py)、[结案复核](reflection.py) | 规划下一步调查，对照已知证据检查处置意见 |
| 网页演示 | [前端](web/)、[服务端](server.py) | 切换控制权，查看场景、证词与调查记录 |

三组实验分别比较[五种模拟方法](results/study/README.md)、[场景调度策略](results/tempo/README.md)和[原版、场景调度版及混合版](results/hybrid/README.md)。各组采用的调查步数和阅读窗口不同，见[实验协议与外部方法](experiments/study/README.md)。外部基线使用 [BookWorld](https://aclanthology.org/2025.acl-long.773/) 和 [EvolvingWorld](https://aclanthology.org/2026.findings-emnlp.1366/)，重新运行上游模型所需的额外依赖见 [requirements-benchmark.txt](requirements-benchmark.txt)。

原著取自 Arthur Conan Doyle 的英文作品。案件前史、角色立场、可查验的材料及触发条件按作品整理，原文段号和改编说明见[数据说明](data/README.md)。`original`、`scene`、`hybrid` 分支保留各次对照实验对应的实现。
