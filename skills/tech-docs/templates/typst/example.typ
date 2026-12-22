// Compilable example for the thin Typst template and polished diagram recipes.
// Build from this directory:
//   TYPST_FONT_PATHS=/path/to/fonts typst compile example.typ example.pdf
#import "tech-doc.typ": *
#import "diagram-style.typ": *
#import "@preview/lilaq:0.6.0" as lq

#show: tech-doc.with(
  title: "向量检索方案对比：HNSW、IVF-PQ 与 Flat",
  subtitle: "模板示例 · 示例数据均为虚构，仅用于演示版式与图表",
  header: "tech-docs · Typst 模板示例",
)

#callout[
  *示例结论。* 在延迟受限的在线场景中，示例推荐 HNSW。Flat 作为召回基线保留，IVF-PQ 仅在内存受限时考虑。
]

= 对比总表

#figure(
  table(
    columns: (1.5fr, 1fr, 1fr, 1fr),
    inset: 7pt,
    align: (left, right, right, right),
    hcell[指标（示例）], hcell[HNSW], hcell[IVF-PQ], hcell[Flat],
    [Recall\@10 / %], [94], [88], [99],
    [P95 延迟 / ms], [42], [61], [310],
    [内存 / GB], [18], [7], [26],
  ),
  caption: [主结果对比（虚构示例数据；环境：单机 16 vCPU / 64 GB）],
) <tab-results>

@tab-results 汇总了三项指标，Recall\@10 的柱状对比见 @fig-recall。

= 检索流程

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
  caption: [检索流程（示意；卡片颜色表示处理阶段，不是性能等级）],
  alt: "流程图：查询向量依次经过候选生成、重排模型，输出 Top-k 结果。",
) <fig-flow>

@fig-flow 用四种语义色区分输入、召回、重排与输出；同类节点在全文保持同一颜色。

= 数据图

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
  caption: [Recall\@10 对比（虚构示例数据；越高越好）],
  alt: "柱状图：HNSW 94%，IVF-PQ 88%，Flat 99%。",
) <fig-recall>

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
  caption: [Recall\@k 随候选数变化（虚构示例数据；环境：单机 16 vCPU / 64 GB）],
  alt: "折线图：HNSW 与 IVF-PQ 的 Recall@k 都随候选数增加而上升，HNSW 略高。",
) <fig-recall-curve>

= 指标代码

```python
def recall_at_k(hits, truth):
    """Sample metric definition."""
    return len(set(hits) & set(truth)) / len(truth)
```
