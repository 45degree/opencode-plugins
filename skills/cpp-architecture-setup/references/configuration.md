# 配置字段与书概念的对应

相对路径以配置文件所在目录 `.cpp-architecture/` 为基准。

## 分阶段启用规则

| 阶段         | 启用规则                                                                                                                               | 配套声明                                                                               |
| ------------ | -------------------------------------------------------------------------------------------------------------------------------------- | -------------------------------------------------------------------------------------- |
| A 基础卫生   | `own_header_first`、`include_guards`、`header_isolation`、`source_layout`、`include_layout`                                            | 多头组件填 `own_headers`；按包判定 include 分组需声明 `package`                        |
| B 实体与边界 | `external_definition_declared`、`cross_component_definition`、`local_redeclaration`、`cross_component_friends`、`component_boundaries` | 按需填 `private_patterns`、`subordinate_to`                                            |
| C 图与策略   | `component_cycles`、`dependency_graph`、`include_policy`、`directory_layout`、`application`                                            | 包、包组、发布单元及相应层级的 `allow`                                                 |
| D 专项       | `naming`、`test_drivers`、`protocol_class`、`procedural_interface`、`transitive_include`、`dynamic_global_initialization`              | 按需填 `[conventions]`、`[test_drivers.*]`、`[protocols]`、`[procedural_interfaces.*]` |

## 配置 ↔ 书概念

| TOML                                       | 书里的东西                                      |
| ------------------------------------------ | ----------------------------------------------- |
| `[components.*]`                           | 物理设计的原子：强内聚单一大类 + utility struct |
| `private_patterns`、`header_kinds`         | 组件私有实体、片段头                            |
| `subordinate_to`                           | 从属组件（同包父组件，名字前缀 `parent_`）      |
| `[packages.*]`                             | 包：有 charter 的可测试聚合                     |
| `[package_groups.*]`                       | 包组：多个包一起发布                            |
| `[release_units.*]`                        | 发布单元及其类别                                |
| `allow`                                    | 层与访问策略（by decree）                       |
| `[conventions]`                            | 命名、头源配对、目录布局                        |
| `[test_drivers.*]`                         | 测试驱动的归属与依赖范围                        |
| `[protocols]`、`[procedural_interfaces.*]` | 协议类、C 过程接口                              |

## 启用规则的配置示例

```toml
version = 1
compile_commands = "../build/compile_commands.json"
output = "report.json"
exclude_dirs = ["../vendor", "../build/generated"]

[components.core]
headers = ["../include/core.hpp"]
sources = ["../src/core.cpp"]

[checks.own_header_first]
enabled = true
```

- `version` 必须为 `1`；`compile_commands`、`output` 必填，不能与配置自身或任何受管输入相同。
- `exclude_dirs` 下的文件不参与规则判断，但 Clang 若编译需要仍会读取。
- `[checks.X]` 出现即启用（`enabled = true` 是默认）；至少一条规则、至少一个组件。
- 选择范围：`components = ["core", "util"]` 只查列出的组件；`except_components = ["vendor"]` 从默认的全部组件里减去。两者不能重叠（`must not overlap`），都必须引用已声明的组件（`must select known components`），减到空同样报错（`selects no component`）。`[hints.*]` 也接受这两个键。范围只决定该规则报告哪些组件，环检查仍看完整组件图。

## 组件表字段

```toml
[components.core]
headers = ["include/core.hpp", "include/detail.hpp"]
sources = ["src/core.cpp", "src/detail.cpp"]
own_headers = { "src/core.cpp" = "include/core.hpp", "src/detail.cpp" = "include/detail.hpp" }
private_patterns = ["detail_*", "*_Imp"]     # 额外下划线私有约定
package = "abc"                              # 指向 [packages.abc]
subordinate_to = "parent"                    # 同包父组件
allow = ["util", { unit = "io", components = ["io_reader"] }, { unit = "legacy", virtual = true }]
header_kinds = { "include/detail.hpp" = "fragment" }
```

