# setup 诊断处置

`error` 先查标准错误和配置路径；`incomplete` 先找出 `checks` 中 `complete == false` 的规则。按诊断的 `code` 查下表。表外诊断按 `message` 和文件位置定位；有 `compile_entries` 时，核对编译数据库的对应条目（下标从 0 开始）。

| code                                            | 含义                                            | 处置                                                             | 涉及范围或策略时确认         |
| ----------------------------------------------- | ----------------------------------------------- | ---------------------------------------------------------------- | ---------------------------- |
| `run_error`                                     | 配置/路径/依赖异常                              | 按 `message` 核对 TOML 字段、路径基准或运行环境；工作进程意外退出也记此码，用 `--jobs 1` 定位 | —                            |
| `invalid_compile_entry`                         | 编译数据库条目格式或路径非法                    | 重新导出编译数据库；检查 `directory` 与 `arguments`              | —                            |
| `analysis_failed`                               | Clang 未成功解析该翻译单元                      | 补 `-I`、生成头、标准库路径；去掉 PCH/modules/响应文件/插件参数  | 该文件是否本就该被排除       |
| `clang_diagnostic`                              | Clang 报出的编译问题                            | 让项目先能编译；若是条件编译分支，考虑排除或补 `-D`              | 这条分支是否在检查范围内     |
| `header_not_observed`                           | 头没被任何成功翻译单元包含                      | 找到实际包含该头的翻译单元，补齐其编译上下文                     | 这个头是否仍是公开接口       |
| `source_not_analyzed`                           | 源没有成功的编译命令                            | 补编译数据库覆盖                                                 | 这个源是否已废弃             |
| `unattributed_include`                          | `include_layout` 无法判定包含目标的分组         | 核对包含目标、头文件归属和两侧组件的 `package`                   | 头属于哪个组件、组件归哪个包 |
| `policy_undeclared`                             | 所跨边界缺少检查所需的 `allow`                  | 按诊断的 `field` 填入用户确认的直接依赖                          | 允许哪些直接依赖             |
| `dependency_unproven`                           | 依赖关系证据不足                                | 补编译上下文或确认归属                                           | 这条包含是否真实存在         |
| `unresolved_reference`                          | 引用无法解析到实体                              | 补头、补包含、确认归属                                           | 该引用属于哪个组件           |
| `entity_unresolved`                             | 实体身份无法确定                                | 同上；检查是否有重复定义                                         | —                            |
| `source_unreadable`                             | 源文件读不到                                    | 修权限或路径                                                     | —                            |
| `diagnostic_suppressed` / `warnings_suppressed` | pragma 或编译选项屏蔽了检查所需的警告           | 核对 pragma 的作用域或带 `-w` 的编译条目，恢复可观测的编译上下文 | 屏蔽是否属于项目约定         |
| `external_guard_unresolved`                     | 外部 guard 的包含目标未在成功的翻译单元中出现   | 补齐覆盖该包含分支的编译上下文                                   | 项目是否采用外部 guard 约定  |
| `guard_undef_ambiguous`                         | 嵌套条件中的 `#undef` 使 guard 的有效性无法判定 | 定位指令并记录阻塞；若需改代码，由维护者处理后重跑               | 该条件分支是否在范围内       |
