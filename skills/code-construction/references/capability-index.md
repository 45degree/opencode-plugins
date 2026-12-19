# 能力索引（关键词与重要度）

路由看 SKILL.md 的意图表。这里补三类信息：能力 id、重要度、每个能力的语言信号（中英双写）。本表按能力分组，不分场景。

| capability_id                           | 标题                       | 重要度   | 语言信号                                                     | 能力卡                                |
| --------------------------------------- | -------------------------- | -------- | ------------------------------------------------------------ | ------------------------------------- |
| cap.code-complete.routine-design        | 子程序职责与接口契约       | critical | 拆函数、参数太多、内聚、耦合、refactor、cohesion             | capabilities/routine-design.md        |
| cap.code-complete.defensive-programming | 防御式编程：检查位置与手段 | critical | 断言、assert、错误处理、隔离带、参数校验、defensive          | capabilities/defensive-programming.md |
| cap.code-complete.information-hiding    | 信息隐蔽与变化隔离         | high     | 信息隐蔽、封装、暴露面、encapsulation、information hiding    | capabilities/information-hiding.md    |
| cap.code-complete.data-abstraction      | 数据抽象与类型设计         | high     | 自建类型、ADT、enum class、强类型、magic value、哨兵值       | capabilities/data-abstraction.md      |
| cap.code-complete.table-driven-logic    | 表驱动逻辑                 | high     | 表驱动、查表、switch 太长、if-else 链、lookup table          | capabilities/table-driven-logic.md    |
| cap.code-complete.control-structure     | 控制结构：选型与边界验算   | critical | 循环、do-while、loop-with-exit、嵌套、边界、off-by-one、goto | capabilities/control-structure.md     |
| cap.code-complete.test-design           | 测试用例设计               | critical | 单元测试、用例设计、边界值、等价类、覆盖率、coverage         | capabilities/test-design.md           |
| cap.code-complete.review-process        | 评审组织                   | high     | 评审、code review、检查表、inspection、walkthrough           | capabilities/review-process.md        |
| cap.code-complete.integration-strategy  | 集成策略                   | medium   | 集成、联调、自顶向下、自底向上、冒烟测试、smoke test         | capabilities/integration-strategy.md  |
| cap.code-complete.performance-tuning    | 性能调整工作流             | high     | 性能、优化、profiler、热点、Pareto、过早优化、optimization   | capabilities/performance-tuning.md    |
| cap.code-complete.debugging-discipline  | 调试纪律                   | high     | 调试、定位、复现、二分、根因、debug、root cause              | capabilities/debugging-discipline.md  |