- 每个组件至少一个头或源；一个文件只能归属一个组件；路径不能重复或落在 `exclude_dirs` 里。
- 单头组件自动把该头作为自身头；**多头组件且启用 `own_header_first` 必须填 `own_headers`**，键值都必须是本组件已登记、未被排除的源/头。
- `allow` 声明同层直接依赖：组件写同包组件，组内包写同组包，独立包或包组写其他发布单元。字符串授予全部访问；内联表用 `components` / `packages` 收窄，`virtual = true` 只声明图上的边。`allow = []` 明确禁止直接依赖。省略表示未声明策略；组件层可省略，`include_policy` 在跨包或发布单元的包含缺少所需策略时报告 `policy_undeclared`。
- `.h/.hh/.hpp/.hxx` 默认独立解析；`header_kinds` 可把某个头标成 `fragment`。

## 聚合层次

```toml
[packages.abc]
group = "abcg"
allow = ["abcg_util"]          # 同组内的包

[package_groups.abcg]
allow = []                     # 发布单元之间的直接依赖

[release_units.abcapp]
kind = "application"           # library | third_party | legacy | application
```

组件 `package` → `[packages.*]` → `group` → `[package_groups.*]`。独立包和包组都是发布单元；`release_units` 只补 `kind`。`kind = "application"` 只能用于独立包。遗留与第三方单元默认不套用命名/布局约定。

## 约定、提示与专项表

`[conventions]` 覆盖默认约定：`pairing`（`off` / `same_root` / `strict`）、`directory`（`{package}`、`{group}`）、`entry_suffix`（默认 `.m.cpp`）、`enterprise_namespace`、`component_file = "{package}_{base}"`、`entity_pattern`、`macro_pattern`、`test_driver`、`subordinate_separator`、`infer_subordinates`、`private_extra_underscore`。可用 `[conventions.library]` / `.application` / `.legacy` / `.third_party` 按单元类别覆盖。

`include_layout`：`angle_brackets`、`directories`、`order`、`alphabetical`、`duplicate`、`groups`（必须恰好列出 `package`、`group`、`external`、`standard` 各一次）、`standard_headers`、`standard_dirs`。`source_layout`：`using_outside_function`、`class_inline_definitions`、`qualified_free_definitions`、`declaration_order`。`include_guards`：`pragma_once`（默认接受顶层 `#pragma once`）、`pattern = "INCLUDED_{STEM}"`、`external_guards`。`local_redeclaration.strict`；`test_drivers` 的 `count` / `suffix` / `directory`。

```toml
[protocols]                    # protocol_class 只跑显式标记的类
geometry = ["geo::Shape"]

[procedural_interfaces.clayer] # C 过程接口层
components = { c_geo = "geometry" }
template_counterparts = ["geometry"]

[test_drivers.core_t]          # 驱动源不再登记为生产源
component = "core"
sources = ["src/core.t.cpp"]

[hints.unnecessary_includes]   # 提示不影响退出码与覆盖
enabled = true
```

`hints`：`unnecessary_includes`、`header_coupling`、`multiple_public_classes`、`interface_differences`、`test_resources`、`reachability`，都支持 `components` 限定。

## 配置类常见坑

1. 配置放在 `.cpp-architecture/` 却按项目根写相对路径 → 全部解析失败。所有路径相对 `.cpp-architecture/`（`../src/...`）。
2. `output` 指到受管头/源，或与编译数据库、配置自身相同 → `OutputConflict`。
3. 把生成代码、第三方库登记成受管组件 → 命名/布局规则大规模误报；应 `exclude_dirs` 或标成 `third_party` / `legacy`。
4. 为了让检查通过而关规则或把文件排除 → 报告"干净"但没检查任何东西；缩小范围要写进 `setup-notes.md`。
5. 只看 `findings` 不看 `checks.*.complete` 与 `diagnostics` → 把覆盖缺口当成通过。
6. 旧版 pyz 不认识 `except_components`（报未知键）→ 先更新 release 的 pyz；同时确认该构建支持编译器默认 include 路径探测。
