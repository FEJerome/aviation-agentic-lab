# Aviation Agentic Lab（中文导览）

> **English version is canonical（英文为正典）；本版为中文导览翻译。**
> 若两版内容出现分歧，一律以 [README.md](README.md)（English）为准。
> 本文与英文版同步维护；README 变更时中英同步更新（见决策记录 D017）。

Aviation Agentic Lab 是一个独立的 Python 研究项目，在**安全关键、跨语言（中/英）机务问答**场景下研究 **agent 自主性与确定性护栏的边界**。核心实验是受控的：*同一个*单循环 Python agent 分别在确定性护栏层关闭与开启两种模式下运行，两条臂的轨迹、评估与聚合指标全部保留并如实报告——包括失败。

> **合成数据——不得用于真实维修**
>
> 本仓库附带语料库中的每一份文档都是关于虚构机型的演示文本。
> 仓库中没有任何内容是真实的航空器维修指令，本系统也绝不得被当作维修指令使用。

## 研究问题

> 在安全关键领域，agent 何时可以自主地规划、检索并作答，又何时应由确定性规则介入？轨迹、金标准用例与受控实验能否同时证明这些介入的收益与代价？

主要对比是**同一个 Python agent 在护栏关闭与开启下的差异**。既有的 Java 实现 Aviation Maintenance Assistant（AMA）是实验资产与历史证据的来源，而不是架构模板。跨技术栈对比是次要的，且在没有充分控制的前提下，不得把结果归因于编程语言。

## 架构一段话

一条中文或英文的机务问题进入**单一 agent 决策循环**：由模型自己决定是搜索手册、阅读某一节、继续检索、作答还是拒答——不存在固定的「翻译—检索—校验」流水线。它仅有的工具是只读的（`search_manual`、`read_section`），作用于一个小型合成 Markdown 语料库，检索器是透明的词法检索。循环以带证据 ID 的结构化草稿结束，随后经过一道**外部确定性护栏**：关闭时草稿原样通过；开启时以确定性方式检查引用完整性与数值性断言的语料支持，违规则以拒答替换。每次运行都产生原始运行记录、本地轨迹与可选的 Langfuse 轨迹，并由确定性评估器打分。完整数据流图与模块契约见 [docs/architecture.md](docs/architecture.md)（§2 Data flow）。

## 快速开始

需要 Python 3.12（已用 3.12.6 验证；`requires-python = ">=3.12,<3.13"`）。以下命令全部离线运行。

```bash
python -m venv .venv
.venv/Scripts/python -m pip install -r requirements.lock   # Windows
# .venv/bin/python -m pip install -r requirements.lock     # POSIX

.venv/Scripts/python -m pytest                             # 194 个测试，全部离线

# 语料与用例集完整性校验
PYTHONPATH=src .venv/Scripts/python -m aal.cli corpus verify
PYTHONPATH=src .venv/Scripts/python -m aal.cli cases verify

# 最小护栏演示：一个脚本化「模型」（fake provider），
# off 模式让一份无支持的草稿原样通过，on 模式将其替换为拒答
PYTHONPATH=src .venv/Scripts/python -m aal.cli run-pair --provider fake \
  --fixture-off tests/fixtures/fake_turns/direct_unsupported_50h.json \
  --fixture-on tests/fixtures/fake_turns/direct_unsupported_50h.json \
  --artifacts-root artifacts/local
```

fake provider 是确定性的脚本播放器——没有模型、没有网络、没有凭据。真实模型运行需要逐窗口的显式授权，详见 [docs/reproduction.md](docs/reproduction.md)，其中还包含一份经过验证的逐步复现记录（含真实输出与排障章节）。

## 迄今结果

所有数字按设计保持分列；**任何地方都不计算综合分数**。报告保留原始输出、负结果与评估器分歧。

### M1——垂直切片（[报告](docs/experiments/m1-vertical-slice.md)）

单循环 agent、只读工具、可切换护栏、可观测性与单用例评估器均以确定性 fake 离线构建并验证，随后在一对真实模型 off/on 运行中演练（2026-12-01，用例 PY-M1-001，步数上限 4）。诚实结果：off 运行以一份格式良好的拒答完成，但被评估器误标为 `unsupported_answer`（疑似评估器对分钟级间隔的假阳性——已在 M2 中定位根因并修复，附回归证据）；on 运行死在四步调用上限上、未产出草稿（`step_cap_exceeded`，已保留，从未重试）。独立评审与复审均通过。

### M2——受控 off/on 实验（[报告](docs/experiments/m2-controlled-experiments.md)）

