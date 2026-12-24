# tech-docs 写作流程（write）

本文件由 [SKILL.md](../SKILL.md) 路由进入。写作流程把调研材料、选型决策或算法评测结果写成可评审的技术文档初稿；共享硬规则见 SKILL.md。

## 模式

| 模式 | 适用场景 | 模板 |
|---|---|---|
| `selection` | 两个以上真实候选，存在硬门槛、成本或取舍 | [selection-template.md](selection-template.md) |
| `evaluation` | 机制、评测协议、主结果、消融与适用边界 | [evaluation-template.md](evaluation-template.md) |
| `explainer` | 讲清算法、渲染 pass 或系统机制的原理；问「它怎么工作、为什么这样设计」，默认读者是新手 | [explainer-template.md](explainer-template.md) |

用户问某个算法或渲染 pass 的原理时用 `explainer`（默认模式）：写成对象 / 主题式技术报告，不是逐条回答 prompt，也不是 Q&A。小型选型用 `selection` 模板末节精简版。轻量 ADR/RFC 只作留档参考，用 [adr-rfc-template.md](adr-rfc-template.md)，不注册为模式。本流程可独立使用，也可接[调研流程](research-workflow.md)的证据台账；成稿交[评审流程](review-workflow.md)。

## 写作流程

1. **定源格式与解释深度，记 brief**。开始写作只强制问一项：**输出用 Markdown 还是 Typst？** 说明差异：Markdown 只交 `.md`（Mermaid 图表与表格，不导出）；Typst 交 `.typ` 与编译后的同名 PDF（Lilaq/Fletcher 原生图表，必须编译通过）。brief 记录模式、源格式、读者与目标、解释深度、篇幅、图表需求、决策问题（selection）、硬约束与非目标。解释深度默认 `原理优先`；用户要 `实现对照` 或 `源码走读` 时明确标注。
   - 完成标准：用户已选源格式；brief 记下模式、源格式、读者目标、解释深度、篇幅、图表需求与决策问题。
2. **交论证卡、术语表、大纲与图表计划**。先填 claim-evidence matrix，再写大纲：
   - **论证卡**：决策问题、主论点、支撑论点、证据与状态、反例/非目标、证据缺口。
   - **claim-evidence matrix**：`断言 | 证据（台账 ID/来源/定位） | 证据状态与类型 | 对应章节与图表`；主结果和关键结论逐条映射。
   - **术语与图示约定表**：按 [terminology-ledger.md](terminology-ledger.md) 填写，和图表计划一起交用户确认。
   - **大纲与图表计划**：按模板列出章节、每节要点与篇幅权重；附图表计划、图示契约与无图判定，规则见 [diagrams.md](diagrams.md)。`selection` / `evaluation` 默认至少 1 张结构或机制图；多个独立机制、阶段或状态时通常 2–4 张，并先规划一张全局总览或 hero figure。`explainer` 为每个关键机制 / 设计决策配 1 张贴合算法的机制图（通常全文 6–10 张），并规划至少 4 张（通常 4–8 张）效果测试图（自建最小 demo 的同预算对照、参考 / 误差、局部放大、误差分解、档位 / 采样扫描等）；测试维度与图注要求见 [explainer-template.md](explainer-template.md)。
   - 完成标准：用户确认论证卡、术语表、大纲与图表计划（含图示契约/无图判定）后再写全文。
3. **写初稿**。先写摘要/决策摘要与对比总表，再补背景、协议、分析与取舍。正文以段落为主，模板 bullet 只作脚手架，步骤/字段/对比才用列表。机制与算法按 SKILL.md 的「原理优先」展开；按计划把图落成 Mermaid 代码块、Typst `figure` 或 `canvas` 并在正文引用；图注写读图顺序与关键变化。缺证据时标缺口，回到[调研流程](research-workflow.md)的 `landscape` / `verify` 补证。
   - 完成标准：模板必填章节齐全；论证卡中的关键断言都有对应章节与证据；摘要、表格、图与正文的数字、精度、单位一致；计划中的每张图已落稿并有正文引用；无模板占位符或提纲残留。
