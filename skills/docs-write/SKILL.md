---
name: docs-write
description: |
  撰写面向开发者的技术文档初稿：技术选型报告、方案对比、算法分析与评测长文。
  动笔前必问输出格式 Markdown（Mermaid 图表）或 Typst（排版与原生图表），再走大纲确认、初稿、自检与交评审。
  触发：写选型报告 / 方案对比 / 技术选型文章 / 算法评测长文 / benchmark 对比 / 性能对比长文 /
  结论先行文档 / 帮我起稿 / 把调研整理成文 / Markdown 还是 Typst / 技术方案 ADR 模板。
  不用于：资料调研与证据台账（用 docs-research）、成稿评审与事实核验（用 docs-review）、API 手册与产品教程。
---

# docs-write：技术文档写作

把调研材料、选型决策或算法评测结果写成结构完整、证据可追溯的技术文档初稿。

## 目标与适用场景

v1 覆盖两类主模式：

- `selection`：结论先行的技术选型报告（结构 A）。
- `evaluation`：算法分析 / 评测型长文（结构 B）。

轻量 ADR/RFC（结构 C）仅提供[参考模板](references/adr-rfc-template.md)，不注册为模式；用户要留档已定决策时引用，完整评测与选型仍走 A/B。

本 skill 可独立使用，也可接 `docs-research` 的证据台账，成稿后交 `docs-review`。不用于学术论文、LaTeX/APA 排版、产品手册与 runbook。

## 动笔前必问门

开始写作前只强制问一项：**输出用 Markdown 还是 Typst？** 用一句话说明差异，用户回答后记录到 brief。

| 源格式 | 交付物 | 图表与表格 | 编译检查 |
|---|---|---|---|
| Markdown | `.md` 源码 | Mermaid 代码块 + Markdown 表格 | 不编译，不导出 PDF/HTML |
| Typst | `.typ` 源码 + 编译后的 `.pdf` | Lilaq 数据图、Fletcher 图、Markdown 风格文本表、algorithmic 伪代码、codly 代码块 | `typst compile` 必须通过 |

其余信息（模式、读者、篇幅、图表需求、是否需要 C 参考模板）从上下文推断。信息不足且阻塞写作时再问一问，不强制固定问卷。

## 检查点与阶段流程

1. **格式询问**：确认 Markdown 或 Typst，记录 brief（模式、源格式、读者、篇幅、图表需求）。
2. **大纲确认**：按模式列出章节与每节要点，标明计划使用的表格与图；等用户确认后再写全文。
3. **初稿**：先写摘要 / 决策摘要与对比总表，再补背景、协议、分析与取舍。
4. **自检**：逐项过[写作检查清单](references/writing-checklist.md)；Typst 运行编译检查，Markdown 人工核对 Mermaid 与表格。
5. **交接评审**：把草稿、模式、源格式、brief、已知证据缺口与编译结果交给 `docs-review`。
6. **确认后修订**：拿到 review 报告后先请用户确认要应用的 findings；只改确认项，保留作者声音与观点，改完复检。不自动无限循环。

需要补证据或核对未证实时，显式调用 `docs-research` 的 `landscape` / `verify`；不要用生成文字填补数据缺口。

## 硬规则

1. **结论先行**：摘要或决策摘要写清推荐、核心依据、主要代价与适用条件。背景篇幅服务于结论。
2. **真实基线与替代方案**：至少两个真实候选，包含现状基线或“不做”。写清淘汰原因与未选方案的真实优点。
3. **对比表带口径**：每张对比表标注单位、环境 / 版本、数据来源或证据位置。硬门槛通过情况与加权得分分开列，原始指标不能只给加权分。
4. **不编造数据与来源**：没有实测就写“未实测 / 证据缺口 / 待验证”，给出验证计划。证据类型区分实测、引用、估算、假设与示例。
5. **证据可追溯**：数字与断言能回到来源链接、实验记录或附录；引用带版本与日期。证据状态沿用 `docs-research` 台账的五态：`已证实` / `不准确` / `无法证实` / `需作者确认` / `缺失`。
6. **表格与图表**：优先文本表格，禁止把表格截图当作唯一数据源。每张图有图题、编号、说明与正文引用，图与正文数值一致。
7. **条件化结论**：写清代价、风险、限制、失效边界与重评条件。避免脱离条件的“最强 / 最佳”判断。
8. **少空评价**：去掉无依据的形容词与模板总结句，把“观察—依据—判断”写清楚；保留作者观点与语气。

## 模式注册表

| 模式 | 文档类型 | 章节骨架 | 详细模板 |
|---|---|---|---|
| `selection` | 技术选型 / 方案对比报告（结构 A） | 决策摘要 → 背景、目标与约束 → 评估标准与硬门槛 → 候选与筛选 → 评估方法与证据 → 对比总表 → 逐候选分析 → 结论与取舍 → 风险、实施与重评 → 开放问题与附录 | [selection-template.md](references/selection-template.md) |
| `evaluation` | 算法分析 / 评测长文（结构 B） | 摘要 → 问题定义 → 方法 / 机制谱系 → 评测协议 → 主结果 → 消融、分片与错误分析 → 机制与工程实现 → 适用边界 → 限制与开放问题 → 结论、FAQ 与附录 | [evaluation-template.md](references/evaluation-template.md) |

结构 C（轻量 ADR/RFC）用 [adr-rfc-template.md](references/adr-rfc-template.md) 作为参考；不要把它写成完整评测报告。

