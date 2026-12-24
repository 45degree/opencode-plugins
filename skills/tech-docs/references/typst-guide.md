# Typst 写作与编译指南

本指南对应 `tech-docs` 写作流程的 Typst 源分支，基于 Typst 0.15.1 与仓库薄模板 [tech-doc.typ](../templates/typst/tech-doc.typ)、样式模块 [diagram-style.typ](../templates/typst/diagram-style.typ) 的实际编译验证。可编译样例见 [example.typ](../templates/typst/example.typ)。

图表必要性、默认出图、图型选择、数据图与可访问性规则见 [diagrams.md](diagrams.md)；本指南给可编译配方、固定版本与常见坑。

## 1. 环境与版本

| 组件 | 固定版本 / 要求 | 用途 |
|---|---|---|
| Typst CLI | 0.15.1 | 编译 `.typ` 与下载 Universe 包 |
| 字体 | Times New Roman、Songti SC（回退 Noto Serif CJK SC） | 英文 / 数字用 Times New Roman，中文用宋体 Songti SC；系统自带字体可直接用，也可通过 `TYPST_FONT_PATHS` 或 `--font-path` 传入 |
| Lilaq | `@preview/lilaq:0.6.0` | 数据图（柱状图、折线图等）；MIT |
| Fletcher | `@preview/fletcher:0.6.0` | 流程、架构、状态图；MIT，拉取 CeTZ 0.5.3（LGPL 传递依赖，已接受） |
| algorithmic | `@preview/algorithmic:1.0.7` | 伪代码；MIT，可退回普通代码块 |
| codly | `@preview/codly:2.0.0` | 代码块高亮与行号；MIT，模板已导入 |

检查环境：

```bash
typst --version
typst fonts | grep -E "Songti SC|Times New Roman|Noto Serif CJK"
typst fonts --font-path /path/to/fonts | grep -E "Songti|Times|Noto Serif CJK"
```

环境提示：

- macOS 自带 `Songti SC` 与 `Times New Roman`；Linux / CI 若缺字体需安装对应字体（或用 `Noto Serif CJK SC` 回退），并通过 `--font-path` / `TYPST_FONT_PATHS` 传入，否则缺字或回退。
- 包索引来自 packages.typst.org；首次编译自动下载并缓存到 `~/.cache/typst/packages/preview`。离线或网络不稳时先预热缓存；遇到 TLS EOF 或连接中断直接重试。
- 所有 `#import` 必须写全版本号，例如 `@preview/lilaq:0.6.0`。

## 2. 模板与编译

复制模板到文档目录（与正文同目录）：

```bash
cp /path/to/skills/tech-docs/templates/typst/tech-doc.typ ./tech-doc.typ
cp /path/to/skills/tech-docs/templates/typst/diagram-style.typ ./diagram-style.typ
```

最小文档骨架：

```typst
#import "tech-doc.typ": *

#show: tech-doc.with(
  title: "文档标题",
  subtitle: "状态：提议 · 2026-12-18",
  header: "短页眉",
)

#callout[
  *决策摘要。* 简短推荐与主要依据。
]

#toc(depth: 2)

= 背景与约束

正文段落。
```

模板提供：

