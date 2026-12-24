---
name: tech-docs
description: |
  技术文档全流程：调研与证据台账、撰写技术选型报告或算法评测长文、算法 / 渲染机制原理讲解报告（explainer）、评审与修订，交付 Markdown（Mermaid）或 Typst（原生图表与 PDF）。
  触发：技术调研与选型对比 / 证据核验与 benchmark 协议 / 写选型报告或评测长文 / 写算法或渲染 pass 原理讲解报告（explainer） / 大纲、图表计划与图示契约 / 评审技术文档与 Typst 编译 / 轻量 ADR 或 RFC。
  不用于：API 手册、产品教程、runbook、纯文字润色、学术论文投稿评审。
---

# tech-docs：技术文档全流程

一个 skill 覆盖技术文档的调研、写作与评审修订。按用户请求进入对应流程；同一任务可串联，也可独立使用。

## 路由

| 用户意图 | 流程 | 入口 |
|---|---|---|
| 调研阶段：候选摸底、选型前期对比、核验断言、设计 benchmark 或 PoC | research | [research-workflow.md](references/research-workflow.md) |
| 成稿写作：写选型报告、算法评测长文、算法原理讲解报告（explainer）、大纲、图表计划或修订成稿 | write | [writing-workflow.md](references/writing-workflow.md) |
| 评审已有技术文档、证据核验、图表与 Typst 检查 | review | [review-workflow.md](references/review-workflow.md) |

- 进入流程前先读对应 workflow 文件。写作模式有 `selection`、`evaluation` 与 `explainer`：选型对比用 `selection`，评测长文用 `evaluation`，问「这个算法 / 渲染 pass 怎么工作、为什么这样设计」时用 `explainer`（默认面向刚接触该领域的新手，写成技术报告而非问答）。各模式的章节顺序、写作要点与自检以模板为准： [selection-template.md](references/selection-template.md)、[evaluation-template.md](references/evaluation-template.md)、[explainer-template.md](references/explainer-template.md)；轻量 ADR/RFC 使用 [adr-rfc-template.md](references/adr-rfc-template.md) 与 [adr-rfc-checklist.md](references/adr-rfc-checklist.md)，不注册独立模式。
- 「做一个选型对比」未说明是否成稿时，默认先走调研阶段；要交付选型报告成稿时走写作流程。
- 用户只给一个词或意图不清时，先问一句要“调研 / 写作 / 评审”中的哪一步。
- 串联时按 `research → write → review` 推进，上一阶段产物作为下一阶段输入；不要跳过用户确认点。评审报告确认后的修订与复检由 [review-workflow.md](references/review-workflow.md) 负责。
- research 的 `verify` 可独立核验断言；review 只评审已有稿，默认不修改文件。

## 共享规则

- **证据与状态**：关键数字与断言写入[证据台账](references/evidence-ledger.md)，来源按[来源分级](references/source-grading.md)标注版本、日期与定位。台账状态、评审报告的核验状态及两者映射统一见证据台账；没有实测写“未测 / 待验证”和验证计划。
- **原理优先**：机制、算法与设计说明按“现象/问题 → 直觉或几何解释 → 为什么可行 → 关键不变量或推导 → 实现映射 → 边界与代价”展开。每个机制小节回答一个“为什么”；源码、变量和函数名集中在“实现”小节或附录，只保留支撑推理的必要符号，不逐行翻译代码。
- **术语与图示**：动笔前建立[术语与图示约定表](references/terminology-ledger.md)：规范术语、缩写、单位与精度、方向/坐标、通道语义（如 `R=1` / `G=1`）、颜色和线型含义，正文、图注、alt、图示与表格统一使用。图表规划、图示契约、图注与绘制自检按[图表规划与绘制指南](references/diagrams.md)。
- **条件化结论**：结论写清代价、风险、失效条件与重评条件；对比表带单位、环境/版本、来源或证据位置；硬门槛与加权得分分开。

各流程的步骤与完成标准见对应 workflow；各模式的模板与检查项见上面的模板链接。

## 共享参考

- 共享规则与模板：[evidence-ledger.md](references/evidence-ledger.md)、[source-grading.md](references/source-grading.md)、[terminology-ledger.md](references/terminology-ledger.md)、[diagrams.md](references/diagrams.md)
- 写作模板：[explainer-template.md](references/explainer-template.md)、[evaluation-template.md](references/evaluation-template.md)、[selection-template.md](references/selection-template.md)、[adr-rfc-template.md](references/adr-rfc-template.md)
- 评审规则：[selection-rubric.md](references/selection-rubric.md)、[evaluation-rubric.md](references/evaluation-rubric.md)、[report-template.md](references/report-template.md)、[rendering-checks.md](references/rendering-checks.md)
- Typst：[typst-guide.md](references/typst-guide.md)、[tech-doc.typ](templates/typst/tech-doc.typ)、[example.typ](templates/typst/example.typ)