小型选型可用结构 A 的精简版：决策摘要、背景与约束、候选、对比总表、结论、风险与重评条件。

## 双源写作分支

### Markdown 源

- 只交付 `.md` 源码。v1 不导出 PDF/HTML，不引入 Pandoc、Quarto、mmdc 依赖。
- 图表只用 Mermaid 代码块：`flowchart`、`sequenceDiagram`、`stateDiagram-v2`、`classDiagram`、`erDiagram` 等；图下给图题与说明，正文引用图号。
- 表格用 Markdown 表格，表头带单位，表下或表注给环境与来源。
- 自检方式：人工核对 Mermaid 语法、节点 / 边 / 标签与正文一致；不运行 `mmdc` 校验，也不宣称已做渲染验证。
- 写法片段与检查项见[写作检查清单](references/writing-checklist.md)。

### Typst 源

- 交付 `.typ` 源码与编译后的 `.pdf`（与源文件同目录，例如 `main.typ` → `main.pdf`）。
- 模板：复制 [tech-doc.typ](templates/typst/tech-doc.typ) 到项目目录，写 `#import "tech-doc.typ": *`，用 `#show: tech-doc.with(...)` 套用版式。模板只导入 codly 2.0.0，提供中文标题、标题编号、表题居上、图题、表头与 callout 样式。
- 固定包版本，导入必须写全版本：

| 包 | 固定版本 | 用途 | 说明 |
|---|---|---|---|
| Lilaq | `@preview/lilaq:0.6.0` | 柱状图、折线图等数据图 | MIT |
| Fletcher | `@preview/fletcher:0.6.0` | 流程、架构、状态图 | MIT；会拉取 CeTZ 0.5.3（LGPL 传递依赖，已接受） |
| algorithmic | `@preview/algorithmic:1.0.7` | 伪代码 | MIT；可退回普通代码块 |
| codly | `@preview/codly:2.0.0` | 代码块高亮与行号 | MIT；模板已导入 |

- 每张图放进 `figure`，提供 `caption`、`label` 与 `alt`（`alt` 接受字符串）；正文用 `@label` 引用。表格放进 `figure` 配表题与 label，表题位于表格上方。
- 字体：Noto Serif CJK SC（正文）与 Noto Sans CJK SC（标题），通过 `TYPST_FONT_PATHS` 或 `--font-path` 传入。
- 编译命令（在 `.typ` 所在目录）：

  ```bash
  TYPST_FONT_PATHS=/path/to/fonts typst compile main.typ main.pdf
  ```

  编译退出码为 0 且无警告才算通过；检查页数与关键页面版式。
- 缺少 `typst` CLI、字体或包下载失败时：明确报告“未编译”及原因，给出确切的安装或编译命令。不得声称已生成 PDF，不得交付空 PDF。Universe 包首次编译会自动从 packages.typst.org 下载，可能遇到网络失败，重试或预热缓存。
- 常见坑：
  - Lilaq `bar` 的 x 轴用数值 `(1, 2, 3)` 并配 `xaxis: (ticks: ...)`，才能显示中文候选名。
  - 正文中的 `@` 要写成 `\@`（如 `Recall\@10`），否则被解析为引用标签。
  - algorithmic 的 `FnInline` 必须在括号调用内求值；排版行号观感一般时退回普通代码块。
  - `figure` 的 `alt` 参数使用字符串，content 块会报错。
- 不提供 HTML 导出，不使用 LaTeX、tectonic 或 APA。
- 完整片段、版本与排错见[Typst 指南](references/typst-guide.md)；可编译示例见 [example.typ](templates/typst/example.typ)。

## 交接协议

- **从 `docs-research` 接收**：研究问题、候选池与基线、证据台账、来源与日期、评测协议、缺失数据、条件化建议。缺数据时直接标缺口或请用户补，不补造。沿用台账五态状态；实测、引用、估算、假设与示例作为独立的证据类型记录，不改写状态。
- **交给 `docs-review`**：草稿路径、模式、源格式、brief、已知证据缺口、Typst 编译结果或 Markdown 自检结果。审查期间只交稿，不擅自修改。
- **评审后修订**：按用户确认的 findings 修改，逐条说明已改 / 拒绝及理由，复跑编译或自检，列出未解决风险。

## 参考与模板

- [selection-template.md](references/selection-template.md)：结构 A 选型报告模板与必填项。
- [evaluation-template.md](references/evaluation-template.md)：结构 B 算法评测长文模板与必填项。
- [adr-rfc-template.md](references/adr-rfc-template.md)：结构 C 轻量 ADR/RFC 参考模板。
- [writing-checklist.md](references/writing-checklist.md)：表格、图表、证据、中文表达与交付自检。
- [typst-guide.md](references/typst-guide.md)：编译命令、字体与包版本、图表示例、常见坑。
- [tech-doc.typ](templates/typst/tech-doc.typ)：生产薄模板。
- [example.typ](templates/typst/example.typ)：可编译示例（Lilaq 柱状图、Fletcher 流程图、codly 代码块）。

## 交付前清单

- [ ] 已询问并记录 Markdown 或 Typst。
- [ ] 大纲已经用户确认。
- [ ] 章节覆盖所选模式的必填项。
- [ ] 对比表带单位、环境与来源；结论与表格数值一致。
- [ ] 未验证内容显式标注，证据可追溯。
- [ ] Typst 已编译通过；或已报告未编译原因与命令。Markdown 已人工核对 Mermaid。
- [ ] 已交 `docs-review`，等用户确认报告后再应用修复。
