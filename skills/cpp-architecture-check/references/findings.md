# 报错归因与修复参考

`cpp-arch-check` 的每条 finding 带 `rule`、`sections`、`location`、`message`、`evidence`（数组；每项的 `compile_entries` 是编译数据库数组 0 基下标）。**先按 `rule` 查下表，再看 `evidence` 定位代码**；`sections` 只是规则分组标签，不要只看 `message` 就改代码。

修复优先级：先让 `status != 2`（`incomplete` / `error`）、消掉 `diagnostics`、把 `checks.<rule>.complete` 变成 `true`，再处理 `findings`。覆盖不全时的"零 findings"不是合规。

## 速查表

| rule                                    | 为什么会报                                         | 主要修法                                                  |
| --------------------------------------- | -------------------------------------------------- | --------------------------------------------------------- |
| `own_header_first`                      | 源文件第一条实质内容不是自身头，头无法被独立验证   | 自身 `#include` 提到最前，用 `<>`                         |
| `external_definition_declared`          | `.cpp` 导出了头里没声明的外部链接实体              | 头里补声明，或改成真正的局部实体                          |
| `cross_component_definition`            | 头里声明的实体定义在别的组件                       | 把定义搬回声明所属组件                                    |
| `local_redeclaration`                   | 用本地 `extern`/原型代替 `#include`                | 删本地声明，直接包含提供方头                              |
| `header_isolation`                      | 头不能独立解析（依赖包含顺序/强制预包含）          | 补齐头自身需要的声明，别靠 PCH                            |
| `include_guards`                        | guard 范围/宏名/唯一性不对                         | 内部 guard 覆盖全头，宏名可由组件名推导                   |
| `component_cycles`                      | 组件图强连通分量成环                               | 选 levelization 手法解环，别把 include 挪进 `.cpp` 装解环 |
| `dependency_graph`                      | 允许图/实际图有聚合环，层号异常                    | 修 `allow` 声明或修实际依赖方向                           |
| `include_policy`                        | 包含越界、策略未声明或显式禁止                     | 补 `allow`，或把依赖改成合法方向                          |
| `cross_component_friends`               | 跨组件友元                                         | 共置到同一组件，或改走公开接口                            |
| `component_boundaries`                  | 访问组件私有实体 / 越权包含从属组件                | 公开别名、父组件路径、或拆接口                            |
| `include_layout`                        | 尖括号、分组、组内顺序、重复包含                   | 按 `[checks.include_layout]` 约定排版                     |
| `source_layout`                         | 函数外 `using`、类内定义、限定名自由函数、声明顺序 | 按组件内布局约定重排                                      |
| `naming`                                | 包/组件/文件/命名空间/实体/宏命名与唯一性          | 改 `[conventions]` 或改名                                 |
| `directory_layout`                      | 组件文件不在所属包目录                             | 移动文件或改 `conventions.directory`                      |
| `application`                           | `main`/入口位置不对，应用包被外部依赖              | 共用逻辑下沉，入口独立                                    |
| `test_drivers`                          | 驱动归属/数量/命名/位置/依赖范围                   | `[test_drivers.*]` 声明，一组件一驱动                     |
| `protocol_class`                        | 标记的协议类含数据成员/非纯虚/内联虚析构/错误基类  | 按协议类规范重写                                          |
| `procedural_interface`                  | C 接口映射、物理分离、同层包含、C 上下文解析       | 声明映射并拆开接口组件                                    |
| `transitive_include`（有限）            | 依赖别的头间接包含来的功能                         | 直接包含提供方头                                          |
| `dynamic_global_initialization`（有限） | 文件/命名空间作用域对象运行时初始化                | 函数内静态或常量初始化                                    |

## 头文件与包含

**`own_header_first`** — 原因：只有让 `.cpp` 第一条实质内容包含自身头，才能在翻译时暴露头里的语法错误与 `.h`/`.cpp` 不一致，并永久消除包含顺序问题；第二个翻译单元（测试驱动）包含同一头还能在链接期抓出不该有的强外部符号。修：跳过 BOM/空白/注释后把自身头放第一行；用 `<>` 而非 `""`（部署更灵活）；多头组件在配置里填 `own_headers`，别删规则来"通过"。

