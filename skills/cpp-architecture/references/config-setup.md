# 生成 cpp-arch-check.toml（setup 指南）

面向 agent：给一个 C++ 工程写出 **能被真实证据支撑** 的检查配置。工具只读取编译数据库里实际生效的编译命令，不启动编译、不猜文件归属。配置写错比不检查更糟——它会把"没看到"伪装成"没问题"。

## 0. 先拿到编译数据库（硬前提）

配置文件里 `compile_commands` 指向一个真实的 `compile_commands.json`。没有它就不要往下写。

| 构建方式 | 生成命令 |
| --- | --- |
| CMake | `cmake -S . -B build -DCMAKE_EXPORT_COMPILE_COMMANDS=ON` |
| Make / 自定义 | `bear -- make -j` → `compile_commands.json` |
| Bazel / ninja / MSBuild | 用对应导出插件；`ninja -t compdb` 适用于 ninja |

要求：条目覆盖**所有受管源文件**，`arguments` 或 `command` 是 Clang/GCC 风格的真实命令，`directory` 正确，且不依赖 PCH、C++ modules、响应文件、编译器插件（工具不支持）。条目里的 `-I` 必须能解析标准库与第三方头；目标项目自己的第三方/生成头也要在机器上存在。

> 不要手写编造 `compile_commands.json`。工具用 Clang 按条目的实际参数解析；伪造的条目会产出 `analysis_failed` / `clang_diagnostic`，或直接把文件判成未覆盖。

## 1. 最小骨架

相对路径一律以**配置文件所在目录**为基准。把配置放在项目根（或 `build/` 旁能正确相对寻址的位置）。

```toml
version = 1
compile_commands = "build/compile_commands.json"
output = "build/reports/cpp-arch-check.json"
exclude_dirs = ["vendor", "build/generated"]

[components.core]
headers = ["include/core.hpp"]
sources = ["src/core.cpp"]

[checks.own_header_first]
enabled = true
```

- `version` 必须为 `1`；`compile_commands`、`output` 必填且不能是同一个文件，也不能等于配置自身或任何受管输入。
- `exclude_dirs` 下的文件不参与规则判断，但 Clang 若编译需要仍会读取它们。
- `[checks.X]` 出现即启用（`enabled = true` 是默认）；至少要启用一条规则、至少声明一个组件。
- 一条规则可用 `components = ["core", "util"]` 限定范围；省略则覆盖全部组件。环检查仍看完整组件图。

## 2. 用 suggest-ownership 起草归属，不要凭目录名硬猜

```sh
cpp-arch-check --config cpp-arch-check.toml suggest-ownership --output cpp-arch-check.draft.toml
```

它读编译数据库、可选的 CMake File API 回复（`--cmake-api DIR`，默认自动发现编译数据库旁的回复）和源文件，只给归属**无歧义**的文件补 `[components.*]` / `[packages.*]` 表；歧义项列出来待人判断，绝不自动猜。已有归属保持不变，`allow` 从不自动声明。

草稿写到**配置文件旁边**以保持相对路径基准。`--output` 拒绝覆盖已有文件；不带 `--output` 则打印到 stdout。首次可以从只有 `version` / `compile_commands` / `output` 的空配置起步。

起草后核对三件事：组件名是否反映逻辑职责、头文件/源文件是否漏登记、`allow` 须逐项向用户确认后填写（工具不会推断"允许的依赖"）。

## 3. 渐进启用规则

第一遍只启用确定性最高、不需要额外元数据的几条，把 `status == 2` 和配置错误清干净后再加。

| 阶段 | 建议启用 | 需要的额外配置 |
| --- | --- | --- |
| A 基础卫生 | `own_header_first`、`include_guards`、`header_isolation`、`source_layout`、`include_layout` | 多头组件填 `own_headers`；`include_layout` 要判分组，组件需声明 `package`，否则报 `unattributed_include` 覆盖缺口 |
| B 实体与边界 | `external_definition_declared`、`cross_component_definition`、`local_redeclaration`、`cross_component_friends`、`component_boundaries` | `private_patterns`、`subordinate_to` |
| C 图与策略 | `component_cycles`、`dependency_graph`、`include_policy`、`directory_layout`、`application` | `[packages.*]` / `[package_groups.*]` / `[release_units.*]` + `allow` |
| D 专项 | `naming`、`test_drivers`、`protocol_class`、`procedural_interface`、`transitive_include`、`dynamic_global_initialization` | `[conventions]`、`[test_drivers.*]`、`[protocols]`、`[procedural_interfaces.*]` |

`transitive_include` 与 `dynamic_global_initialization` 属于**有限检查**：证据不足时记覆盖缺口而不是判违规，看报告时要连同 `diagnostics` 一起读。

## 4. 组件表字段

```toml
[components.core]
headers = ["include/core.hpp", "include/detail.hpp"]
sources = ["src/core.cpp", "src/detail.cpp"]
own_headers = { "src/core.cpp" = "include/core.hpp", "src/detail.cpp" = "include/detail.hpp" }
private_patterns = ["detail_*", "*_Imp"]     # 组件私有实体（§2.7.3 额外下划线约定）
package = "abc"                              # 指向 [packages.abc]
subordinate_to = "parent"                    # 同包父组件，名字必须是 "parent_..."（§2.7.5）
allow = ["util", { unit = "io", components = ["io_reader"] }, { unit = "legacy", virtual = true }]
header_kinds = { "include/detail.hpp" = "fragment" }
```