- A4 页面、页眉短线与页码；中文用宋体（`Songti SC`，回退 `Noto Serif CJK SC`），英文与数字用 `Times New Roman`（含行内 `raw` 标识符）。字体栈为 `("Times New Roman", "Songti SC", "Noto Serif CJK SC", "Noto Serif")`，不要改回 Noto Sans 黑体或单独给标题换字体。
- 所有标题（含一级）与文档标题统一黑色 `ink`，不使用强调色；标题编号同样为黑色。强调色只留给表格上下线、callout 左边线等装饰。
- 标题编号 `1.1`、三级标题字号 16 / 13 / 11 pt，统一字重 bold；段首缩进两字符（`first-line-indent: 2em, all: true`），段间距 1.05em、leading 0.95em。
- 各级标题上下留白由模板统一设置（一级 2.0 / 1.1 em，二级 1.7 / 0.95 em，三级 1.5 / 0.85 em），不要手动加 `v(...)` 或覆盖 `block(above, below)`。
- `callout` 摘要块、`hcell` 表头单元格、`toc()` 目录。
- 表格 `figure` 的题注自动置于表格上方；题注、表格单元格、列表项不继承首行缩进；代码块自动交给 codly 处理。
- 表格默认套用 booktabs 风格：无竖线，顶线与底线为强调色粗线，表头行浅色底 + 强调色下划线，数据行浅灰斑马纹，9.2pt 字号与宽松单元格内边距。直接写 `table(...)` 即可生效，不要手动加 `stroke: 0.5pt` 网格线或 `inset: 4pt`，否则会覆盖模板样式。
- 字体可用性先查：`typst fonts | grep -E "Songti SC|Times New Roman"`；系统缺字体时安装对应字体文件并通过 `TYPST_FONT_PATHS` 传入，不要悄悄换字体。可用 `pdffonts main.pdf` 核对实际嵌入的是 `Songti*-SC` 与 `TimesNewRomanPS*`。
- 不要在正文另设字体、标题颜色、标题间距或首行缩进；图内文字沿用这套字体（CeTZ `canvas` / `content` 默认继承正文）。机制图不要导入 `diagram-style.typ` 的无衬线卡片。
- `diagram-style.typ` 提供统一配色、卡片节点与图表封装，按需导入；其中图表文字沿用无衬线设置，正文、标题与题注仍按上面的字体栈。

编译命令（在 `.typ` 所在目录）：

```bash
TYPST_FONT_PATHS=/path/to/fonts typst compile main.typ main.pdf
```

等价写法：

```bash
typst compile --font-path /path/to/fonts main.typ main.pdf
```

交付前确认退出码为 0 且无警告，打开 PDF 检查页数与关键页面。缺少 `typst` CLI、字体或包时，停止并报告“未编译 + 原因 + 复现命令”，只陈述实际编译结果。

编译示例自检（输出放仓库外，保持仓库不含生成物）：

```bash
TYPST_FONT_PATHS=/tmp/opencode/fonts typst compile example.typ /tmp/opencode/tech-docs-example.pdf
```

## 3. 片段与用法

### 对比表与 figure

```typst
#figure(
  table(
    columns: (1.5fr, 1fr, 1fr, 1fr),
    inset: 6pt,
    align: (left, right, right, right),
    hcell[指标（示例）], hcell[HNSW], hcell[IVF-PQ], hcell[Flat],
    [Recall\@10 / %], [94], [88], [99],
    [P95 延迟 / ms], [42], [61], [310],
    [内存 / GB], [18], [7], [26],
  ),
  caption: [主结果对比（示例数据；环境：单机 16 vCPU / 64 GB）],
) <tab-results>

@tab-results 给出三项指标；图为表数据配图时注明同源。
```

### 效果画面（`image` 对照图与测试图）

效果画面的数量、测试条件、测试维度、自建 demo 与图注内容按 [explainer-template.md](explainer-template.md)「效果画面：自建 demo 与效果测试」；本节只列 Typst 排版与文件要求：

- 用 `image` 放进 `figure`，把图片复制到输出目录或写相对路径；`caption` 写清测试条件与读图结论，`alt` 描述画面，正文用 `@label` 引用。
- 效果图缩到约 800–1000 px 宽并转成 JPEG（质量约 80）；单篇 PDF 控制在约 1.2 MB 以内。审阅页把 PDF 以 base64 数据 URI 内嵌进 HTML，单篇 PDF 超过约 2 MB 时浏览器可能加载不出。

```typst
#figure(
  image("images/demo_compare.jpg", width: 100%),
  caption: [自测 / 复现（非仓库实机画面）：同一机位、同一样本数下 方法（左）与基线（右）的对照；观察点：接触阴影与间接光亮度。脚本 `demo.py`，480×320，参数见 `metrics.json`。],
  alt: "左右并排的渲染对照：左图接触阴影更深、间接光更暖，右图较平。",
) <fig-demo>
```

### 图表样式（diagram-style.typ）

复制 `diagram-style.typ` 与模板同目录，按需导入：

```typst
#import "diagram-style.typ": *
```

它提供统一视觉约定：`palette`（语义色）、`series`（系列色）、`dnode` / `dedge` / `flow`（Fletcher 卡片节点与流程图）、`chart`（Lilaq 白底、无边框、浅网格、无衬线标签与左上角图例）。同一文档的流程图与数据图共用 `palette.blue` / `palette.teal` / `palette.amber` / `palette.slate`，颜色跨图同义；需要自定义时从 `palette` 取色，不要每张图另起一套颜色。

