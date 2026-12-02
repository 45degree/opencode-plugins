# cpp-arch-check

按《Large-Scale C++ Software Development, Volume I: Process and Architecture》检查 C++ 组件的物理依赖。Clang 读取真实编译选项，CLI 将违规、证据和覆盖情况写入 JSON。

## 安装与运行

推荐用 Pixi 运行。当前锁文件使用 Python 3.15 和 Clang 23.1.6，并提供匹配的 `python-clang`、`libclang` 和 Clang 内建头文件。

```sh
pixi run cpp-arch-check --config /path/to/cpp-arch-check.toml
```

### 平台 wheel

`pixi run wheel` 构建的是平台专用 wheel，内含该 Pixi 环境的 Python `clang` 绑定、`libclang` 和 Clang 内建头文件，目标机器不需要另装 LLVM：

```sh
pixi run wheel
# 使用与构建 wheel 相同的 Python 版本
python3.15 -m venv .venv
.venv/bin/python -m pip install dist/cpp_arch_check-0.3.1-*.whl
.venv/bin/cpp-arch-check --config /path/to/cpp-arch-check.toml
```

`pixi.toml` 声明支持 `linux-64`、`osx-64`、`osx-arm64` 和 `win-64`。

仓库按分支分工：**`cpp-architecture-tools` 只有本工具的源码**，`main` 只有 skill 文件与编译好的 wheel。`.github/workflows/cpp-architecture-wheels.yml` 只存在于 `cpp-architecture-tools`：**每次向该分支推送**都会在 linux-64、osx-arm64、win-64 三个平台各跑一次 `pixi run wheel` + 干净 venv 冒烟测试，随后 `publish` job **检出 `main`**，把三个 wheel 提交到 `main:skills/cpp-architecture/scripts/`。回写提交只碰 `skills/**`、带 `[skip ci]`，且 workflow 不在 `main`、push 分支过滤只匹配 tools，因此不会自激触发；若 `main` 有分支保护，需要给 `GITHUB_TOKEN` 放行。

本地调试可在本分支执行 `pixi run wheel`，再手动把 `dist/*.whl` 拷到 `main` 分支的 `skills/cpp-architecture/scripts/`。wheel 只在构建它的平台/架构上可用；`pixi run wheel` 已自动调用对应平台的 `auditwheel`、`delocate-wheel` 或 `delvewheel` 修复 native 依赖。skill 侧的 `scripts/install.py` 会按平台挑选 wheel 并装进 `scripts/.venv`（wheel 的 ABI 标签是 cp315，需 3.15 解释器）。开发环境仍可用 `LIBCLANG_FILE` 或 `CLANG_RESOURCE_DIR` 覆盖内置路径。设置 `CPP_ARCH_CHECK_PURE=1` 可以跳过 native 打包，生成纯 Python 开发 wheel，但它不具备自包含能力。

待检查项目仍需提供自己的编译数据库、系统或标准库头文件，以及用到的第三方和生成头文件。

将 [`examples/cpp-arch-check.toml`](examples/cpp-arch-check.toml) 复制到目标项目，按实际文件修改组件归属。相对路径以配置文件所在目录为基准。排除目录下的文件不参与规则判断，但如果编译需要它们，Clang 仍可读取。单头组件自动把该头作为自身头；启用自身头检查的多头组件需填写 `own_headers`。规则可用 `components = ["core"]` 限定范围；环检查仍查看完整组件图。

## 卷一规则清单

### 确定性检查