**`header_isolation`** — 报告的诊断会区分三种情形：依赖客户端先包含了别的头、依赖 `-include`/强制预包含、以及根本没有可用编译上下文。修：头只放"保证自身独立编译所需"的 `#include` 或前置声明——五种正当理由是：Is-A 继承、Has-A 内嵌对象、inline 里实质使用、枚举值、typedef 到显式模板特化；其余一律前置声明。不要靠 PCH、编译选项或调用方顺序。

**`include_guards`** — 原因：包含图在同一翻译单元里汇合会重复定义；宏名可由组件名机械推导才能被自动工具校验。修：`#ifndef INCLUDED_<包>_<组件>` / `#define` / `#endif` 覆盖整个头，全仓唯一；默认接受顶层 `#pragma once`，可用 `pragma_once = false` 强制内部 guard、用 `pattern` 校验宏名。外部（冗余）guard 已废弃，开启 `external_guards` 只用于找调用方残留；目标无法确认时报覆盖缺口。

**`transitive_include`（有限）** — 原因：靠 A 头顺带包含 B 头是依赖实现细节；B 的实现一改，A 可能不再包含它，客户端就编译不过。修：谁实质使用谁直接包含提供方头。仅两种豁免：直接包含的派生类所**公有继承**的基类；以及足以满足该使用的本地前置声明。未解析的模板依赖名称记为覆盖缺口，工具不推导所有隐式实例化。

**`include_layout`** — 尖括号、include 里不写目录名、按 `package → group → external → standard` 分组、组内字母序、同一头不要在 `.h` 和 `.cpp` 里重复包含。每个编译上下文分别判定；配置 `groups` 时四个名字必须各出现一次。

## 实体与定义

**`external_definition_declared`** — 原因：从 `.o` 导出未公开的符号，一是可能和程序里别的符号撞，二是诱使客户端用本地声明走后门。修：在本组件头里补声明。真正只属于实现的放 unnamed namespace 或用带额外下划线的组件私有类名；配置的 `private_patterns` 与源文件内部实现不适用。

**`cross_component_definition`** — 原因：定义与"声明并文档化它的组件"分离，会造成与逻辑分解不一致的耦合；`extern template` 之类双绑定构造同理。修：把定义搬回声明所在组件。注意工具只在**实际观察到外部定义**时才判违规，配置里的猜测不算证据。

**`local_redeclaration`** — 原因：`extern int foo();` 绕过了 `#include`，接口变更不再触发重编译，把编译期错误推迟到链接期/运行期；而且这样物理依赖就无法从 `#include` 推出来。修：删除本地声明，包含提供方头。`strict = true` 还会检查"身份和归属已确认但没被使用"的跨组件重声明。

**`cross_component_friends`** — 原因：私有访问跨过物理聚合边界，破坏细粒度物理可替换性；高层对象对低层私有状态有可修改访问时，两者都无法独立测试。修：把需要友元的类（容器+迭代器、具体工厂+产品）共置到同一组件；否则把协作改成公开接口。纯友元声明不算传递包含规则的"实质使用"，但友元函数体内的引用照常检查。

**`component_boundaries`** — 直接访问组件私有实体，或越过父组件包含从属组件的头。修：改用公开别名 / 公开接口；父组件及其祖先包含子组件头是允许的，须在配置里用 `subordinate_to` 声明（子组件名 = 父组件名 + `_` 前缀，同包）。

**`source_layout`** — 函数作用域外不要 `using`；inline 函数不要定义在类体内，放头文件末尾的 INLINE 段，保证接口与实现分离；自由（运算符）函数要在**声明它们的包命名空间之外**定义；定义顺序与头里的声明顺序一致。可用 `[checks.source_layout]` 分别开关这四项。

## 图、策略与命名

