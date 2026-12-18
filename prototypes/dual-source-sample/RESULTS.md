# Ticket 10 原型：双源样张与 Typst 图表

> PROTOTYPE ONLY。分支 `prototype/dual-source-sample`，不合并回 `main`。

## 问题

同一篇小型技术选型/算法对比文章，分别用 Markdown + Mermaid 与 Typst 原生源产出短样张，验证排版、中文显示、图表外观、目录、代码块、编译链路与工作量，决定哪些模板、图表方案与导出链路进入 v1。

## 结论（Verdict）

- **Typst 原生源路线可行，进入 v1。** Typst 0.15.1 + 仓库内自维护薄模板（`tech-doc.typ`）能稳定生成 3 页中文技术报告：标题、决策摘要 callout、目录、编号章节、中英混排、表格题注、交叉引用、代码块与图表均正常。
- **Markdown 源可行但只保留源码形态**：`sample.md` 用 Mermaid 表达流程与标准 Markdown 表格；按 ticket 07/08，v1 不导出 PDF、不用 `mmdc` 验证语法。
- **v1 图表与代码包选型通过验证**：Lilaq 0.6.0（数据柱状图）、Fletcher 0.6.0（流程/架构图）、codly 2.0.0（代码块）、algorithmic 1.0.7（伪代码）均可编译；Fletcher 会拉取 CeTZ 0.5.3（LGPL 传递依赖）。
- **需要进入模板与参考的注意点**：中文字体必须显式安装并传 `--font-path`/`TYPST_FONT_PATHS`；Lilaq `bar` 的 x 轴要用数值加手工 ticks 才能显示中文候选名；Typst 正文中的 `@` 要写成 `\@`；algorithmic 的 `FnInline` 必须在括号调用里求值，排版行号存在轻微观感问题，建议作为参考片段提供并保留纯代码兜底。

## 原型资产

- `sample.md`：Markdown + Mermaid 版本（2.5 KB）
- `sample.typ`：Typst 原生版本（4.9 KB）
- `tech-doc.typ`：自维护薄模板候选（1.9 KB；仅原型，不能直接当生产模板）
- `sample.pdf`：Typst 编译产物（A4，3 页，146 KB）
- `preview-1.png`、`preview-2.png`、`preview-3.png`：100 dpi 预览图
- 报告路径：`prototypes/dual-source-sample/`

## 环境与依赖

- 临时安装 Typst 0.15.1（x86_64 Linux musl 二进制，放在 `/tmp/opencode/typst-bin/typst`）
- 中文字体：Noto Serif CJK SC、Noto Sans CJK SC（下载到 `/tmp/opencode/fonts`，通过 `TYPST_FONT_PATHS` 传入）
- 自动下载的 Typst 包（版本已固定）：
  - `@preview/lilaq:0.6.0`（依赖 `elembic:1.1.1`、`zero:0.6.1`、`tiptoe:0.4.0`）
  - `@preview/fletcher:0.6.0`（依赖 `cetz:0.5.3`、`oxifmt:1.0.0`）
  - `@preview/codly:2.0.0`
  - `@preview/algorithmic:1.0.7`
- 未验证：Typst HTML 导出（v1 不纳入）、Markdown→PDF/Quarto/Pandoc、`mmdc`（按 ticket 08 不用）。

## 复现命令

```bash
cd prototypes/dual-source-sample
TYPST_FONT_PATHS=/tmp/opencode/fonts /tmp/opencode/typst-bin/typst compile sample.typ sample.pdf
pdftoppm -png -r 100 sample.pdf preview
```

热缓存下编译耗时约 0.72 s（3 页；首次编译另需下载包）。本机系统没有 Noto CJK，需要字体目录；系统已装的 LXGW WenKai / WenQuanYi 可作为降级字体但未用于此样张。

## 实际遇到的问题与处理

1. 首次 `typst compile` 下载 `algorithmic` 遇到一次 TLS 连接 EOF，重试成功；包下载依赖网络，离线环境要预热缓存。
2. Lilaq `lq.bar(("HNSW", "IVF-PQ", "Flat"), ...)` 报错 `cannot subtract string from string`；改为数值 x 轴 `(1, 2, 3)` + `xaxis: (ticks: ((1, [HNSW]), ...))` 正常。
3. Typst 把正文 `Recall@10` 的 `@` 解析为引用标签导致编译错误；写成 `Recall\@10` 解决。
4. Fletcher 顺序 `node/edge("-|>")` 与显式坐标写法初期需要试错；最终链式流程图可稳定编译，图形整洁。
5. algorithmic 的 `Assign[$q_l$][FnInline[...]]` 会把 `FnInline[...]` 当字面文本；用 `Assign([$q_l$], FnInline[...][...])` 后才求值。伪代码行号/缩进观感一般，正式模板需封装样例或降低依赖。
6. 为了让目录参与验证，在 callout 后加 `#outline(title: [目录], depth: 2, indent: 1.4em)`；目录、页码、章节编号正常，文档保持 3 页。
7. codly 2.0.0 用 `show raw.where(block: true): codly.new` 即可，行号与语言徽标正常。

## 进入 v1 的决定

- Typst：采用自维护薄模板方向与上述固定版本包；模板中固化中文字体回退、TOC、题注、代码块与 callout 样式。
- 图表：数据图用 Lilaq；流程/架构图用 Fletcher；代码块用 codly；伪代码用 algorithmic 并附可直接复制的写法，允许退回普通代码块。CeTZ 的 LGPL 依赖在发布前确认。
- Markdown：只交 `.md` 源码（Mermaid 图 + Markdown 表格），不构建 PDF，不引入 mmdc 检查。
- 仍需在实现阶段处理：真实长文的分页与孤行控制、字体随环境缺失时的提示与降级、包缓存离线策略、algorithmic 排版打磨。
