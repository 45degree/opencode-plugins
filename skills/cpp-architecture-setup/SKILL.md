---
name: cpp-architecture-setup
description: >
  为 C++ 工程初始化 cpp-arch-check：获取检查器、从编译数据库起草组件/包归属、与用户对齐
  `allow` 策略、渐进启用规则，在 .cpp-architecture/ 下生成配置并消除诊断直到 setup 通过。
  触发（需用户手动调用）：初始化 C++ 物理架构检查、生成或修复 cpp-arch-check 配置。
  不用于：日常运行检查、修业务代码里的架构违规（用 cpp-architecture-check）。
disable-model-invocation: true
metadata:
  opencode/autoinvoke: false
---

# cpp-architecture-setup

本 skill 在 frontmatter 里关闭了模型自动调用（`disable-model-invocation: true`、`opencode/autoinvoke: false`），由用户手动触发；check 前置不满足时只提示用户运行本 skill，不要自动进入。

在 `<项目>/.cpp-architecture/` 产出一份**证据完整**的配置，让之后每次运行都不会把"没看到"报成"没问题"。

| 产物                  | 内容                                              | 进 git |
| --------------------- | ------------------------------------------------- | ------ |
| `cpp-arch-check.toml` | 检查配置                                          | 是     |
| `setup-notes.md`      | 归属与 `allow` 的对齐记录（确认了什么、依据哪节） | 是     |
| `report.json`         | setup 运行报告（诊断来源）                        | 否     |
| `bin/*.pyz`           | 检查器副本                                        | 否     |

## 1. 获取检查器

| 平台                | release 资产                                      |
| ------------------- | ------------------------------------------------- |
| macOS Apple Silicon | `cpp-arch-check-<版本>-macosx_11_0_arm64.pyz`     |
| Linux x86_64        | `cpp-arch-check-<版本>-manylinux_2_35_x86_64.pyz` |
| Windows x86_64      | `cpp-arch-check-<版本>-win_amd64.pyz`             |

```sh
mkdir -p .cpp-architecture/bin
gh release download preview -R 45degree/skills \
  --pattern 'cpp-arch-check-*-macosx_11_0_arm64.pyz' --dir .cpp-architecture/bin --clobber
printf 'bin/\nreport.json\n' > .cpp-architecture/.gitignore
python3 .cpp-architecture/bin/cpp-arch-check-*.pyz --version
```

按本机平台替换 `--pattern`；私有仓库要求 `gh` 已登录。后文 `<pyz>` 都指这个文件（Windows 用 `python` 调用）。

## 2. 编译数据库（硬前提）

| 构建方式      | 命令                                                     |
| ------------- | -------------------------------------------------------- |
| CMake         | `cmake -S . -B build -DCMAKE_EXPORT_COMPILE_COMMANDS=ON` |
| Make / 自定义 | `bear -- make -j`                                        |
| ninja         | `ninja -t compdb > compile_commands.json`                |

条目要覆盖**所有受管源文件**，`directory`/`-I` 正确，且不依赖 PCH、C++ modules、响应文件、编译器插件（工具不支持）。工具会自动向编译数据库里的编译器查询默认 include 路径（系统头），不需要设置 `CPLUS_INCLUDE_PATH` / `CPATH`。不要手写伪造条目——伪条目只会产出 `analysis_failed` / `clang_diagnostic`。

## 3. 起草归属

先写只有 `version` / `compile_commands` / `output` 的最小配置，再起草：

```sh
python3 <pyz> --config .cpp-architecture/cpp-arch-check.toml suggest-ownership \
  --output .cpp-architecture/cpp-arch-check.declared.toml
```

草稿里包含 `[components.*]` / `[packages.*]` 的无歧义提议、**Needs review 清单**（要用户决策的文件）、编译数据库统计。`allow` 从不推断，已有归属不覆盖。核对草稿后合并进 `cpp-arch-check.toml`，删除中间文件；草稿路径沿袭编译数据库的写法（可能为绝对路径），合并时统一改写为相对 `.cpp-architecture/` 的 `../...` 形式。

## 4. 与用户对齐（不能跳过）

把草稿整理成清单，逐项向用户确认并记录到 `setup-notes.md`：

1. **组件划分** — 每个组件是否"强内聚单一大类 + utility struct"？按职责切，不按目录切；多个公开类要能说出共置理由（友元、避免环、单一解、"大象身上的跳蚤"）。
2. **聚合归属** — 组件 → 包 → 包组 → 发布单元；包的 charter 是什么；哪些软件必须一起改（UOR）。
3. **`allow` 策略** — 每层声明允许的直接依赖（by decree）。工具不会推断，必须逐项问用户；省略会报 `policy_undeclared`。

## 5. 渐进启用

每一阶段跑干净（诊断清零）再进下一阶段：

| 阶段         | 启用                                                                                                                                   | 额外配置                                                                        |
| ------------ | -------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------- |
| A 基础卫生   | `own_header_first`、`include_guards`、`header_isolation`、`source_layout`、`include_layout`                                            | 多头组件填 `own_headers`；`include_layout` 判分组需要组件声明 `package`         |
| B 实体与边界 | `external_definition_declared`、`cross_component_definition`、`local_redeclaration`、`cross_component_friends`、`component_boundaries` | `private_patterns`、`subordinate_to`                                            |
| C 图与策略   | `component_cycles`、`dependency_graph`、`include_policy`、`directory_layout`、`application`                                            | `[packages.*]` / `[package_groups.*]` / `[release_units.*]` + `allow`           |
| D 专项       | `naming`、`test_drivers`、`protocol_class`、`procedural_interface`、`transitive_include`、`dynamic_global_initialization`              | `[conventions]`、`[test_drivers.*]`、`[protocols]`、`[procedural_interfaces.*]` |

某条规则对个别组件不适用时，用 `components` 只查相关组件，或 `except_components` 从默认集合里减去；不要为个别特例关掉整条规则。两者不可重叠、不能减到空。

## 6. 消诊断循环（本 skill 的主体）

```sh
python3 <pyz> --config .cpp-architecture/cpp-arch-check.toml ; echo $?
```

每轮三步：

1. 读 `report.json`：全部 `diagnostics` + `checks.*.complete == false` 的规则；
2. 按 [`references/diagnostics.md`](references/diagnostics.md) 定位原因与处置；归属、`allow`、排除范围这类决定先问用户；
3. 改配置或补编译数据库，重跑。诊断数必须单调下降；无法解释的新诊断说明处置方向错了。

**setup 成功标准**（同时满足）：

- `diagnostics` 为空，或只剩 `setup-notes.md` 里显式豁免的条目；
- 已启用规则的 `checks.*.complete` 全为 `true`；
- `status` ∈ {`passed`, `violations`} — `violations` 是代码问题，交给 `cpp-architecture-check`，不是 setup 失败。

## 7. 交接

在 `setup-notes.md` 写清：组件/包划分、`allow` 决策、排除范围与理由、当前 `status` 与 findings 数。告诉用户后续运行与修复用 `cpp-architecture-check`。

配置字段、聚合层次、约定与专项表的完整说明见 [`references/configuration.md`](references/configuration.md)，可复制骨架见 [`references/cpp-arch-check.toml.template`](references/cpp-arch-check.toml.template)。