| 规则 | 判定 |
| --- | --- |
| `own_header_first` (§1.6.1) | 跳过 BOM、空白和注释后，源文件第一条实质内容须包含配置指定的自身头。头文件按实际路径比较。 |
| `external_definition_declared` (§1.6.2) | 用 Clang 的实体身份和源码顺序核对对外定义前的本组件头声明。任一归属头均可提供声明；配置的私有实体及源文件内部实现不适用。 |
| `cross_component_definition` (§1.6.3) | 在可关联的编译配置中，用受管头声明与同一实体的定义确认归属。只有实际观察到外部定义才可判违规。 |
| `local_redeclaration` (§1.11.1) | 根据本地 `extern`、函数原型和使用位置，判断使用发生前是否已看到匹配的提供方头声明。严格模式也检查身份和归属已确认但未使用的跨组件重声明。 |
| `header_isolation` (§2.6) | 用观察到的编译上下文验证普通头能否独立解析。诊断区分依赖客户端的包含顺序、依赖强制预包含和没有可用上下文。 |
| `include_guards` (§1.5、§2.6、§2.15) | 直接扫描普通头，检查内部 guard 的保护范围、宏名称和唯一性。可配置接受 `#pragma once`，或检查冗余的外部 guard。 |
| `component_cycles` (§2.2.24、§2.6) | 汇总编译数据库中各条目实际生效的头文件和源文件包含边，按强连通分量报告闭环。每条边注明对应的编译条目。 |
| `dependency_graph` (§1.10、§2.2.24、§2.8、§2.9、§2.16) | 分别输出允许依赖图和实际包含图，检查聚合环并计算层号。实际边可追溯到包含位置；声明边可追溯到 TOML。 |
| `include_policy` (§2.8、§2.9、§2.16) | 按实际包含跨越的边界检查直接访问权限。未声明的权限策略和显式禁止分别报告。 |
| `cross_component_friends` (§2.6) | 报告归属明确的跨组件友元。纯友元声明不算传递包含规则的实质使用，友元函数体内的引用仍照常检查。 |
| `component_boundaries` (§2.6、§2.7) | 检查对组件私有实体的直接访问和对从属组件的越权包含。通过公开别名访问和获准的父组件访问可以通过。 |
| `include_layout` (§1.5、§2.5、§2.6、§2.15) | 检查实际生效的 include 拼写、分组、组内顺序及对应头源重复包含。各编译上下文分别判断。 |
| `source_layout` (§2.4、§2.5、§2.6) | 从 AST 核对函数作用域外的 `using` 引入、类内函数定义和带限定名的自由函数定义。声明和定义的相对顺序以已配对、可解析的头源文件为准。 |
| `naming` (§2.2.23、§2.4、§2.10、§2.12、§2.15) | 按项目约定检查包、组件和文件的命名、头源配对、命名空间、实体及宏前缀和唯一性。 |
| `directory_layout` (§2.8) | 检查受管组件文件是否在所属包的配置目录中。 |
| `application` (§2.13) | 检查应用入口文件及 `main` 的位置，并报告其他发布单元对应用包的直接包含。 |
| `test_drivers` (§2.14) | 检查测试驱动的归属、数量、命名、位置及依赖范围。报告单独记录测试包含边。 |
| `protocol_class` (§1.7.5、§3.11.7) | 检查显式标记类的数据成员、纯虚函数、非内联虚析构和基类。析构定义须在本组件源文件中。 |
| `procedural_interface` (§3.11.7) | 验证显式声明的 C 过程接口映射、物理分离、同层包含及普通头在已观测到的 C 编译上下文中的解析。 |

规则需要在 `[checks.<规则名>]` 中启用。`[components.<组件名>]` 下的 `private_patterns` 接受实体名通配模式。普通头 `.h`、`.hh`、`.hpp`、`.hxx` 默认参与独立解析；片段仍参与其他相关规则。用 `header_kinds` 按头文件指定 `standalone` 或 `fragment`。

`[components.<组件名>]` 的 `subordinate_to` 声明同包父组件。子组件名使用父组件名加下划线作为前缀；父组件及其祖先可以直接包含子组件的头文件。

归属可以逐层声明：组件用 `package` 指向 `[packages.<包名>]`，包用 `group` 指向 `[package_groups.<包组名>]`。独立包和包组都是发布单元；可在 `[release_units.<发布单元名>]` 设置类型。未配置聚合归属时仍可使用原有组件检查。

`allow` 声明同级的直接依赖：组件写同包组件，组内的包写同组包，独立包或包组写其他发布单元。`allow = []` 表示没有允许的直接依赖；省略表示未声明策略。普通字符串授予目标单元访问权限；内联表可用 `components` 或 `packages` 收窄范围，也可用 `virtual = true` 只声明图上的边。

`include_guards` 默认接受顶层 `#pragma once`。可用 `pragma_once = false` 要求内部 guard，用 `pattern = "INCLUDED_{STEM}"` 按文件主名校验宏名，或用 `external_guards = true` 检查调用方的冗余保护。外部 guard 的目标无法从编译记录确认时，报告覆盖缺口。

`include_layout` 下的 `groups` 默认按 `package`、`group`、`external`、`standard` 排列；检查选项为 `angle_brackets`、`directories`、`order`、`alphabetical` 和 `duplicate`。`source_layout` 下可以分别启用或关闭 `using_outside_function`、`class_inline_definitions`、`qualified_free_definitions` 和 `declaration_order`。

标准头按 Clang 的系统头标记和标准头名称、路径约定判断，可用 `standard_headers`、`standard_dirs` 调整。未登记且不能归类的目标会产生覆盖诊断。

`[conventions]` 可设置头源配对、命名空间、名称和目录约定。`pairing = "strict"` 要求一个 `.h` 和至少一个同根名 `.cpp`，`directory` 接受 `{group}` 及 `{package}`，`entry_suffix` 默认是 `.m.cpp`。命名模板可覆盖默认关系：`component_file = "{package}_{base}"`、`entity_pattern = "{base}*"`、`macro_pattern = "{component_upper}*"`、`test_driver = "{component}.t.cpp"`；`infer_subordinates = true` 按 `subordinate_separator` 推断从属组件，`private_extra_underscore = true` 按 §2.7.3 的额外下划线识别私有实体。`[conventions.library]`、`[conventions.application]`、`[conventions.legacy]` 和 `[conventions.third_party]` 可按发布单元类别覆盖；遗留和第三方单元默认不套用命名与布局约定。

