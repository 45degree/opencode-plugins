---
name: code-construction
description: |
  处理 C++ 构造层的判断题：子程序该不该拆与参数契约、防御式检查放在哪、哪些设计决策该隐藏、
  用类型还是注释表达约束、判断链要不要换表、循环与分支怎么选型、测试用例是否够、评审怎么组织、
  先集成哪一块、该不该优化、缺陷卡在哪一步。
  触发：函数太长要不要拆 / 参数太多 / 该不该加 assert / 封装边界 / bool 改成 enum / switch 越来越长 /
  边界值怎么取 / 覆盖率够还漏 bug / code review 怎么开 / 联调先接哪块 / 这段怎么优化 / 复现总不稳定。
  不用于：格式、命名、魔法数字、布尔化简、函数长度与嵌套阈值等工具能判的项（clang-format、clang-tidy、
  编译器告警），也不用于内存安全、未定义行为与数据竞争（sanitizer）。
metadata:
  cangjie.generated-by: cangjie-tools v2.5.0
  cangjie.variant: single
  cangjie.bundle-id: bundle.code-complete
  cangjie.capability-count: 11
  cangjie.entrypoint-count: 1
---

# Code Complete 代码大全（第 2 版） — 全书能力入口

## 核心原则（七条主线）

概览与书名类问题不必加载能力卡：这七条加上 `references/cheatsheet.md` 的逐能力一行结论就够了。

1. 先跑工具再判断：clang-format、clang-tidy（检查集见 `resources/clang-tidy-construction-checks.yaml`）、编译器告警能判的项，不进判断流程。
2. 子程序只做一件事；判据是内聚与职责，不是行数，也不是参数个数。
3. 断言用于「不可能发生」，错误处理用于「可能发生」；断言里不能有副作用，也不能承担输入校验。
4. 隐藏的是会变的设计决策（数据结构、格式、规则、上限），不是代码行；暴露面由变化概率决定。
5. 用类型表达约束：有范围、有单位、有非法值、不可互换的概念建类型，不用注释和哨兵值兜。
6. 控制结构的选择由「退出条件放在哪」和「正常路径在哪」决定，边界靠手算三情形而不是改比较符试凑。
7. 质量活动按 评审 → 单元测试 → 调试 排列；性能按 度量 → 只改热点 → 再度量 排列，两者都不允许跳过前置。

## 能力路由（按意图读 1 张能力卡）

同一任务确实跨两张卡时（例如拆函数时顺带定参数校验），再读第二张，不超过 2 张。

| 用户意图                                                                                                | 能力卡                                           |
| ------------------------------------------------------------------------------------------------------- | ------------------------------------------------ |
| 判断函数该不该拆、怎么拆；设计参数表与返回约定；判断控制标志参数是否该拆                                | references/capabilities/routine-design.md        |
| 判断某处该加断言还是错误处理；决定发布版保留哪些检查；评估是否过度防御                                  | references/capabilities/defensive-programming.md |
| 判断某个设计细节要不要暴露；评估是否为将来变化加抽象；发现调用方绕过接口访问内部                        | references/capabilities/information-hiding.md    |
| 决定某概念用什么类型；判断 bool 是否该改成 enum；收敛全局变量与哨兵值                                   | references/capabilities/data-abstraction.md      |
| 判断判断链是否该换成表；选择直接/变址/阶梯存取；把业务规则从代码搬到数据                                | references/capabilities/table-driven-logic.md    |
| 选择 while/do-while/for 与 loop-with-exit；判断能否 break、循环边界怎么验；扁平化深层嵌套、整理复杂条件 | references/capabilities/control-structure.md     |
| 为函数/类设计单元测试用例；判断覆盖率够了为何还漏 bug；确定边界值与测试数据                             | references/capabilities/test-design.md           |
| 组织一次代码评审或检查会；决定评审形式与角色分工；维护检查表                                            | references/capabilities/review-process.md        |
| 决定先集成哪一块；评估一次性合并的风险；设计每日构建的冒烟检查                                          | references/capabilities/integration-strategy.md  |
| 判断该不该优化、优化哪里；评估某项微优化是否有效；决定回设计还是继续调整                                | references/capabilities/performance-tuning.md    |
| 定位一个复现不稳定或改一处坏一处的缺陷；判断什么时候该换调试方法；避免用特判掩盖症状                    | references/capabilities/debugging-discipline.md  |

**非能力类查询**：

- 书名 / 作者 / 章节 / 整书概览 → `references/overview.md`
- 决策规则速查（只要一句话结论） → `references/cheatsheet.md`
- 术语解释 → `references/glossary.md`
- 完整关键词索引（中英信号、能力 id、重要度） → `references/capability-index.md`

## 边界与判停

- 若缺陷源自需求或总体设计（做的是错的东西、结构撑不住），停止在语句层修补，明确指出应回退到哪一层，并说明证据。
- 若用户要的是格式、命名或复杂度阈值结论，停止判断，改为给出对应的 lint 命令与配置位置。
- 若缺少关键输入（调用点、取值范围、性能基线、评审人数），先索要；不得用默认值替用户决定。
- 若结论需要实际测量（性能、测试是否通过、集成是否成功），只给方法与判据，不替用户宣称已验证。
- 若问题落在并发模型、异常安全、模板元编程、ABI 或项目治理上，说明超出本书范围，不从本 skill 外推。