**`component_cycles`** — 原因：两个组件若编译、链接或测试任一方都必然需要对方，就没有可独立验证的顺序，破坏层次可测试性。**别把 `#include` 从 `.h` 挪到 `.cpp` 假装解环**——耦合从编译期变成链接期，物理依赖仍在。修：选 levelization 手法，最常用的是 escalation：把互相转换/创建的功能上提到第三个 `*Util` 组件，让两边都独立；也可以是 demotion、opaque pointer、callback、factoring 等。详见 [`design-review.md`](design-review.md) 第 4 节。

**`dependency_graph`** — 分别输出"允许依赖图"（声明边来自 TOML）与"实际包含图"（边可追溯到包含位置），检查包/发布单元层面的聚合环并计算层号。修：声明边成环 → 改 `allow` 声明；实际边成环 → 改代码里的包含方向。层号异常说明某些组件处在过深的层次，按依赖形状一节复核。注意 `checks.<rule>.components` / `except_components` 只限定该规则报告哪些组件，环检查仍看完整图。

**`include_policy`** — 实际包含跨过了配置未授权或显式禁止的边界。报告区分"策略未声明"（`policy_undeclared`）与"显式禁止"。修：若依赖合理，在 `[components.*]` / `[packages.*]` / `[package_groups.*]` 补 `allow`——普通字符串授予整单元，内联表用 `components` / `packages` 收窄，`virtual = true` 只声明图上的边不授权；若依赖不合理，改代码或拆组件。**省略 `allow` 不等于"允许全部"**，`allow = []` 才是"不允许任何直接依赖"。

**`naming`** — 按项目约定检查包/组件/文件命名、头源配对、命名空间、实体与宏前缀、名字唯一性。原因：企业级唯一名让"从使用点就能定位文件"、便于重构与部署。修：改 `[conventions]`（默认即书中约定）或改名；`legacy` / `third_party` 单元默认不套用命名与布局约定，别为了过检查去改第三方代码。`pairing = "strict"` 要求一个 `.h` 加至少一个同根 `.cpp`。

**`directory_layout`** — 受管组件文件应位于所属包的配置目录。修：移动文件，或按实际目录结构改 `conventions.directory`（可含 `{package}` / `{group}`）。

**`application`** — 入口文件/`main` 位置不对，或有其他发布单元直接包含应用包。原因：应用是最上层、可变（malleable）软件，禁止被外部依赖，否则无法自由改动。修：把共用逻辑下沉成库组件；`main` 只放在入口文件（默认后缀 `.m.cpp`）；用 `[release_units.<独立包>].kind = "application"` 标记。

**`test_drivers`** — 原因：每个组件要有唯一、独立、物理上同目录的 standalone 驱动，且驱动的直接依赖不得超过被测组件；否则测试会反过来规定组件之间的依赖。修：在 `[test_drivers.<名>]` 里写 `component` 与 `sources`，驱动源**不要**再登记为生产源；一个组件一个驱动；`count` / `suffix` / `directory` 按项目约定配置。测试包含边单独记录，不进生产依赖图。

**`protocol_class`** — 只判定在 `[protocols]` 里显式标记的类。要求：无数据成员、纯虚函数、非内联虚析构（且析构定义在本组件 `.cpp`）、只继承其他协议类。修：按规范重写或取消标记。未标记的抽象类不适用此规则；标记是否恰当属于设计判断项（见 [`design-review.md`](design-review.md)）。

**`procedural_interface`** — 验证显式声明的 C 过程接口映射、物理分离、同层包含，以及普通头在已观测到的 **C 编译上下文**里能否解析。修：在 `[procedural_interfaces.<层>]` 的 `components` 里写 `C 接口组件 = C++ 组件`；接口组件之间不得互相包含；模板实例化对应多个接口时，把底层组件列入 `template_counterparts`。没有 C 编译条目的话这条规则的覆盖会不完整。

## 有限检查与提示

**`dynamic_global_initialization`（有限）** — 文件/命名空间作用域对象（含适用的类静态成员）在运行时初始化，是单例注册表那类缺陷的常客。修：改成常量初始化或函数内静态/延迟初始化。仅"退出时有析构"不足以判违规；Clang 诊断被屏蔽或证据不足时记覆盖缺口，别当成通过。

