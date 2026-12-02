---
name: cpp-architecture
description: >
  按 John Lakos《Large-Scale C++, Volume I: Process and Architecture》
  评审、修复 C++ 工程的物理架构：组件/包/包组边界、依赖层级与循环、头文件包含与隔离、
  include guard、命名与目录布局、测试驱动、协议类与 C 过程接口。
  触发：用户要求检查 C++ 代码库架构 / 组件依赖 / 循环依赖 / 头文件卫生 / 物理设计、
  重构拆包分层、按 Large-Scale C++（Lakos）规范做 code review、修 cpp-arch-check 报告。
  不用于：纯逻辑设计、代码风格、编译错误排查、性能调优本身。
---

# cpp-architecture

书的方法体系自下而上五层，评审定位、违规归因、修复叙述都按这个骨架：

1. **基础卫生** — 头源配对、自身头最前、include guard（§1.5、§1.6）
2. **组件设计** — 强内聚单一大类 + utility struct，私有实现、从属组件（§2.1–2.7）
3. **聚合归属** — 包 / 包组 / 发布单元、charter、UOR（§2.2.16–2.2.22、§2.13、§3.1、§3.3）
4. **依赖秩序** — 层与 `allow` 策略、环及九种解法（§1.10、§2.16、§3.5.1）
5. **复用质量与可测试性** — 接口充分性、protocol class、C 过程接口、insulation、测试驱动（§2.14、§3.2、§3.7、§3.9–3.11）

## 何时用 / 不用

- 用：新代码入库前的物理架构评审、循环依赖排查、拆包/分层重构前后对比、修复 `cpp-arch-check` 报告。
- 不用：没有编译数据库、只改单个函数逻辑、只想跑 clang-tidy/格式化。**没有真实编译证据时不要编造结论**。

## 文件

| 路径 | 何时读 |
| --- | --- |
| [`references/config-setup.md`](references/config-setup.md) | 第 2 步：为目标工程生成 TOML |
| [`references/cpp-arch-check.toml.template`](references/cpp-arch-check.toml.template) | 可复制的配置骨架 |
| [`references/findings.md`](references/findings.md) | 第 4 步：按 `rule` 查原因、修法、书章节、diagnostics |
| [`references/manual-review.md`](references/manual-review.md) | 第 5 步：设计判断项的完整判据与九种 levelization 手法 |
| `scripts/*.pyz` | 第 3 步：按文件名里的平台标签选本机的一个运行 |

## 工作流

### 1. 拿到编译数据库

CMake：`cmake -S . -B build -DCMAKE_EXPORT_COMPILE_COMMANDS=ON`；Make：`bear -- make -j`。
条目必须覆盖所有受管源文件、`directory`/`-I` 正确、不依赖 PCH / C++ modules / 响应文件 / 编译器插件。
不要手写伪造 `compile_commands.json`。

### 2. 生成配置

把配置放在项目根（相对路径以配置文件所在目录为基准）。按 [`config-setup.md`](references/config-setup.md)：
先用 `suggest-ownership` 起草归属（只补无歧义项），再核对组件职责与 `allow`，然后**渐进启用规则**（基础卫生 → 实体边界 → 图与策略 → 专项）。

```sh
python3 <pyz> --config cpp-arch-check.toml suggest-ownership --output cpp-arch-check.draft.toml
```

### 3. 运行并读报告

```sh
python3 <pyz> --config cpp-arch-check.toml ; echo $?
```

`<pyz>` = `scripts/` 下按文件名平台标签（`macosx`/`manylinux`/`win_amd64`）选中的那个；Windows 用 `python` 代替 `python3` 调用。

| 码 | status | 含义 |
| --- | --- | --- |
| 0 | `passed` | 全部规则覆盖完整、无违规 |
| 1 | `violations` | 覆盖完整、有违规 |
| 2 | `incomplete` / `error` | 覆盖不完整（或配置错/运行失败），即便零 findings 也不算通过 |

报告里按顺序看：`status` → `diagnostics` → `checks.<rule>.complete` → `findings` → `hints`。
**`complete == false` 或 diagnostics 非空时，"零 findings" 不是合规**，先把证据补全（`analysis_failed`、`header_not_observed`、`policy_undeclared` 等在 `findings.md` 有处置表）。
每条 finding 的 `evidence.compile_entries` 是编译数据库 0 基下标，修之前先回到那条命令确认。

### 4. 修脚本查出的错

按 finding 的 `rule` 字段查 [`references/findings.md`](references/findings.md)（原因 + 修法 + 书章节），不要凭 `message` 猜。规则分组：

