# tech-docs 写作流程（write）

本文件由 [SKILL.md](../SKILL.md) 路由进入。写作流程把调研材料、选型决策或算法评测结果写成可评审的技术文档初稿；共享硬规则见 SKILL.md，各模式的章节、写作要点与检查项以模板为准。

## 模式

| 模式 | 适用场景 | 模板 |
|---|---|---|
| `selection` | 两个以上真实候选，存在硬门槛、成本或取舍 | [selection-template.md](selection-template.md) |
| `evaluation` | 机制、评测协议、主结果、消融与适用边界 | [evaluation-template.md](evaluation-template.md) |
| `explainer` | 讲清算法、渲染 pass 或系统机制的原理；问「它怎么工作、为什么这样设计」，默认读者是新手 | [explainer-template.md](explainer-template.md) |

用户问某个算法或渲染 pass 的原理时用 `explainer`（默认模式）：写成对象 / 主题式技术报告，不写成逐条回答或 Q&A。小型选型用 `selection` 模板末节精简版。轻量 ADR/RFC 只作留档参考，用 [adr-rfc-template.md](adr-rfc-template.md) 与 [adr-rfc-checklist.md](adr-rfc-checklist.md)，不注册为模式。本流程可独立使用，也可接[调研流程](research-workflow.md)的证据台账；成稿交[评审流程](review-workflow.md)。

## 源格式

开始写作只强制问这一项：**输出用 Markdown 还是 Typst？** `explainer` 用默认值 Typst，用户明确要求 Markdown 时改交 `.md`；`selection` / `evaluation` 在开始时询问并记入 brief。

| 源格式 | 适用 / 默认 | 交付与规则 |
|---|---|---|
| Typst | `explainer` 默认；`selection` / `evaluation` 可选 | 交 `.typ` 与编译后的同名 `.pdf`。模板、包版本、字体版式、效果图编码、编译与排错见 [typst-guide.md](typst-guide.md)。编译退出码 0 且无警告，并查看关键页面 |
| Markdown | 用户明确要求时；`selection` / `evaluation` 可选 | 只交 `.md`，不导出 PDF / HTML。用 Mermaid 代码块与 Markdown 表格；图型、图注与写法见 [diagrams.md](diagrams.md)，Mermaid 人工核对、不运行 `mmdc` |

不提供 HTML 导出，不使用 LaTeX、tectonic 或 APA。

## 写作流程

1. **定源格式与解释深度，记 brief**。源格式按「源格式」节的默认值或用户选择确定并记入 brief。brief 记录模式、源格式、读者与目标、解释深度、篇幅、图表需求、决策问题（selection）、硬约束与非目标。解释深度默认 `原理优先`；用户要 `实现对照` 或 `源码走读` 时明确标注。
   - 完成标准：源格式已确定；brief 记下模式、源格式、读者目标、解释深度、篇幅、图表需求与决策问题。
2. **交论证卡、术语表、大纲与图表计划**。先填 claim-evidence matrix，再写大纲：
   - **论证卡**：决策问题、主论点、支撑论点、证据与状态、反例/非目标、证据缺口。
   - **claim-evidence matrix**：`断言 | 证据（台账 ID/来源/定位） | 证据状态与类型 | 对应章节与图表`；主结果和关键结论逐条映射。
   - **术语与图示约定表**：按 [terminology-ledger.md](terminology-ledger.md) 填写，和图表计划一起交用户确认。
   - **大纲与图表计划**：按所选模板列出章节、每节要点与篇幅权重；附图表计划、图示契约与无图判定，规则见 [diagrams.md](diagrams.md)。
   - 完成标准：用户确认论证卡、术语表、大纲与图表计划（含图示契约/无图判定）后再写全文。
3. **写初稿**。按所选模板的章节顺序与写作要点落笔。正文以段落为主，模板 bullet 只作脚手架，步骤/字段/对比才用列表。机制与算法按 SKILL.md 的「原理优先」展开；按计划把图落成 Mermaid 代码块、Typst `figure` 或 `canvas` 并在正文引用；图注写读图顺序与关键变化。缺证据时标缺口，回到[调研流程](research-workflow.md)的 `landscape` / `verify` 补证。
   - 完成标准：模板必填章节齐全；论证卡中的关键断言都有对应章节与证据；摘要、表格、图与正文的数字、精度、单位一致；计划中的每张图已落稿并有正文引用；无模板占位符或提纲残留。
4. **自检**。按所选模式的交付检查项逐项核对：`explainer` 用 [explainer-template.md](explainer-template.md) 的「交付自检」；`selection` / `evaluation` 用 [selection-rubric.md](selection-rubric.md) / [evaluation-rubric.md](evaluation-rubric.md) 的「评审检查清单」；图表按 [diagrams.md](diagrams.md) 第 10 节核对。Typst 按 [typst-guide.md](typst-guide.md) 编译并查看关键页面；Markdown 人工核对 Mermaid 与表格。
   - 完成标准：所选检查清单全部通过；术语、记号与视觉约定完成全篇扫查；图示通过视觉与语义核对；Typst 编译退出码 0 且无警告，或写明未编译原因与复现命令；Markdown 注明已人工核对、未运行渲染工具。
5. **交评审**。把草稿路径、模式、源格式、brief、论证卡、术语表、图表计划、已知证据缺口与自检结果交给[评审流程](review-workflow.md)；评审期间草稿保持只读。
   - 完成标准：评审收到完整交接信息。

评审报告的确认、修订与复检按[评审流程](review-workflow.md) 第 6 步执行；本流程不重复设确认点。

## 参考与模板

- 模板：[explainer-template.md](explainer-template.md)、[selection-template.md](selection-template.md)、[evaluation-template.md](evaluation-template.md)、[adr-rfc-template.md](adr-rfc-template.md)
- 检查项：[selection-rubric.md](selection-rubric.md)、[evaluation-rubric.md](evaluation-rubric.md)、[explainer-template.md](explainer-template.md) 的「交付自检」、[diagrams.md](diagrams.md) 第 10 节
- 规则与指南：[terminology-ledger.md](terminology-ledger.md)、[diagrams.md](diagrams.md)、[typst-guide.md](typst-guide.md)
- 模板文件：[tech-doc.typ](../templates/typst/tech-doc.typ)、[diagram-style.typ](../templates/typst/diagram-style.typ)、[example.typ](../templates/typst/example.typ)
