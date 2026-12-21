# 面向交互式小说的多智能体系统设计与场景调度

[新版 PDF](贝克街案卷-场景调度版.pdf) · [可编辑 Word](贝克街案卷-场景调度版.docx) · [第二轮实验](../results/tempo/README.md) · [核对原句](../results/tempo/index.html)

新版沿用学校课程模板，将五方对照、场景调度的三方复测和配对干预放在同一份报告中。图 1 展示同一物件操作引起的两种记忆后果，图 3 展开角色智能体、世界智能体和引擎的交互。图 5、图 6 分别呈现每组直接分差和前 18 步的对话时序。原报告和两轮实验数据均保留。

以下命令在项目根目录执行。准备 Python、python-docx、lxml，导出 PDF 还需 Windows 和 Microsoft Word。仓库已经包含图形。若需重新绘制四张新图，先运行 `python report/scene_art.py` 和 `node report/raster.js turn-motive turn-model turn-effect turn-pattern`。后者使用 Playwright 与 Chrome。

```powershell
python -B -X utf8 -m experiments.study
python -B -X utf8 -m experiments.tempo
python -B -X utf8 report/scene_paper.py
./report/render.ps1 -Document './report/贝克街案卷-场景调度版.docx' -Output './report/贝克街案卷-场景调度版.pdf'
python -B -X utf8 report/scene_check.py
```

`scene_check.py` 从两个结果目录核对八张表和各类评阅数量，并检查模板、原生公式、矢量配图和引用。安装 Poppler 后还会调用 pdftotext 检查页码与各节起始位置。重新构建会覆盖同名输出文件，编辑过的稿件请先另存。

## 第一轮报告

[阅读 PDF](贝克街案卷-课程报告.pdf) · [可编辑的 Word 版](贝克街案卷-课程报告.docx) · [实验数据](../results/study/README.md) · [按原句和行动查证](../results/study/index.html)

本报告以学校的[课程模板](课程模板.docx)为底稿。正文依次介绍任务、相关工作、数据构建、系统方法、实验设计与结果、轨迹分析、迁移示例及结论。附录 A 给出分作品成绩、换序敏感性和复核入口。

## 查看图表及其依据

| 正文 | 取材与复核位置 |
|---|---|
| 图 1 | 应用界面，使用《三个学生》第一局已保存的模型响应重现首步。截图位于 [figures](figures/) |
| 图 2 至图 4 | [角色交涉与时间轴](figures/interaction.svg)、[两只靴子的来源](figures/evidence.svg)、[跨场景计划](figures/itinerary.svg)。阅读页可定位第 1、25 至 28 步 |
| 图 5、表 3 至表 4、表 7 至表 8 | [九组逐对分差](figures/impact.svg)、[逐项评分与原句](../results/study/scores.csv)。表 3 至表 4 是五方比较，表 8 和图 5 只计算直接交手 |
| 图 6、表 5 | [收话人与选择](figures/addressee.svg)取自[成对知情测试](../results/study/memory_test.json)。阅读页「机制检验」可以切换 24 组测试 |
| 图 7、表 6 | [每步调查进度](figures/trajectories.svg)区分正式实验与探索性续跑。行动记录和处置条件可在「长程轨迹」核查 |
| 表 1、表 2 | [原著材料清单](../results/study/materials.csv)和[汇总结果](../results/study/summary.json)的 `inventory`、`generation` 字段 |

## 在项目根目录重建报告

正文和图表可离线重建。使用 Python 3.10 以上版本，安装 `python-docx` 和 `lxml`。排版采用 Windows 上的 Microsoft Word。重新生成前应关闭正在编辑的报告并保留个人修订副本。

```powershell
python -B -X utf8 -m experiments.study
python -B -X utf8 report/build.py
./report/render.ps1 -Document './report/贝克街案卷-课程报告.docx' -Output './report/贝克街案卷-课程报告.pdf'
python -B -X utf8 report/check.py
```

[build.py](build.py) 读取已经核验的实验数据，写入论文的可编辑表格、公式、引用与附图。报告保留学校抬头、课程信息、页码域、栏目与页边距。导出脚本以只读方式打开文档，刷新页码再生成 PDF。[check.py](check.py) 检查模板、引文、公式和八张表的数值，安装 Poppler 的 `pdftotext` 后还会检查分页。

现有图像已随报告提交。若要重新绘制六幅矢量图，在运行 `build.py` 前执行下列命令。最后一条需要 Node.js、Playwright 和本地 Chrome，用来检查图中文字位置并生成兼容旧版阅读器的位图。

```sh
python -B -X utf8 report/mechanism.py
python -B -X utf8 report/chart.py
node report/raster.js
```

[界面截图脚本](screens.js)只在保留本地调用缓存的生成机上使用。已发布的截图和论文重建均可脱离该缓存。