| 组 | rules |
| --- | --- |
| 组件四属性与头文件卫生 | `own_header_first` `external_definition_declared` `cross_component_definition` `local_redeclaration` `header_isolation` `include_guards` |
| 包含、布局与实体边界 | `transitive_include` `include_layout` `source_layout` `cross_component_friends` `component_boundaries` `dynamic_global_initialization` |
| 依赖图与访问策略 | `component_cycles` `dependency_graph` `include_policy` |
| 命名、组织、专项 | `naming` `directory_layout` `application` `test_drivers` `protocol_class` `procedural_interface` |

`transitive_include` / `dynamic_global_initialization` 是**有限检查**，`hints.*`（`unnecessary_includes`、`header_coupling`、`multiple_public_classes`、`interface_differences`、`test_resources`、`reachability`）不改变退出码，都要连同 diagnostics 读。
修完重跑：确认违规下降、`complete` 变 true、未新增 diagnostics。

### 5. 设计判断（工具覆盖之外）

以下每一项都要给出**结论 + 理由 + 书章节**，不能以"工具通过"结案。完整判据见 [`manual-review.md`](references/manual-review.md)。

**A. 组件边界与职责** — 组件是否只有一个主要公开类 / 一个 `utility struct`？多个公开类是否满足 §3.3.1 四条共置理由之一（友元、避免环、单一解、"大象身上的跳蚤"）？"因为它小"不算理由。原始功能留在值类型组件，非原始功能（额外类型、业务规则、重量级依赖）升级到 `*Util`（§3.2.7、§3.5.2）。私有细节是做成组件私有类（§2.7.3）、从属组件（§2.7.5），还是公开复用？有没有用私有头 / 跨组件 `friend` / `protected` 偷渡实现（§2.6、§2.14.3）？

**B. 聚合层次与包结构** — 物理聚合是不是只有 2–3 层且平衡（§2.2.16–§2.2.22）？包有没有写清 charter（§3.1.7.1）？必须一起改的软件是否在同一 UOR（§3.3.2/§3.3.6）、应用包是否被外部发布单元依赖（§2.13）？`allow` 是"by decree"的元数据，声明本身的正确性工具无法判定，不得臆造，须向用户确认（§2.16）。

**C. 层次化可测试性** — 是否存在一个顺序，让每个物理实体都能只依赖"已充分验证过的实体"被独立验证（§2.14.3）？`test_drivers` 只查驱动的数量/命名/位置/依赖范围，**不查测试质量**：一个组件一个 standalone 驱动、与组件同目录、复杂度上限是"一个驱动能测透"；驱动不能偷偷依赖同包兄弟组件或外部环境（§2.14.4–§2.14.7）。构建与测试不在工具覆盖内，须实际运行验证。

**D. 依赖形状与技术选择** — 环检查只说"有环"，选哪种手法解开是设计决策。§3.5.1 的九种 levelization：escalation、demotion、opaque pointers、dumb data、redundancy、callbacks、manager class、factoring、escalating encapsulation。最常用 escalation：把互依功能上提到第三个 `*Util`，让两边独立（§2.6 图 2-48、§3.5.2）。把 `#include` 从 `.h` 挪到 `.cpp` **不解环**，只是把编译期耦合变成链接期耦合。另需判断：架构是分层还是横向、是否所有东西都依赖某个重量级底座（§3.7）、是否押注单一技术（§3.8.2）、是否为了 mock 硬塞 protocol（§3.7.6）、是否该用 insulation 去掉不必要的编译期依赖（§3.10–§3.11）。分解过细会让使用者找不到功能，这条只能权衡（§3.5.2）。

**E. 接口是否适合复用** — 接口有没有泄漏实现细节（分配器、序列化格式、平台类型，§3.2.5/§3.9）；`protocol_class` 只判定显式标记的类，标记本身是否恰当须向维护者确认；`hints.interface_differences` 不比较类布局，跨配置 ABI 另查；遗留/第三方是否按 §2.12 隔离。

**F. 明确不在工具覆盖内** — 链接期符号、对象文件与静态库依赖、链接期环与 ODR（§1.2、§1.8、§3.4）；CCD/NCCD（§3.7.4.1）；编译数据库之外的源文件与条件编译分支；实际构建与测试。这些要单独安排验证。

评审输出至少包含：工具结论（status / findings 数 / `checks.*.complete` / diagnostics 数）、A–F 每项结论、不在覆盖内且需另验的项目。模板见 `manual-review.md` 末尾。

## 反模式

- 为让检查变绿而关规则、把文件塞进 `exclude_dirs`、乱改归属或删掉规则表。范围变化必须写进结论。
- 把 `complete == false` 的"零 findings"当成合规；把 hints 当违规；把有限检查的覆盖缺口当通过。
- 用 `#include` 位置搬家来"解"循环依赖；为了 mock 引入协议类；拿 `reachability` 计数当 CCD。
- 在配置里替维护者臆造 `allow` 策略——`suggest-ownership` 不会推断允许依赖，这一步必须向用户询问后填写。
