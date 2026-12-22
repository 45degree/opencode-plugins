---
name: tech-docs
description: |
  技术文档全流程：调研与证据台账、撰写技术选型报告或算法评测长文、评审与修订，交付 Markdown（Mermaid）或 Typst（原生图表与 PDF）。
  触发：技术调研与选型对比 / 证据核验与 benchmark 协议 / 写选型报告或评测长文 / 大纲、图表计划与图示契约 / 评审技术文档与 Typst 编译 / 轻量 ADR 或 RFC。
  不用于：API 手册、产品教程、runbook、纯文字润色、学术论文投稿评审。
---

# tech-docs：技术文档全流程

一个 skill 覆盖技术文档的调研、写作与评审修订。按用户请求进入对应流程；同一任务可串联，也可独立使用。

## 路由

| 用户意图 | 流程 | 入口 |
|---|---|---|
| 调研、选型对比、核验断言、设计 benchmark 或 PoC | research | [research-workflow.md](references/research-workflow.md) |
| 写选型报告、算法评测长文、大纲、图表计划或修订成稿 | write | [writing-workflow.md](references/writing-workflow.md) |
| 评审已有技术文档、证据核验、图表与 Typst 检查 | review | [review-workflow.md](references/review-workflow.md) |

- 进入流程前先读对应 workflow 文件。写作模式用 `selection` 或 `evaluation`；轻量 ADR/RFC 使用 [adr-rfc-template.md](references/adr-rfc-template.md) 与 [adr-rfc-checklist.md](references/adr-rfc-checklist.md)，不注册独立模式。
- 用户只给一个词或意图不清时，先问一句要“调研 / 写作 / 评审”中的哪一步。
- 串联时按 `research → write → review → 确认后修订` 推进，上一阶段产物作为下一阶段输入；不要跳过用户确认点。
- research 的 `verify` 可独立核验断言；review 只评审已有稿，默认不修改文件。

## 共享规则

- **五态证据**：证据状态只用 `已证实` / `不准确` / `无法证实` / `需作者确认` / `缺失`；实测、引用、估算、假设、示例单列为证据类型。关键数字与断言写入[证据台账](references/evidence-ledger.md)，来源按[来源分级](references/source-grading.md)标注版本、日期与定位。没有实测写“未测 / 待验证”和验证计划。
- **原理优先**：机制、算法与设计说明按“现象/问题 → 直觉或几何解释 → 为什么可行 → 关键不变量或推导 → 实现映射 → 边界与代价”展开。每个机制小节回答一个“为什么”；源码、变量和函数名集中在“实现”小节或附录，只保留支撑推理的必要符号，不逐行翻译代码。
- **术语与图示约定**：动笔前建立[术语与图示约定表](references/terminology-ledger.md)：规范术语、缩写、单位与精度、方向/坐标、通道语义（如 `R=1` / `G=1`）、颜色和线型含义。正文、图注、alt、图示与表格统一使用；改约定时同步全篇。
- **图示契约**：图表按[图表规划与绘制指南](references/diagrams.md)规划；算法图、像素网格图、架构图先写图示契约，渲染后分别做视觉检查与语义核对，核对格子数量、采样位置、箭头方向、坐标与算法步骤或源码一致。总览图先于细节图，一图一个主结论，图注说明读图要点。
- **条件化结论**：结论写清代价、风险、失效条件与重评条件；对比表带单位、环境/版本、来源或证据位置；硬门槛与加权得分分开。

写作的论证卡与源格式门、评审的五层顺序与只读约定分别在对应 workflow 中执行。

## 共享参考

- 共享规则：[evidence-ledger.md](references/evidence-ledger.md)、[source-grading.md](references/source-grading.md)、[terminology-ledger.md](references/terminology-ledger.md)、[diagrams.md](references/diagrams.md)、[writing-checklist.md](references/writing-checklist.md)
- Typst：[typst-guide.md](references/typst-guide.md)、[tech-doc.typ](templates/typst/tech-doc.typ)、[example.typ](templates/typst/example.typ)
- 各流程的步骤、完成标准与模板见对应 workflow；写作与评审共用 `writing-checklist.md`。