用 `[release_units.<单元名>]` 的 `kind = "application"` 标记独立应用包。用 `[procedural_interfaces.<层名>]` 的 `components` 内联表声明接口组件到 C++ 组件的映射；模板实例化对应的多个接口可把底层组件列入该表的 `template_counterparts`。

`[protocols]` 以组件名为键、类全限定名列表为值，例如 `geometry = ["geo::Shape"]`。启用 `protocol_class` 后才运行检查；未标记的普通抽象类不适用。

用 `[checks.local_redeclaration]` 的 `strict = true` 检查已确认但未使用的重声明。用 `[test_drivers.<驱动名>]` 的 `component` 和 `sources` 声明被测组件与驱动源文件；驱动源不再登记为生产源。`[checks.test_drivers]` 可设置 `count`、`suffix` 或 `directory`。

### 有限检查

| 规则 | 证据与覆盖边界 |
| --- | --- |
| `transitive_include` (§2.6) | 对 AST 能归属的使用和宏展开，报告使用位置、提供方及实际包含链。直接包含的派生类所公开继承的基类，以及足以满足使用的本地前置声明可豁免。未解析的 C++ 模板依赖名称记为覆盖缺口；不推导所有隐式实例化依赖。 |
| `dynamic_global_initialization` (§2.6) | 以 Clang 诊断和已解析的初始化表达式为证据，检查文件或命名空间作用域的对象及其适用的类静态成员。仅有退出时析构不足以判违规。诊断被屏蔽或证据不足时记覆盖缺口。 |

### 可选提示

每项可用 `[hints.<名称>]` 启用，也支持 `components` 限定范围。提示单独写入 `hints`，不改变规则覆盖、违规数或退出码。

| 提示 | 证据与局限 |
| --- | --- |
| `unnecessary_includes` (§2.6) | 受管直接包含在同文件未见已解析的使用。移除前仍须核对宏、条件分支和隐式依赖。 |
| `header_coupling` (§2.6) | 受管头直接包含另一组件的头。是否需要这条依赖由维护者判断。 |
| `multiple_public_classes` (§0.7、§2.4.9、§3.3.1) | 从已观测的受管头中识别多个顶层公开类；嵌套类和配置的私有实体不计入。 |
| `interface_differences` (§3.9.2) | 比较同一声明在已观测且互斥的编译配置中的类型或定义状态；不比较类布局。 |
| `test_resources` (§2.14.6) | 从已声明驱动中的路径式字符串或资源调用参数提示可能的依赖；不执行驱动。 |
| `reachability` (§2.6) | 按已观测的包含边计算可达组件数。该计数不衡量链接成本。 |

### 人工判断与范围

组件职责是否内聚、拆分与合并的取舍、接口是否适合复用，以及测试是否充分，仍需人工判断。工具不执行构建和测试。本版不检查链接期符号、对象文件或静态库依赖、链接期环与 ODR，也不计算书中 §3.7.4.1 的 CCD/NCCD。仓库的卷一书稿在 §3.12.11.2 中途截断，清单依据可核对的正文，尚未与 *Quick Reference* 附录交叉核对。

## 编译数据库与报告

编译数据库支持 Linux 上 Clang 或 GCC 驱动的 `arguments` 和符合 POSIX 引号规则的 `command`。分析使用编译条目的 `directory`，不启动编译命令。预编译头、C++ 模块、响应文件及编译器插件参数不受支持。

报告的 `checks` 记录每条规则的文件覆盖，`findings` 保存违规，`diagnostics` 记录编译或分析问题。`compilation.entries` 按原数据库条目统计解析、排除与错误；`translation_units` 保留按实际解析命令统计的口径。文件位置使用绝对路径、从 1 开始的行列和从 0 开始的字节偏移；`compile_entries` 是原数据库数组里从 0 开始的条目索引。同一位置的相同未解析引用诊断合并，保留所有相关索引。

- `0`：检查完成，无违规。
- `1`：检查完成，发现违规。
- `2`：配置错误、分析不完整或运行失败。有效输出路径下会尽量保存报告和已确认的违规。

## 起草文件归属

已有项目可以用 `cpp-arch-check --config cpp-arch-check.toml suggest-ownership` 从编译数据库起草组件归属。草稿写到标准输出，或用 `--output` 指定一个尚不存在的文件。可从只含 `version`、`compile_commands`、`output` 的 TOML 起步。若已有 CMake File API 回复，可用 `--cmake-api` 指定；编译数据库旁的回复也会被自动发现。

草稿保留现有配置并附加有依据的候选，歧义项列为待核对。将草稿保存在原配置旁，以保持相对路径基准；核对归属和启用的检查后再运行。允许依赖由维护者单独声明。

## 开发与构建

```sh
pixi install
pixi run cpp-arch-check --config /path/to/cpp-arch-check.toml
pixi run test
pixi run wheel
```

`pixi run cpp-arch-check` 使用开发环境中的可编辑安装。`pixi run wheel` 用 setuptools 构建平台 wheel，把 Python 绑定、`libclang` 和 Clang 内建头文件一起写入 `dist/`。