`hints.*` 单独写在报告的 `hints` 段，不改变违规数、覆盖或退出码。用途与限制：

| hint                      | 提示什么                                  | 动手前必须核对                   |
| ------------------------- | ----------------------------------------- | -------------------------------- |
| `unnecessary_includes`    | 受管直接包含在同文件未见已解析的使用      | 宏、条件编译分支、隐式依赖       |
| `header_coupling`         | 受管头直接包含另一组件头                  | 这条依赖是否真需要，由维护者判断 |
| `multiple_public_classes` | 一个头里多个顶层公开类                    | 是否满足四条共置理由             |
| `interface_differences`   | 同一声明在互斥编译配置里类型/定义状态不同 | 不比较类布局，跨配置 ABI 另查    |
| `test_resources`          | 驱动里的路径式字符串/资源调用参数         | 工具不执行驱动                   |
| `reachability`            | 可达组件数                                | 计数不衡量链接成本，别当 CCD 用  |

## diagnostics 与退出码

| 退出码 / status    | 含义                                          | 处置                                                       |
| ------------------ | --------------------------------------------- | ---------------------------------------------------------- |
| `0` / `passed`     | 覆盖完整、无违规                              | 仍需完成设计判断（[`design-review.md`](design-review.md)） |
| `1` / `violations` | 覆盖完整、发现违规                            | 按本文逐条修                                               |
| `2` / `incomplete` | 覆盖不完整（有 `checks.*.complete == false`） | 先消 diagnostics、补编译证据，零 findings 也不算通过       |
| `2` / `error`      | 配置错或运行失败                              | 先修配置/环境                                              |

| code                                                  | 通常原因                                                              | 处置                                                                             |
| ----------------------------------------------------- | --------------------------------------------------------------------- | -------------------------------------------------------------------------------- |
| `run_error`                                           | 配置/路径/依赖异常                                                    | 查 TOML 与 `compile_commands` 路径基准                                           |
| `invalid_compile_entry`                               | 编译数据库条目格式或路径不合法                                        | 重新导出编译数据库                                                               |
| `analysis_failed`                                     | Clang 未成功解析该翻译单元                                            | 补 `-I`、生成头、去掉不支持的 PCH/modules/响应文件参数                           |
| `clang_diagnostic`                                    | Clang 报出的编译问题                                                  | 让项目先能编译                                                                   |
| `header_not_observed` / `source_not_analyzed`         | 头没被任何成功翻译单元进入 / 源没有成功的编译命令                     | 补全编译数据库覆盖；这是覆盖缺口不是通过                                         |
| `unattributed_include`                                | 被包含的组件没声明 `package`，`include_layout` 无法判定它属于哪个分组 | 给组件补 `package` → `[packages.*]`，或关闭 `include_layout` 的 `order`/分组检查 |
| `policy_undeclared` / `dependency_unproven`           | `allow` 未声明 / 依赖关系证据不足                                     | 补声明或补编译上下文                                                             |
| `unresolved_reference` / `entity_unresolved`          | 引用/实体身份无法解析                                                 | 补头、补包含、确认归属                                                           |
| `source_unreadable` / `diagnostic_suppressed`         | 源读不到 / 诊断被屏蔽                                                 | 修文件权限或去掉屏蔽诊断的编译选项                                               |
| `external_guard_unresolved` / `guard_undef_ambiguous` | 外部 guard 目标无法确认 / `#undef` 使 guard 判定歧义                  | 关闭 `external_guards`，或清理冗余外部 guard                                     |

## 修复纪律

1. 每条 finding 都带 `evidence`，先回到 `compile_entries` 指的那条编译命令确认，再改代码。
2. 不为"让检查变绿"而删规则、把文件塞进 `exclude_dirs`、或把归属乱改；范围变化必须写进评审结论。
3. `transitive_include`、`dynamic_global_initialization`、`hints.*` 的缺口/提示要连同 `diagnostics` 一起读。
4. 修完后重跑，确认 `status` 下降、`checks.<rule>.complete == true`、且没有新增 diagnostics；规则含义之外的设计取舍转 [`design-review.md`](design-review.md)。
