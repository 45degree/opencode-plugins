// Compilable example for the thin Typst template and diagram recipes.
// Build from this directory:
//   TYPST_FONT_PATHS=/path/to/fonts typst compile example.typ example.pdf
#import "tech-doc.typ": *
#import "@preview/lilaq:0.6.0" as lq
#import "@preview/fletcher:0.6.0" as fletcher: diagram, node, edge

#show: tech-doc.with(
  title: "向量检索方案对比：HNSW、IVF-PQ 与 Flat",
  subtitle: "模板示例 · 示例数据均为虚构，仅用于演示版式与图表",
  header: "docs-write · Typst 模板示例",
)

#callout[
  *示例结论。* 在延迟受限的在线场景中，示例推荐 HNSW。Flat 作为召回基线保留，IVF-PQ 仅在内存受限时考虑。
]

= 对比总表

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
  caption: [主结果对比（虚构示例数据；环境：单机 16 vCPU / 64 GB）],
) <tab-results>

@tab-results 汇总了三项指标，Recall\@10 的柱状对比见 @fig-recall。

= 数据图与流程图

#figure(
  lq.diagram(
    width: 15.5cm,
    height: 5.4cm,
    xaxis: (ticks: ((1, [HNSW]), (2, [IVF-PQ]), (3, [Flat]))),
    yaxis: (label: [Recall\@10 / %]),
    lq.bar(
      (1, 2, 3),
      (94, 88, 99),
      fill: (rgb("#1d4ed8"), rgb("#f59e0b"), rgb("#9ca3af")),
    ),
  ),
  caption: [Recall\@10 对比（虚构示例数据）],
  alt: "柱状图：HNSW 94%，IVF-PQ 88%，Flat 99%。",
) <fig-recall>

#figure(
  lq.diagram(
    width: 15.5cm,
    height: 5.4cm,
    xaxis: (label: [候选数 k], ticks: ((10, [10]), (20, [20]), (50, [50]), (100, [100]))),
    yaxis: (label: [Recall\@k / %]),
    lq.plot((10, 20, 50, 100), (72, 84, 93, 96), stroke: rgb("#1d4ed8"), mark: "o", label: [HNSW]),
    lq.plot((10, 20, 50, 100), (68, 80, 90, 95), stroke: rgb("#f59e0b"), mark: "s", label: [IVF-PQ]),
  ),
  caption: [Recall\@k 随候选数变化（虚构示例数据；环境：单机 16 vCPU / 64 GB）],
  alt: "折线图：HNSW 与 IVF-PQ 的 Recall@k 都随候选数增加而上升，HNSW 略高。",
) <fig-recall-curve>

#figure(
  diagram(
    node-stroke: 0.8pt + rgb("#93c5fd"),
    node-fill: rgb("#eff6ff"),
    spacing: 2.4em,
    node((0, 0), [查询向量], corner-radius: 4pt),
    edge("-|>"),
    node((1, 0), [候选生成], corner-radius: 4pt),
    edge("-|>"),
    node((2, 0), [重排模型], corner-radius: 4pt),
    edge("-|>"),
    node((3, 0), [Top-k 结果], corner-radius: 4pt),
  ),
  caption: [检索流程（Fletcher 原生矢量图）],
  alt: "流程图：查询向量依次经过候选生成、重排模型，输出 Top-k 结果。",
) <fig-flow>

= 指标代码

```python
def recall_at_k(hits, truth):
    """Sample metric definition."""
    return len(set(hits) & set(truth)) / len(truth)
```