### Lilaq 0.6.0：柱状图

用 `chart(...)` 包装 `lq.bar`；x 轴用数值坐标，中文候选名写进手工 `ticks`。柱宽约 40–50%，在柱顶放少量直接数值标签。

```typst
#import "@preview/lilaq:0.6.0" as lq

#figure(
  chart(
    height: 5.4cm,
    xaxis: (ticks: ((1, [HNSW]), (2, [IVF-PQ]), (3, [Flat]))),
    yaxis: (
      label: [Recall\@10 / %],
      ticks: ((0, [0]), (25, [25]), (50, [50]), (75, [75]), (100, [100])),
    ),
    lq.bar(
      (1, 2, 3),
      (94, 88, 99),
      width: 42%,
      fill: (palette.blue, palette.teal, palette.amber),
      stroke: none,
    ),
    lq.place(1, 94, align: bottom + center, pad(0.2em)[*94*]),
    lq.place(2, 88, align: bottom + center, pad(0.2em)[*88*]),
    lq.place(3, 99, align: bottom + center, pad(0.2em)[*99*]),
  ),
  caption: [Recall\@10 对比（示例数据）],
  alt: "柱状图：HNSW 94%，IVF-PQ 88%，Flat 99%。",
) <fig-recall>
```

正文引用 `@fig-recall`。图中数值、单位与对比表保持一致；示例数据在图题说明。

### Lilaq 0.6.0：折线图

趋势与权衡数据画折线图时，x 轴用数值，颜色、标记与图例同时编码。手动指定少量 y 轴刻度，避免自动刻度拥挤。只能用证据台账中的实测或引用数据。没有数据就给表或验证计划。

```typst
#import "@preview/lilaq:0.6.0" as lq

#figure(
  chart(
    height: 5.8cm,
    xaxis: (
      label: [候选数 k],
      ticks: ((10, [10]), (20, [20]), (50, [50]), (100, [100])),
    ),
    yaxis: (
      label: [Recall\@k / %],
      ticks: ((70, [70]), (80, [80]), (90, [90]), (100, [100])),
    ),
    lq.plot((10, 20, 50, 100), (72, 84, 93, 96), stroke: palette.blue, mark: "o", label: [HNSW]),
    lq.plot((10, 20, 50, 100), (68, 80, 90, 95), stroke: palette.teal, mark: "s", label: [IVF-PQ]),
  ),
  caption: [Recall\@k 随候选数变化（示例数据；环境：单机 16 vCPU / 64 GB）],
  alt: "折线图：HNSW 与 IVF-PQ 的 Recall@k 都随候选数增加而上升，HNSW 略高。",
) <fig-recall-curve>
```

图注写明误差条类型（SD / SEM / CI）、样本量 n、缺失数据与统计标记；配色用色盲友好方案并配合形状或线型，具体见 [diagrams.md](diagrams.md)。

### Fletcher 0.6.0：流程 / 架构图

`flow(...)` 统一间距、边线与箭头样式，并统一圆角。`dnode(...)` 用 `tone` 选择语义色，可写标题与副标题。先规划主路径，再补分支。单图优先 5–9 个主要节点。

```typst
#figure(
  flow(
    dnode((0, 0), [], tone: "slate", title: "查询向量", subtitle: "768 维 · 归一化"),
    dedge("-|>"),
    dnode((1, 0), [], tone: "blue", title: "候选生成", subtitle: "HNSW / IVF-PQ"),
    dedge("-|>"),
    dnode((2, 0), [], tone: "teal", title: "重排模型", subtitle: "Cross-Encoder"),
    dedge("-|>"),
    dnode((3, 0), [], tone: "amber", title: "Top-k 结果", subtitle: "返回调用方"),
  ),
  caption: [检索流程（Fletcher 原生矢量图）],
  alt: "流程图：查询向量依次经过候选生成、重排模型，输出 Top-k 结果。",
) <fig-flow>
```

`tone` 可用 `blue`、`teal`、`amber`、`slate`。同色同义跨图一致。需要自定义节点时继续用 `dnode`，位置坐标与分组布局按 Fletcher 语法。不要为每张图重复设置颜色、圆角与字号。

