# 三案数据与原文定位

下表记录历史实验版本。实时新局沿用英文索引，并加入[角色补充记忆](live/memories.json)与[猎犬扩充角色和地点](live/hound.json)。开场、地点与操作标签位于 [live](live/) 下的三份 `*.scene.json` 文件。现场查验共用[物证描写](player/observations.json)。《猎犬》从帕丁顿发车时开始，华生、亨利和莫蒂默仍在旅途上。

我们把《三个学生》《红发会》《巴斯克维尔的猎犬》整理成三个可独立启动的世界。索引和校验由程序完成。人物动机、事件先后、谁能知道什么、可检查的现场，以及怎样将原著压缩到一局调查，都是按案件整理的标注。运行时以这些标注构造视图。英文全文留作核对依据。

| 案件 | Project Gutenberg 英文底本 | 正文 | 段落索引 | 开局后的第一处现场 |
|---|---|---|---|---|
| 三个学生 | [The Return of Sherlock Holmes，108](https://www.gutenberg.org/ebooks/108) | [短篇](texts/three-students.txt) | [S，212 段](index/three-students.jsonl) | 大学城，苏姆斯的书房 |
| 红发会 | [The Adventures of Sherlock Holmes，1661](https://www.gutenberg.org/ebooks/1661) | [短篇](texts/red-headed-league.txt) | [R，215 段](index/red-headed-league.jsonl) | 贝克街，威尔逊拿出解散告示 |
| 巴斯克维尔的猎犬 | [The Hound of the Baskervilles，2852](https://www.gutenberg.org/ebooks/2852) | [全 15 章](texts/hound.txt) | [H01–H15，1,469 段](index/hound.jsonl) | 福尔摩斯仍在伦敦，华生一行抵达庄园 |

原作者为 Arthur Conan Doyle。[底本](sources/gutenberg/)保留下载时的完整文本和 Project Gutenberg 声明。[清单](manifest.json)记录原始地址、SHA-256、章节起止段号和正文文件。中文材料为本项目对原著的提炼与改编。

## 如何把书中事实交给角色

1. 用 [prepare_texts.py](prepare_texts.py) 从指定标题切出两篇短篇及《猎犬》各章，按空行切段。每条记录同时保存原始文件的行号区间、清理文本行号和稳定段号。跨段事件允许多条出处。
2. 选择分岔时间。在 [openings.json](openings.json) 写三段共同开场，分别指定当时的听众。将已经发生的前史与角色的个人见闻分开整理。比如《猎犬》第一段福尔摩斯只嘱咐华生，后两段才有亨利和莫蒂默在场。
3. 在[案卷](cases/README.md)整理人物、地点、出口和调查工具。在[材料表](v2/README.md)将 59 个调查主题拆为 187 项材料。每项标记来源、性状、持有人和取得条件。另有 38 个原文语气样本。运行时角色只见自己可用的记忆和中文语气提示。
4. 在 [worlds.json](v2/worlds.json) 写入过去发生的事、关键物件及起始状态、位置与通行时间、需要重新做决定的时刻、可比对材料的依赖关系。分岔后的退考、行窃、护送和回信依赖本次运行的行动。
5. [fieldwork.json](fieldwork.json) 补充十项带出处的现场查验，比如核对军用地形图。它们可以改变手记与下一步行动，单独检查一张图不会解锁结案。[outcomes](outcomes/) 保存结案条件，由引擎核验。侦探只有在收集到必要材料后才看见相应选项。

例如，小说后文交代了旧黑靴的去向。我们保留了靴子的特征，把遗落时间提前，在案卷中记为改编。开场时福尔摩斯知道亨利丢了鞋。要判断现场发现的鞋是否与失物相符，还要核对另一只靴子的厂记。读者已经知道原著结局，角色也必须在这一局找到依据。

## 复核

在仓库根目录运行以下命令。第一行按本地底本重建正文、索引与清单，第二行独立回查 1,896 个段落及案件标注。

```sh
python -B -X utf8 data/prepare_texts.py
python -B -X utf8 validate.py
```

底本缺失时可给第一行追加 `--fetch-missing`。新版本若导致段落边界变化，须先核对段号。校验覆盖文本哈希、出处存在性、语气原句、初始知情范围、通行关系与比对前提。作者对人物动机的解释仍可结合段号逐条审阅。
