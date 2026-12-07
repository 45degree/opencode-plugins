---
name: cpp-architecture-setup
description: 初始化或修复 C++ 工程的 cpp-arch-check 配置，验证已启用规则的覆盖是否完整。
disable-model-invocation: true
metadata:
  opencode/autoinvoke: false
---

# cpp-architecture-setup

## 1. 核对输入

找不到 `compile_commands.json` 就直接报错停止，让用户提供正确导出的文件。

从项目根目录运行下文命令。`<pyz>` 填 `.cpp-architecture/bin/` 中检查器的实际路径，Windows 用 `python`；缺少本机版本或有多个副本时，见[下载与选择检查器](references/install.md)。运行 `python3 "<pyz>" --version`，确认能输出版本。

在 `.cpp-architecture/.gitignore` 中补齐 `bin/`、`report.json` 和 `.cache/`，保留已有条目。分析缓存落在 `.cpp-architecture/.cache/cpp-architecture-checker/`，可随时删除；怀疑结果陈旧（文件大小和 mtime 都没变的改动）时删掉它或用 `--no-cache`。

**完成标准**：编译数据库存在，版本命令有输出，`.gitignore` 已补齐。

## 2. 起草归属

修复时沿用现有配置；新建 `.cpp-architecture/cpp-arch-check.toml` 时只写三项，把 `compile_commands` 换成实际路径。相对路径以配置文件所在目录为基准。

```toml
version = 1
compile_commands = "../build/compile_commands.json"
output = "report.json"
```

现有配置的组件已覆盖全部受管文件，就直接进入第 3 步。需要起草时，在配置旁选一个尚不存在的草稿文件：

```sh
python3 "<pyz>" --config .cpp-architecture/cpp-arch-check.toml suggest-ownership --output .cpp-architecture/cpp-arch-check.declared.toml
```

核对草稿中的编译条目统计、`[components.*]` / `[packages.*]` 提议和每条 `Needs review`。解析失败的条目先补编译证据，再重新起草。

**完成标准**：每个受管文件都有归属提议或已列入 `Needs review`。

## 3. 确认归属与直接依赖

逐项向用户确认下列决定。已有决定可引用 `.cpp-architecture/setup-notes.md`；集中询问新增、变更和待定项。

1. **组件**：按职责确定每个受管文件的归属，核对主要公开类与配套的 utility struct。多个公开类共置时，写明理由（友元、避免环、单一解或“大象身上的跳蚤”）。范围外的文件逐项注明原因。
2. **聚合**：每个组件归哪个包？包的职责（charter）是什么？哪些包组成包组，哪些独立发布？必须一起改的软件属于哪个发布单元（UOR）？
3. **`allow`**：逐层确认组件、组内包、发布单元允许的直接依赖。观察到的 `#include` 只作提问依据。只有用户明确不允许任何直接依赖时才写 `allow = []`。

把决定和依据记入 `setup-notes.md`。合并草稿时只取已确认的变更（草稿开头已包含原配置）；项目内路径写成相对配置目录的形式，如 `../src/core.cpp`；合并后删除本次生成的草稿。

**完成标准**：每个待定文件都有归属或已确认的排除理由；每层 `allow` 都经用户确认（可确认省略）。

## 4. 分阶段验收

初始化时按[阶段规则表](references/configuration.md#分阶段启用规则)从 A 到 D 累加规则；修复时先验收当前已启用的规则。填写专项字段时查[配置模板](references/cpp-arch-check.toml.template)。个别组件不适用时，记录用户确认的组件和理由，用 `components` 或 `except_components` 限定该规则。

每启用一组规则，或修复已有配置后，运行：

```sh
python3 "<pyz>" --config .cpp-architecture/cpp-arch-check.toml
```

读取 `output` 指向的本轮报告：

- **没有新报告**：按标准错误修复配置、路径或运行环境，重跑当前阶段。
- **`diagnostics` 非空或 `checks` 有 `complete == false`**：按[诊断处置表](references/diagnostics.md)核对每条诊断和未完成的规则。修配置或补编译证据后重跑同一阶段，用 `code` 和位置核实目标诊断是否消失，并查明新增诊断的原因。归属、`allow` 或排除范围有变动时，先回第 3 步确认。
- **只剩 `findings`**：setup 不修代码违规；覆盖完整即可进入下一阶段。

**阶段通过**须同时满足三项：

- `diagnostics` 为空；
- 截至本阶段应启用的每条规则都出现在 `checks` 中，组件范围与 `setup-notes.md` 一致，且 `complete == true`；
- `status` 为 `passed`（退出码 0）或 `violations`（退出码 1）。

通过后再启用下一阶段。用户决定暂缓的诊断，在 `setup-notes.md` 中记为未通过，配置不算就绪。

最后一阶段通过即配置就绪：把本轮 `status` 和 `findings` 数补入 `setup-notes.md`，将 `cpp-arch-check.toml` 和 `setup-notes.md` 纳入版本管理，后续评审与代码违规修复交给 `cpp-architecture-check`。
