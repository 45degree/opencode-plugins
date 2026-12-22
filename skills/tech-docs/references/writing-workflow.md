# tech-docs 写作流程（write）

本文件由 [SKILL.md](../SKILL.md) 路由进入。写作流程把调研材料、选型决策或算法评测结果写成可评审的技术文档初稿；共享硬规则见 SKILL.md。

## 模式

| 模式 | 适用场景 | 模板 |
|---|---|---|
| `selection` | 两个以上真实候选，存在硬门槛、成本或取舍 | [selection-template.md](selection-template.md) |
| `evaluation` | 机制、评测协议、主结果、消融与适用边界 | [evaluation-template.md](evaluation-template.md) |

小型选型用 `selection` 模板末节精简版。轻量 ADR/RFC 只作留档参考，用 [adr-rfc-template.md](adr-rfc-template.md)，不注册为模式。本流程可独立使用，也可接[调研流程](research-workflow.md)的证据台账；成稿交[评审流程](review-workflow.md)。

## 写作流程

1. **定源格式与解释深度，记 brief**。开始写作只强制问一项：**输出用 Markdown 还是 Typst？** 用一句话说明差异：Markdown 只交 `.md`（Mermaid 图表与表格，不导出）；Typst 交 `.typ` 与编译后的同名 PDF（Lilaq/Fletcher 原生图表，必须编译通过）。brief 记录模式、源格式、读者与目标、解释深度、篇幅、图表需求、决策问题（selection）、硬约束与非目标。解释深度默认 `原理优先`；用户要 `实现对照` 或 `源码走读` 时明确标注。
   - 完成标准：用户已选源格式；brief 记下模式、源格式、读者目标、解释深度、篇幅、图表需求与决策问题。
2. **交论证卡、术语表、大纲与图表计划**。先填 claim-evidence matrix，再写大纲：
     - **论证卡**：决策问题、主论点、支撑论点、证据与状态、反例/非目标、证据缺口。
     - **claim-evidence matrix**：`断言 | 证据（台账 ID/来源/定位） | 证据状态与类型 | 对应章节与图表`；主结果和关键结论逐条映射。
     - **术语与图示约定表**：按 [terminology-ledger.md](terminology-ledger.md) 列出规范术语、缩写、单位精度、方向/坐标、通道语义、颜色线型。
     - **大纲与图表计划**：按模板列出章节、每节要点与篇幅权重；附图表计划（图号、位置、读者收益、图型、结构或数据来源、证据状态）。算法图、像素网格图与架构图同时写图示契约，见 [diagrams.md](diagrams.md)。`selection` / `evaluation` 默认至少 1 张结构或机制图；多个独立机制、阶段或状态时通常 2–4 张，并先规划一张全局总览或 hero figure。内容只有数值、字段或简单线性步骤时写「无图判定」。
   - 完成标准：用户确认论证卡、术语表、大纲与图表计划（含图示契约/无图判定）后再写全文。
3. **写初稿**。先写摘要/决策摘要与对比总表，再补背景、协议、分析与取舍；正文以段落为主，模板 bullet 只作脚手架，步骤/字段/对比才用列表。机制与算法按**原理优先**展开：现象/目标 → 直觉或几何解释 → 为什么可行 → 关键不变量/推导 → 实现映射 → 边界与代价；每个机制小节回答一个“为什么”，源码变量和函数集中在“实现”小节或附录，不逐行翻译代码。按计划把图落成 Mermaid 代码块、Typst `figure` 或 `canvas` 并在正文引用；图注写读图顺序与关键变化。缺证据时标缺口，回到[调研流程](research-workflow.md)的 `landscape` / `verify` 补证。
   - 完成标准：模板必填章节齐全；论证卡中的关键断言都有对应章节与证据；摘要、表格、图与正文的数字、精度、单位一致；计划中的每张图已落稿并有正文引用；无模板占位符或提纲残留。
4. **自检**。逐项过 [writing-checklist.md](writing-checklist.md)，图表按 [diagrams.md](diagrams.md) 的交付前自检核对；Typst 运行编译并查看关键页面，Markdown 人工核对 Mermaid 与表格。
   - 完成标准：清单全部勾过；术语、记号与视觉约定完成全篇扫查；图示通过视觉与语义核对；Typst 编译退出码 0 且无警告，或写明未编译原因与复现命令；Markdown 注明已人工核对、未运行渲染工具。
5. **交评审**。把草稿路径、模式、源格式、brief、论证卡、术语表、图表计划、已知证据缺口与自检结果交给[评审流程](review-workflow.md)；评审期间草稿保持只读。
   - 完成标准：评审收到完整交接信息。
6. **按确认项修订**。拿到评审报告后，先请用户确认要应用的 findings；只改确认项，保留作者声音与未确认内容。涉及术语、记号、通道语义或图示约定的改动，更新约定表并同步全篇正文、图注、alt 与图示。修订后复检受影响项。
   - 完成标准：逐条说明已改与未改（及理由）；重跑一致性扫查、受影响图表语义核对与渲染检查；Typst 重编译、Markdown 重核；更新报告与未解决风险。

## 硬规则