4. **自检**。逐项过 [writing-checklist.md](writing-checklist.md)，图表按 [diagrams.md](diagrams.md) 的交付前自检核对；Typst 运行编译并查看关键页面，Markdown 人工核对 Mermaid 与表格。
   - 完成标准：清单全部勾过；术语、记号与视觉约定完成全篇扫查；图示通过视觉与语义核对；Typst 编译退出码 0 且无警告，或写明未编译原因与复现命令；Markdown 注明已人工核对、未运行渲染工具。
5. **交评审**。把草稿路径、模式、源格式、brief、论证卡、术语表、图表计划、已知证据缺口与自检结果交给[评审流程](review-workflow.md)；评审期间草稿保持只读。
   - 完成标准：评审收到完整交接信息。
6. **按确认项修订**。拿到评审报告后，先请用户确认要应用的 findings；只改确认项，保留作者声音与未确认内容。涉及术语、记号、通道语义或图示约定的改动，更新约定表并同步全篇正文、图注、alt 与图示。修订后复检受影响项。
   - 完成标准：逐条说明已改与未改（及理由）；重跑一致性扫查、受影响图表语义核对与渲染检查；Typst 重编译、Markdown 重核；更新报告与未解决风险。

### `explainer` 写作要点

- 结构按「背景与问题 → 核心思想 → 算法原理与关键步骤 → 设计取舍 → 效果测试」组织；每步配贴合算法的机制图（光线 / 像素 / 深度 / 采样 / 几何），不用标准方框流程图凑数；重点讲 why，文字只补图表达不了的约束与代价。
- 术语与单位先定义后使用；「每个 X 做 Y」写清 X 的尺寸、处理对象、粒度与产出去向；范围断言核对下游，分开直接输出与间接影响；数值关系句逐句复算并写清触发参数与中间量。
- 不能运行原引擎 / 没有实机截图不是跳过效果测试的理由：先评估能否用几十到几百行 CPU 简化 demo 复现机制（解析几何、少量光源、简化 BRDF 均可），能就必须自建；确实无法复现才退回仓库截图并写明缺失维度。
- 效果画面必须自己实现最小 demo 测试台并渲染：至少 2 个场景或观察区域、方法至少 2 个档位 / 采样数、1 个参考（高采样或解析），输出对照图、局部放大、误差 / 扫描图与 `metrics.json`；写清环境 / 分辨率 / 样本数 / 档位 / 参考口径，一次只改一个变量，给出 MSE / RMSE 或耗时及必要的误差分解（明暗偏差² + 空间残差 + 帧间方差），静态画面测不了的（运动拖影等）注明未测。细节见 [explainer-template.md](explainer-template.md)。
- 不要写调参指南、一页速览、源码索引 / 源码依据、FAQ、附录、限制与开放问题等收尾章节；删掉所有代码标识符后正文仍要讲清原理。
- 版式按模板默认（[typst-guide.md](typst-guide.md) 第 2 节）：所有标题黑色、中文宋体 + 英文 / 数字 Times New Roman、正文首行缩进 2 字符、各级标题上下留白统一；效果图约 800–1000 px 宽并压成 JPEG，单篇 PDF 约 ≤ 1.2 MB。

## 写作规则

- **结论先行**：摘要或决策摘要写清推荐、核心依据、主要代价与适用条件。
- **真实候选**：至少两个真实候选，含现状基线或“不做”；写清淘汰原因与未选方案的真实优点。
- **对照有口径**：对比表标单位、环境/版本、来源或证据位置；硬门槛结果与加权得分分开，原始指标留在表中。
- **证据可追溯**：关键数字与断言能回到来源链接、实验记录或附录；引用带版本与日期；实测、引用、估算、假设、示例作为证据类型标注。
- **结论带条件**：写清代价、风险、限制、失效边界与重评条件；避免脱离条件的“最强 / 最佳”。
- **保留作者声音**：删无依据的评价与模板总结句，用“观察—依据—判断”支撑观点；保留作者语气与限定词。

