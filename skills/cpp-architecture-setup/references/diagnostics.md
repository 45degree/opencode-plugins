# setup 诊断处置

setup 阶段只看 `diagnostics` 与 `checks.<rule>.complete`；`findings` 留给 `cpp-architecture-check`。
每条诊断 = 一个"工具没看到证据"的洞：要么消掉，要么在 `setup-notes.md` 里写明豁免理由。

## 判定口径

| status       | 说明                             | 先做什么                         |
| ------------ | -------------------------------- | -------------------------------- |
| `error`      | 配置/环境级失败                  | 先修 TOML 与路径，再谈其它诊断   |
| `incomplete` | 有已启用规则 `complete == false` | 一定有对应诊断，逐条消           |
| `violations` | 覆盖完整、只是代码违规           | setup 可以结束，交给 check skill |

## 按 code 处置

| code                        | 含义                                                      | 处置                                                                  | 先向用户确认                |
| --------------------------- | --------------------------------------------------------- | --------------------------------------------------------------------- | --------------------------- |
| `run_error`                 | 配置/路径/依赖异常                                        | 查 TOML 与 `compile_commands` 的路径基准（相对 `.cpp-architecture/`） | 配置是否放错目录            |
| `invalid_compile_entry`     | 编译数据库条目格式或路径非法                              | 重新导出编译数据库；检查 `directory` 与 `arguments`                   | —                           |
| `analysis_failed`           | Clang 未成功解析该翻译单元                                | 补 `-I`、生成头、标准库路径；去掉 PCH/modules/响应文件/插件参数       | 该文件是否本就该被排除      |
| `clang_diagnostic`          | Clang 报出的编译问题                                      | 让项目先能编译；若是条件编译分支，考虑排除或补 `-D`                   | 这条分支是否在检查范围内    |
| `header_not_observed`       | 头没被任何成功翻译单元包含                                | 补编译条目或让受管源包含它；纯声明头确认 `header_kinds = "fragment"`  | 这个头是否仍是公开接口      |
| `source_not_analyzed`       | 源没有成功的编译命令                                      | 补编译数据库覆盖                                                      | 这个源是否已废弃            |
| `unattributed_include`      | 被包含的组件没声明 `package`，`include_layout` 无法判分组 | 给组件补 `package` → `[packages.*]`；或关闭分组检查                   | 组件归哪个包                |
| `policy_undeclared`         | 有直接依赖但 `allow` 未声明                               | 逐项补 `allow`；`allow = []` 是"禁止"不是"未声明"                     | 允许哪些直接依赖            |
| `dependency_unproven`       | 依赖关系证据不足                                          | 补编译上下文或确认归属                                                | 这条包含是否真实存在        |
| `unresolved_reference`      | 引用无法解析到实体                                        | 补头、补包含、确认归属                                                | 该引用属于哪个组件          |
| `entity_unresolved`         | 实体身份无法确定                                          | 同上；检查是否有重复定义                                              | —                           |
| `source_unreadable`         | 源文件读不到                                              | 修权限或路径                                                          | —                           |
| `diagnostic_suppressed`     | 诊断被编译选项屏蔽                                        | 去掉 `-w` 类选项                                                      | 这是否有意为之              |
| `external_guard_unresolved` | 外部 guard 目标无法确认                                   | 关闭 `external_guards` 或清理冗余外部 guard                           | 项目是否真有外部 guard 约定 |
| `guard_undef_ambiguous`     | `#undef` 使 guard 判定歧义                                | 清理该用法或关闭对应检查                                              | —                           |

## suggest-ownership 的 Needs review

草稿头注释里 `Needs review:` 列出的文件没有自动归属提议，按同一循环处理：逐个向用户确认组件/包归属，登记到 `setup-notes.md` 后在配置里补表。判定标准是职责（强内聚单一大类 + utility struct），不是所在目录。

## 常见误判

- **关规则、扩 `exclude_dirs` 消诊断**：诊断没了、覆盖也没了，等于假通过。排除必须逐项记录理由。
- **把 `violations` 当 setup 失败**：覆盖完整就算 setup 成功；违规是代码问题。
- **多头组件没填 `own_headers`**：`own_header_first` 覆盖不全，会被记成缺口而不是违规。
- **诊断数不降反升**：处置方向错了（例如给错组件加 `package`），回退这一步重新对齐归属。