`Fletcher` 依赖 CeTZ 0.5.3，后者为 LGPL-3.0-or-later；该传递依赖已接受，无需额外配置。

### algorithmic 1.0.7：伪代码

`FnInline` 必须放进括号调用参数中求值。写成 `Assign[$q_l$][FnInline[...]]` 会把 `FnInline[...]` 当作文本渲染。

```typst
#import "@preview/algorithmic:1.0.7"
#import algorithmic: style-algorithm, algorithm-figure

#algorithm-figure(
  "HNSW 近邻检索（示意）",
  vstroke: 0.5pt + rgb("#d1d5db"),
  {
    import algorithmic: *
    Procedure(
      "Search-HNSW",
      ("v", "ef"),
      {
        Comment[从入口层贪心下降到最近层]
        Assign([$q_l$], FnInline[greedy-down][$v$])
        While(
          $l > 0$,
          {
            Assign([$q_l$], FnInline[local-search][$q_l, "ef"$])
            Assign([$l$], $l - 1$)
          },
        )
        Return(FnInline[top-k][$q_0$])
      },
    )
  },
)
```

该包排版行号与缩进观感一般；算法不复杂或排版异常时，退回普通代码块，正文说明伪代码含义即可。正确性优先于排版观感。

### codly 2.0.0：代码块

模板已写 `#import "@preview/codly:2.0.0" as codly` 与 `show raw.where(block: true): codly.new`。正文直接写带语言标记的围栏代码块，即自动获得行号与高亮：

````markdown
```python
def recall_at_k(hits, truth):
    """Sample metric definition."""
    return len(set(hits) & set(truth)) / len(truth)
```
````

若在模板之外单独使用 codly，需要自行导入并加同一条 show 规则。

## 4. 常见坑与排错

| 现象 / 报错 | 原因 | 处理 |
|---|---|---|
| `cannot subtract string from string`（Lilaq） | 直接把字符串当 x 值传给 `lq.bar` | x 用 `(1, 2, 3)` 等数值，中文名写进 `xaxis: (ticks: ...)` |
| 正文 `Recall@10` 被解析为引用，报 label 不存在或编译失败 | Typst 把 `@` 当引用语法 | 正文与标题写 `Recall\@10`；代码块内不需要转义 |
| `expected string or none, found content`（figure `alt`） | `alt:` 传了 `[...]` content 块 | 改成字符串：`alt: "图的内容描述"` |
| `FnInline[...]` 显示成字面文本（algorithmic） | 未在括号调用内求值 | 写成 `Assign([$q_l$], FnInline[greedy-down][$v$])`；仍异常则退回代码块 |
| 中文缺字、方框或回退字体 | 未安装宋体 / Times New Roman 或缺字体路径 | `typst fonts | grep -E "Songti SC|Times New Roman"`；macOS 自带，Linux 安装对应字体或传入 `TYPST_FONT_PATHS` |
| 首次编译下载包 TLS EOF / 超时 | packages.typst.org 网络问题 | 重试编译；预热 `~/.cache/typst/packages/preview` |
| `file not found` 指向 `@preview/...` | 包未下载或缓存不完整 | 检查网络、版本号写全，重试 |
| 找不到 `tech-doc.typ` 或 `diagram-style.typ` | 模板或样式模块未复制到文档目录 | 复制两个文件到文档目录；只用模板时移除 `diagram-style.typ` 的导入 |
| 表格题注在下方 | 未把表格包进 `figure` 或未套用模板 | 用 `#figure(table(...), caption: [...])` 并套 `tech-doc` |

## 5. 交付与未编译报告

- 编译产生的 PDF、PNG 不进入 skill 仓库；交付给用户的 PDF 放在用户文档目录。
- 未编译报告模板：

  ```text
  未编译：<缺少 typst CLI / 缺少宋体或 Times New Roman 字体 / 包下载失败：具体错误>。
  复现命令：TYPST_FONT_PATHS=/path/to/fonts typst compile main.typ main.pdf
  ```

- 交付前确认：`typst compile` 退出码 0、无警告；所有 `@label` 可解析；`figure` 有 caption、label、alt；正文 `@` 已转义。