证据、原理、图示与术语的共享规则见 [SKILL.md](../SKILL.md)。

## 源格式约定

### Markdown 源

- 交付 `.md`；结构图用 Mermaid 代码块，表格用 Markdown 表格；不导出 PDF/HTML。
- 图型按 [diagrams.md](diagrams.md) 选择；图题与说明放图下，正文用“图 1”引用。精确数值表保留在 Markdown 表格，Mermaid 只画结构示意。
- 自检时人工核对语法、节点、边、标签与正文；v1 不运行 `mmdc`，交付注明“Mermaid 已人工核对，未运行渲染工具”。

### Typst 源

- 交付 `.typ` 与编译后的同名 `.pdf`（如 `main.typ` → `main.pdf`）。复制 [tech-doc.typ](../templates/typst/tech-doc.typ) 与 [diagram-style.typ](../templates/typst/diagram-style.typ) 到项目目录，用 `#import "tech-doc.typ": *`、`#import "diagram-style.typ": *` 与 `#show: tech-doc.with(...)` 套版式；模板导入 codly 2.0.0，提供中文标题、编号、表题、图题、表头与 callout 样式，样式模块提供统一配色与图表封装。
- 固定包版本，`#import` 写全版本：Lilaq `@preview/lilaq:0.6.0` 数据图；Fletcher `@preview/fletcher:0.6.0` 流程、架构与状态图（传递依赖 CeTZ 0.5.3，LGPL-3.0-or-later，已接受）；algorithmic `@preview/algorithmic:1.0.7` 伪代码；codly `@preview/codly:2.0.0` 代码块。
- 默认出图：结构、机制与流程用 `diagram-style.typ` 的 `flow` / `dnode` / `dedge`（Fletcher）；有可靠数据的定量对比用 `chart` 包装 Lilaq（1–2 张主结果图，质量与效率可拆图）；伪代码用 algorithmic；像素/网格/几何示意可用 Typst `canvas`，坐标与格子含义写入图示契约。每张图放进 `figure`，配 `caption`、`label` 与字符串 `alt`，正文用 `@label` 引用；表格同样放进 `figure`，表题置于表上方。
- 字体：英文 / 数字用 Times New Roman，中文用宋体（`Songti SC`，回退 `Noto Serif CJK SC`）；模板默认全部标题黑色、正文首行缩进 2 字符、标题上下留白统一（详见 [typst-guide.md](typst-guide.md) 第 1–2 节）。系统缺字体时通过 `TYPST_FONT_PATHS` 或 `--font-path` 传入。编译：`TYPST_FONT_PATHS=/path/to/fonts typst compile main.typ main.pdf`；退出码 0 且无警告才算通过，并查看页数与关键页面。缺 CLI、字体或包时写明“未编译”、原因与复现命令。
- 完整配方、常见坑与可编译示例见 [typst-guide.md](typst-guide.md) 和 [example.typ](../templates/typst/example.typ)。不提供 HTML 导出，不使用 LaTeX、tectonic 或 APA。

## 参考与模板

- 模板：[explainer-template.md](explainer-template.md)、[selection-template.md](selection-template.md)、[evaluation-template.md](evaluation-template.md)、[adr-rfc-template.md](adr-rfc-template.md)
- 规则与清单：[terminology-ledger.md](terminology-ledger.md)、[diagrams.md](diagrams.md)、[writing-checklist.md](writing-checklist.md)
- Typst：[typst-guide.md](typst-guide.md)、[tech-doc.typ](../templates/typst/tech-doc.typ)、[diagram-style.typ](../templates/typst/diagram-style.typ)、[example.typ](../templates/typst/example.typ)
