// PROTOTYPE ONLY: throwaway Typst sample for ticket 10.
#import "@preview/lilaq:0.6.0" as lq
#import "@preview/fletcher:0.6.0" as fletcher: diagram, node, edge
#import "@preview/algorithmic:1.0.7"
#import algorithmic: style-algorithm, algorithm-figure
#import "tech-doc.typ": *

#show: tech-doc.with(
  title: "向量检索选型：HNSW 与 IVF-PQ 的本地知识库取舍",
  subtitle: "状态：提议 · 2026-12-18 · 样张：示例数据均为虚构，仅用于验证版式与流程",
)

#callout[
  *决策摘要。* 面向 200 万条中文技术文档切片、单机 16 vCPU / 64 GB 内存，在 P95 延迟不超过 80 ms、Recall\@10 不低于 0.90 的硬约束下，推荐 *HNSW + 重排模型* 作为在线检索主方案。IVF-PQ 仅在内存预算收紧或允许离线批量构建时进入候选；Flat 索引作为评估基线保留。
]

#outline(title: [目录], depth: 2, indent: 1.4em)

= 背景、目标与硬约束

现有 BM25 检索无法覆盖同义改写与跨段语义问题。团队需要在单机环境支持每日约 5% 的切片增量更新，并把 P95 延迟控制在 80 ms 内。

#figure(
  table(
    columns: (1.1fr, 1fr, 1.7fr),
    inset: 6pt,
    align: (left, left, left),
    hcell[约束], hcell[硬门槛], hcell[验证方式],
    [P95 查询延迟], [≤ 80 ms], [200 QPS、50 万查询样本压测],
    [Recall\@10], [≥ 0.90], [1,000 条人工标注查询],
    [内存占用], [≤ 24 GB], [进程 RSS 峰值],
    [增量更新], [每日], [构建与合并任务验收],
  ),
  caption: [硬约束与验证口径],
)

= 候选方案与评估标准

#figure(
  table(
    columns: (0.8fr, 1fr, 2.2fr),
    inset: 6pt,
    align: (left, left, left),
    hcell[候选], hcell[定位], hcell[主要取舍],
    [HNSW], [图索引], [查询快、召回高，内存占用较高],
    [IVF-PQ], [倒排 + 乘积量化], [内存省，需训练码本，召回受量化影响],
    [Flat], [暴力检索基线], [召回上限高，延迟不可接受],
  ),
  caption: [候选方案],
)

评估先过硬门槛，再做加权评分：Recall\@10 权重 45%，P95 延迟 35%，内存 20%。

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

= 对比结果

#figure(
  lq.diagram(
    width: 15.5cm,
    height: 5.8cm,
    xaxis: (ticks: ((1, [HNSW]), (2, [IVF-PQ]), (3, [Flat]))),
    yaxis: (label: [Recall\@10 (%)]),
    lq.bar(
      (1, 2, 3),
      (94, 88, 99),
      fill: (rgb("#1d4ed8"), rgb("#f59e0b"), rgb("#9ca3af")),
    ),
  ),
  caption: [Recall\@10 对比（示例数据，非实测结论）],
) <fig-recall>

@fig-recall 显示 HNSW 与 Flat 均满足召回硬门槛；IVF-PQ 为 0.88，未过硬门槛。延迟与内存的取舍见下表。

#figure(
  table(
    columns: (1.5fr, 1fr, 1fr, 1fr),
    inset: 6pt,
    align: (left, right, right, right),
    hcell[指标（示例）], hcell[HNSW], hcell[IVF-PQ], hcell[Flat],
    [Recall\@10], [0.94], [0.88], [0.99],
    [P95 延迟 / ms], [42], [61], [310],
    [内存 / GB], [18], [7], [26],
    [每日增量更新], [支持], [较慢], [支持],
  ),
  caption: [主结果对比（示例数据）],
) <tab-results>

#figure(
  diagram(
    node-stroke: 0.8pt + rgb("#93c5fd"),
    node-fill: rgb("#eff6ff"),
    spacing: 2.8em,
    node((0, 0), [查询向量], corner-radius: 4pt),
    edge("-|>"),
    node((1, 0), [候选生成\ HNSW / IVF-PQ], corner-radius: 4pt),
    edge("-|>"),
    node((2, 0), [重排模型], corner-radius: 4pt),
    edge("-|>"),
    node((3, 0), [Top-k 结果], corner-radius: 4pt),
  ),
  caption: [检索流程示意（Fletcher 原生矢量图）],
)

= 逐候选分析

== HNSW

- 优点：查询延迟与召回率满足硬门槛；增量更新简单。
- 代价：18 GB 内存接近预算上限，参数 $M$ 与 $"efSearch"$ 需要随数据增长重新评估。
- 证据缺口：跨分片路由尚未实测。

```python
def recall_at_k(hits, truth):
    """Sample metric definition for the prototype."""
    return len(set(hits) & set(truth)) / len(truth)
```

== IVF-PQ

- 优点：内存仅 7 GB，适合资源受限环境。
- 代价：Recall\@10 为 0.88，未过硬门槛；码本训练与参数调优需要额外离线任务。

= 结论与重评条件

推荐 *HNSW + 重排模型* 上线，先以 2 个分片灰度验证。出现以下任一条件时重评：内存超过 24 GB、Recall\@10 低于 0.90、P95 延迟连续一周超过 80 ms。