1. **结论先行**：摘要或决策摘要写清推荐、核心依据、主要代价与适用条件。
2. **基线与真实候选**：至少两个真实候选，含现状基线或“不做”；写清淘汰原因与未选方案的真实优点。
3. **对照有口径**：对比表标单位、环境/版本、来源或证据位置；硬门槛结果与加权得分分开，原始指标留在表中。
4. **证据可追溯**：关键数字与断言能回到来源链接、实验记录或附录；引用带版本与日期。证据状态沿用五态：`已证实` / `不准确` / `无法证实` / `需作者确认` / `缺失`；实测、引用、估算、假设、示例作为独立的证据类型标注。没有实测时写“未实测 / 待验证”，给出验证计划。
5. **原理优先**：机制、算法与设计说明先回答“为什么可行”，再给实现映射；源码只作证据，不逐行翻译。实现细节放“实现”小节或附录；需要引用代码时标文件、符号与版本/commit。
6. **默认出图与图示契约**：结构、流程、状态、时序与机制差异优先画图，精确数值留给表格。成稿默认至少 1 张结构或机制图，有多个独立流程或机制时通常 2–4 张；无图在计划里写理由。每张图有编号、图题、读图要点、说明或 alt、正文引用与来源/数据状态；数据图只从已验证数据生成，并与同源表格一致。算法图、像素网格图与架构图先写图示契约，渲染后做语义核对。规则见 [diagrams.md](diagrams.md)。
7. **术语与视觉约定统一**：正文、图注、alt、图示与表格共用一份[术语与图示约定表](terminology-ledger.md)；通道语义、方向、坐标、颜色与单位不得前后漂移。
8. **结论带条件**：写清代价、风险、限制、失效边界与重评条件；避免脱离条件的“最强 / 最佳”。
9. **保留作者声音**：删无依据的评价与模板总结句，用“观察—依据—判断”支撑观点；保留作者语气与限定词。

## 源格式约定

### Markdown 源

- 交付 `.md`；结构图用 Mermaid 代码块，表格用 Markdown 表格；不导出 PDF/HTML。
- 图型按 [diagrams.md](diagrams.md) 选择；图题与说明放图下，正文用“图 1”引用。精确数值表保留在 Markdown 表格，Mermaid 只画结构示意。
- 自检时人工核对语法、节点、边、标签与正文；v1 不运行 `mmdc`，交付注明“Mermaid 已人工核对，未运行渲染工具”。

### Typst 源

- 交付 `.typ` 与编译后的同名 `.pdf`（如 `main.typ` → `main.pdf`）。复制 [tech-doc.typ](../templates/typst/tech-doc.typ) 到项目目录，用 `#import "tech-doc.typ": *` 与 `#show: tech-doc.with(...)` 套版式；模板导入 codly 2.0.0，提供中文标题、编号、表题、图题、表头与 callout 样式。
- 固定包版本，`#import` 写全版本：Lilaq `@preview/lilaq:0.6.0` 数据图；Fletcher `@preview/fletcher:0.6.0` 流程、架构与状态图（传递依赖 CeTZ 0.5.3，LGPL-3.0-or-later，已接受）；algorithmic `@preview/algorithmic:1.0.7` 伪代码；codly `@preview/codly:2.0.0` 代码块。
- 默认出图：结构、机制与流程用 Fletcher；有可靠数据的定量对比用 Lilaq（1–2 张主结果图，质量与效率可拆图）；伪代码用 algorithmic；像素/网格/几何示意可用 Typst `canvas`，并在图示契约中写明坐标与格子含义。每张图放进 `figure`，配 `caption`、`label` 与字符串 `alt`，正文用 `@label` 引用；表格同样放进 `figure`，表题置于表上方。
- 字体用 Noto Serif CJK SC（正文）与 Noto Sans CJK SC（标题），通过 `TYPST_FONT_PATHS` 或 `--font-path` 传入。编译：`TYPST_FONT_PATHS=/path/to/fonts typst compile main.typ main.pdf`；退出码 0 且无警告才算通过，并查看页数与关键页面。缺 CLI、字体或包时写明“未编译”、原因与复现命令。
- 完整配方、常见坑与可编译示例见 [typst-guide.md](typst-guide.md) 和 [example.typ](../templates/typst/example.typ)。不提供 HTML 导出，不使用 LaTeX、tectonic 或 APA。

## 参考与模板

- [selection-template.md](selection-template.md)：`selection` 选型报告的章节、必填项与小型选型精简版。
- [evaluation-template.md](evaluation-template.md)：`evaluation` 算法评测长文的章节与必填项。
- [adr-rfc-template.md](adr-rfc-template.md)：结构 C 轻量 ADR/RFC 参考模板。
- [terminology-ledger.md](terminology-ledger.md)：术语、记号、通道语义与视觉约定表。
- [writing-checklist.md](writing-checklist.md)：交付前逐项自检。
- [diagrams.md](diagrams.md)：默认出图、图表计划、图示契约、图型选择、绘制与可访问性规范。
- [typst-guide.md](typst-guide.md)：Typst 编译配方、图表示例与常见坑。
- [tech-doc.typ](../templates/typst/tech-doc.typ) 与 [example.typ](../templates/typst/example.typ)：薄模板与可编译示例。
