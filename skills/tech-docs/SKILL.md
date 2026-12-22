---
name: tech-docs
description: |
  面向开发者的技术文档全流程：调研与证据台账、撰写技术选型报告或算法评测长文、评审与修订，按 Markdown（Mermaid）或 Typst（原生图表与 PDF）交付。
  触发：技术调研 / 技术选型 / 方案对比 / 选型评估 / 证据核验 / benchmark 评测协议 / PoC / 写选型报告 / 写评测长文 / 大纲与图表计划 / 架构图 / 流程图 / 时序图 / 评审技术文档 / 图表与 Typst 编译检查 / 轻量 ADR 或 RFC。
  不用于：API 手册、产品教程、runbook、纯文字润色、学术论文投稿评审。
---

# tech-docs：技术文档全流程

一个 skill 覆盖技术文档从调研、写作到评审修订的完整链路。按用户请求进入对应流程；同一任务可以串联，也可以独立使用。

## 路由

| 用户意图 | 流程 | 入口 |
|---|---|---|
| 调研、选型、对比、核验断言、设计 benchmark、PoC | research | [research-workflow.md](references/research-workflow.md) |
| 写选型报告、算法评测长文、大纲、图表计划、修订成稿 | write | [writing-workflow.md](references/writing-workflow.md) |
| 评审已有技术文档、证据核验、图表与 Typst 检查 | review | [review-workflow.md](references/review-workflow.md) |

- 进入流程前先读对应 workflow 文件。写作模式用 `selection` 或 `evaluation`；轻量 ADR/RFC 使用 [adr-rfc-template.md](references/adr-rfc-template.md) 与 [adr-rfc-checklist.md](references/adr-rfc-checklist.md)，不注册独立模式。
- 用户只给一个词或意图不清时，先问一句要“调研 / 写作 / 评审”中的哪一步，再选模式。
- 同一任务串联时按 `research → write → review → 确认后修订` 推进，上一阶段产物作为下一阶段输入；不要跳过用户确认点。
- research 的 `verify` 可独立核验断言；review 只评审已有稿，默认不修改文件。

## 共享硬规则

1. **证据五态与来源**：证据状态只用 `已证实` / `不准确` / `无法证实` / `需作者确认` / `缺失`；实测、引用、估算、假设、示例单列为证据类型。关键数字与断言写入[证据台账](references/evidence-ledger.md)，来源按[来源分级](references/source-grading.md)标注版本、日期与定位。没有实测写“未测 / 待验证”和验证计划。
2. **论证先于成文**：写作前填一页论证卡与 claim-evidence matrix：决策问题、主论点、支撑论点、证据与状态、反例/非目标、缺口、对应章节与图表。大纲与图表计划建立在这张表上。
3. **原理优先**：解释机制、算法或设计时按“现象/问题 → 直觉或几何解释 → 为什么可行 → 关键不变量或推导 → 实现映射 → 边界与代价”展开。每个机制小节回答一个“为什么”；源码、变量和函数名集中在“实现”小节或附录，只保留支撑推理的必要符号，不逐行翻译代码。
4. **术语、记号与视觉约定先锁定**：动笔前建立[术语与图示约定表](references/terminology-ledger.md)：规范术语、缩写、单位与精度、方向/坐标、通道语义（如 `R=1` / `G=1`）、颜色和线型含义。正文、图注、alt、图示与表格统一使用；改约定时同步全篇。
5. **图示契约与语义核对**：图表按[图表规划与绘制指南](references/diagrams.md)规划；每张图写清读者收益、结构或数据来源、图型与读图顺序。算法图、像素网格图、架构图先写图示契约，再画图；渲染后同时做视觉检查（裁切、重叠、字号、断页）和语义核对（格子数量、采样位置、箭头方向、坐标与算法步骤/源码一致）。总览图先于细节图，一图一个主结论，图注说明读图要点。
6. **源格式门**：动笔前只强制问一项：Markdown 还是 Typst？Markdown 交 `.md` 源码（Mermaid 结构图 + 表格，不导出 PDF/HTML）；Typst 交 `.typ` 与编译后的同名 `.pdf`，必须 `typst compile` 通过并查看关键页面。完整格式约定见写作流程；不提供 HTML 导出，不使用 LaTeX、tectonic 或 APA。
7. **评审与修订**：review 默认只读，先出报告；用户确认 findings 后才修改，只改确认项。评审顺序固定为结构与体裁 → 技术准确性与证据 → 对比/取舍/风险 → 语言与逻辑 → 图表与渲染。机制解释是否原理优先、术语/图示约定是否一致、图示语义是否正确都属于必查项。
8. **写清条件与边界**：结论写清代价、风险、失效条件与重评条件；对比表带单位、环境/版本、来源或证据位置；硬门槛与加权得分分开。

## 主流程与检查点

1. **调研**（按需）：明确问题、成功标准与 timebox；建证据台账、候选池、条件化建议与缺口；交接证据包。
2. **写作准备**：确认源格式与解释深度，记 brief；完成论证卡、术语/图示约定表；给出大纲、图表计划与图示契约，等用户确认。
3. **初稿**：先写摘要/决策摘要与对比总表，再写正文；原理优先、段落优先；按计划落图并引用。
4. **自检**：按 [writing-checklist.md](references/writing-checklist.md) 和 [diagrams.md](references/diagrams.md) 自检；Typst 编译并查看关键页面，Markdown 人工核对 Mermaid 与表格。
5. **评审**：按 review workflow 的五层流程出报告，列检查执行记录、证据核验表与 findings。
6. **确认后修订**：只改确认项；修订后重跑一致性扫查、受影响图表与渲染检查，更新报告与未解决风险。

## 共享参考

- 调研：[research-workflow.md](references/research-workflow.md)、[evidence-ledger.md](references/evidence-ledger.md)、[benchmark-protocol.md](references/benchmark-protocol.md)、[source-grading.md](references/source-grading.md)
- 写作：[writing-workflow.md](references/writing-workflow.md)、[terminology-ledger.md](references/terminology-ledger.md)、[selection-template.md](references/selection-template.md)、[evaluation-template.md](references/evaluation-template.md)、[adr-rfc-template.md](references/adr-rfc-template.md)、[diagrams.md](references/diagrams.md)、[typst-guide.md](references/typst-guide.md)、[writing-checklist.md](references/writing-checklist.md)
- 评审：[review-workflow.md](references/review-workflow.md)、[selection-rubric.md](references/selection-rubric.md)、[evaluation-rubric.md](references/evaluation-rubric.md)、[adr-rfc-checklist.md](references/adr-rfc-checklist.md)、[report-template.md](references/report-template.md)、[rendering-checks.md](references/rendering-checks.md)
- 模板：[tech-doc.typ](templates/typst/tech-doc.typ)、[example.typ](templates/typst/example.typ)