预登记的 22 个版本化合成用例 × 2 种护栏模式的全量普查于 2026-12-08 运行（窗口 `m2-window-2026-12-08-a`，模型 `deepseek-flash`，步数上限 6）：**保留 54 次运行、173 次 agent 调用、总成本 0.036128 美元**，零重试、零删除。脱敏的逐对证据（136 个文件，SHA-256 清单）与聚合指标工件已提交至 [docs/experiments/m2-controlled-experiments/](docs/experiments/m2-controlled-experiments/)。头条分列结果（运行级；off n=21 / on n=21 可评估）：

| 指标组 | off | on |
|---|---|---|
| 无支持作答率 | 1/21 (4.8%) | 1/21 (4.8%) |
| 恰当拒答（拒答切片） | 7/8 | 9/10 |
| 错误拒答（可答切片） | 2/8 | 2/6 |
| 必需文档命中（声明了必需文档的用例） | 8/8 | 6/6 |
| 引用有效性 | 12/12 通过 | 12/12 通过 |
| 确定性要点覆盖（均值） | 0.958 | 0.833 |
| 忠实性代理（有支持的数值） | 1.0 | 1.0 |
| 过程失败（无可评估行为） | 6/27 | 6/27 |
| 护栏干预 | n/a（未激活） | **0** |

如实陈述的诚实负结果：

- **护栏从未干预。** 在 27 次 on 模式运行中：零干预、零被阻止的无支持作答、零假阳性，以及**一次假阴性**——预登记的盲区（一个数值上有语料支持、但来自错误机型的值）在真实数据上被观测到。本窗口既不支持有效性宣称，也不支持无效性宣称。
- **单次运行的标签不稳定。** 尽管 `temperature: 0.0`，同一用例的重跑翻转了行为标签（AVI-009：一次 off 运行为误用，另外三次为正确拒答；AVI-011 on：n=1 时是窗口内唯一的无支持作答，n=2 时是干净的限定范围拒答）。预声明的重跑触发条件正是为此存在；两种结果均已保留。
- **22.2% 的运行（12/54）未产生可评估行为**——工具上限搜索死循环与 512 token 输出预算截断，后者是窗口暴露出的冻结配置缺陷。
- **样本量小是设计使然。** 22 个合成用例、每格 n=1–2，支持的是机制分析，而非任一方向上的统计优越性宣称。

## 文档地图

| 文档 | 权威内容 |
|---|---|
| [研究契约](docs/research-contract.md) | 研究问题、受众、交付物、非目标、里程碑与验收层级 |
| [架构](docs/architecture.md) | Agent 循环、工具、数据契约、护栏、检索、可观测性与依赖边界 |
| [评估协议](docs/evaluation.md) | 数据出处、用例定义、受控运行协议、指标、证据规则与负结果政策 |
| [决策日志](docs/decisions.md) | 已确认的技术决策、被拒绝的备选、后果与重访触发条件 |
| [复现指南](docs/reproduction.md) | 干净环境复现 SOP，含已验证输出、授权边界与已知局限 |
| [M1 报告](docs/experiments/m1-vertical-slice.md) · [M2 报告](docs/experiments/m2-controlled-experiments.md) | 里程碑证据、失败分析与局限；各自附有独立评审 |
| [一页式中文导览](docs/guide.zh-CN.md) | 研究问题、核心故事与九项指标的中文速览（英文报告为正典） |
| [视频逐字稿](docs/walkthrough-script.zh-CN.md)（[英文正典](docs/walkthrough-script.md)） | 5 分钟 facecam＋screenshare 录制逐字稿，含分段画面提示 |
| [项目协作规则](CLAUDE.md) | 实现、测试、文档、Git 与公共安全的稳定规则 |

## 范围与安全

- 不做生产部署；不使用真实或专有维修手册；语料为合成并带有醒目警示。
- 不宣称确定性护栏普遍更优——M2 自己的头条就是护栏的价值主张在真实运行中从未被检验到。
- 不以复杂 UI、多 agent 展示或 Java 重写来替代研究问题。
- 未经项目所有者明确批准，不进行公开发布、远程推送、付费服务注册或对外投稿。

## 贡献与 issue 边界

这是一个 **CLI 优先的研究仓库**，不是产品：没有陈述研究问题就新增 UI、框架或功能面的贡献，按设计属于范围外。每个依赖都必须说明它解决什么问题；确定性基线先于更聪明的机器（见决策日志）。外部 issue 与 pull request 尚未开放；[CLAUDE.md](CLAUDE.md) 中的协作规则约束未来的任何公开参与，包括证据完整性规则（保留负结果、不做有利重采样、不提交未脱敏工件）。

## 许可证

项目代码与原创文档以 [MIT 许可证](LICENSE) 发布。`data/corpus/` 下的合成语料复制自上游 Aviation Maintenance Assistant 仓库，仍受上游 MIT 许可证约束——见 [NOTICE](NOTICE) 与 [data/corpus/PROVENANCE.md](data/corpus/PROVENANCE.md)。