- 每个组件至少一个头或源；一个文件只能归属一个组件；路径不能重复或落在 `exclude_dirs` 里。
- 单头组件自动把该头作为自身头；**多头组件且启用 `own_header_first` 必须填 `own_headers`**，且键/值都必须是本组件已登记、未被排除的源/头。
- `allow` 声明同层直接依赖：组件写同包组件，组内的包写同组包，独立包或包组写其他发布单元。普通字符串授予目标全部访问；内联表可用 `components` / `packages` 收窄，或 `virtual = true` 只声明图上的边而不授权。`allow = []` 表示"不允许任何直接依赖"；**省略表示未声明策略**，会报 `policy_undeclared`。
- `.h/.hh/.hpp/.hxx` 默认参与独立解析；`header_kinds` 可把某个头标成 `fragment`（片段头）。

## 5. 聚合层次（可选，但 C 阶段需要）

```toml
[packages.abc]
group = "abcg"                 # 属于包组
allow = ["abcg_util"]          # 同组内的包

[package_groups.abcg]
allow = []                     # 发布单元之间的直接依赖

[release_units.abcapp]
kind = "application"           # library | third_party | legacy | application
```

组件 `package` → `[packages.*]` → `group` → `[package_groups.*]`。独立包和包组都是发布单元；`release_units` 只给这些单元补 `kind`。`kind = "application"` 只能用于**独立包**（§2.13）。遗留和第三方单元默认不套用命名/布局约定。

## 6. 约定、提示与专项表

`[conventions]` 覆盖默认（书里的约定）：`pairing`（`off` / `same_root` / `strict`）、`directory`（`{package}`、`{group}`）、`entry_suffix`（默认 `.m.cpp`）、`enterprise_namespace`、`component_file = "{package}_{base}"`、`entity_pattern`、`macro_pattern`、`test_driver`、`subordinate_separator`、`infer_subordinates`、`private_extra_underscore`。可用 `[conventions.library]` / `.application` / `.legacy` / `.third_party` 按单元类别覆盖。

`include_layout` 可设 `angle_brackets`、`directories`、`order`、`alphabetical`、`duplicate`、`groups`（必须恰好列出 `package`、`group`、`external`、`standard` 各一次）、`standard_headers`、`standard_dirs`。`source_layout` 可分别开关 `using_outside_function`、`class_inline_definitions`、`qualified_free_definitions`、`declaration_order`。`include_guards` 可设 `pragma_once`（默认接受顶层 `#pragma once`）、`pattern = "INCLUDED_{STEM}"`、`external_guards`。`local_redeclaration.strict`、`test_drivers` 的 `count` / `suffix` / `directory` 同理。

```toml
[protocols]                    # 只对显式标记的类跑 protocol_class
geometry = ["geo::Shape"]

[procedural_interfaces.clayer] # C 过程接口层（§3.11.7）
components = { c_geo = "geometry" }
template_counterparts = ["geometry"]

[test_drivers.core_t]          # 驱动源不再登记为生产源
component = "core"
sources = ["src/core.t.cpp"]

[hints.unnecessary_includes]   # 提示不影响退出码与覆盖
enabled = true
```

`hints` 可选：`unnecessary_includes`、`header_coupling`、`multiple_public_classes`、`interface_differences`、`test_resources`、`reachability`。每项也支持 `components` 限定。

## 7. 验证配置

```sh
cpp-arch-check --config cpp-arch-check.toml ; echo $?
```

读报告（JSON）：

- `status`：`passed` / `violations` / `incomplete` / `error`（退出码 `0` / `1` / `2` / `2`）。`incomplete` 表示覆盖不全，即便 `findings` 为空也不能算通过。
- `checks.<rule>.complete`：为 `false` 说明该规则证据不全；先看 `diagnostics` 里对应 `rule` 的条目。
- `diagnostics`：`run_error`、`invalid_compile_entry`、`analysis_failed`、`clang_diagnostic`、`header_not_observed`、`source_not_analyzed`、`unattributed_include`、`policy_undeclared`、`dependency_unproven`、`unresolved_reference` 等，逐条消掉再扩大规则集。
- `compilation.entries` / `translation_units`：解析、排除、失败的条目数；条目复用是正常现象。
- 位置是绝对路径、行列从 1 开始、字节偏移从 0 开始；`compile_entries` 是原数据库数组 0 基下标。

## 8. 常见坑

1. 配置放在子目录却按项目根写相对路径 → 全部解析失败。
2. `output` 指到被检查的头/源，或与编译数据库、配置自身相同 → `OutputConflict`。
3. 头文件没在任何成功的翻译单元里被包含 → `header_not_observed`，`header_isolation` 等规则覆盖不全。
4. 把生成代码、第三方库登记成受管组件 → 命名/布局规则大规模误报；应 `exclude_dirs` 或标成 `third_party` / `legacy`。
5. 为了让检查通过而关掉规则或把文件排除 → 报告"干净"但没检查任何东西。缩小范围要写进交付说明。
6. 只看 `findings` 不看 `checks.*.complete` 与 `diagnostics` → 把覆盖缺口当成通过。

可复制模板：[`cpp-arch-check.toml.template`](cpp-arch-check.toml.template)。规则含义与修法见 [`findings.md`](findings.md)。
