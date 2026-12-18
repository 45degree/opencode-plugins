# Typst 技术文档流水线调研

- 调研日期：2026-12-18
- 范围：Typst 版本与长文档能力、模板生态、复杂图表方案、Markdown + Mermaid 导出路径、原型依赖清单
- 方法：查阅 Typst 官方文档与 changelog、GitHub release、Typst Universe 包索引（`https://packages.typst.org/preview/index.json`，2026-12-18 抓取）、npm registry、Pandoc/Quarto/Mermaid 官方文档与仓库源码
- 限制：本机未安装 `typst`，本次未实际编译 PDF、模板或 Mermaid 示例；下文把已核实事实与建议分开标注

## 结论速览

- Typst 当前稳定版为 **0.15.1**（2026-07-17），PDF 导出与长文档基础能力成熟：目录、编号、交叉引用、脚注、代码高亮、表格、中文语言与字体回退都已内置；PDF/A 与 PDF/UA-1 可选用。
- Typst 的 **HTML 导出仍是实验特性**，需要 `--features html`，不输出 CSS，官方明确不建议用于生产。
- Typst 官方模板很少针对通用技术长文；Universe 社区模板中，`ilm:3.1.0`、`bookly:5.3.2`、`unequivocal-ams:0.1.2` 可作版式基线，`maxipst:0.1.0` 可作中文报告样式参考。v1 更稳妥的路线是维护一个仓库内薄模板，按需引入包。
- 复杂图表：数据图优先看 **Lilaq**（MIT）；节点/箭头/架构图优先看 **Fletcher**（MIT，但依赖 LGPL 的 CeTZ）；CeTZ 与 cetz-plot 能力最强但都是 **LGPL-3.0-or-later**；Typst 原生绘图适合小型标注图。
- Markdown 源可以经过 Typst 导出 PDF：**Pandoc**（`-t typst` 或 `--pdf-engine=typst`）和 **Quarto**（`format: typst`）都提供成熟入口。Mermaid 需要先渲染为图片；**Mermaid 生成的 SVG 含 `foreignObject`，直接放入 Typst 可能丢文字**，原型应优先验证 Mermaid PDF 或 PNG 嵌入，或走 PDF 转 SVG。
- Markdown 的 HTML 输出由 Pandoc/Quarto 负责，和 Typst 原生 HTML 实验链路分开维护。

---

## 1. 版本、长文档能力与导出状态

### 1.1 当前稳定版本

- 最新稳定版是 **Typst 0.15.1**，发布于 2026-07-17；GitHub Releases 页面标记为 Latest。上一版本 0.15.0 发布于 2026-06-15（[v0.15.1 release](https://github.com/typst/typst/releases/tag/v0.15.1)、[0.15.0 changelog](https://typst.app/docs/changelog/0.15.0/)）。
- 0.15 系列主要变化：可变字体、HTML 导出的 MathML 公式、实验性 bundle 多文件导出、多参考文献列表、一次目标多个 PDF 标准、`divider` 元素、`path` 类型、`typst eval` 取代 `typst query`；0.15.0 还修复了正文两端对齐时 CJK 与拉丁字符间距不均的问题（[0.15.0 changelog](https://typst.app/docs/changelog/0.15.0/)）。
- 0.14 系列已重写 PDF 导出，默认生成带标签的可访问 PDF，并支持 PDF/UA-1 与全部 PDF/A 标准（[v0.14.0 release](https://github.com/typst/typst/releases/tag/v0.14.0)）。

### 1.2 长文档排版能力（已核实）

| 能力 | 现状与依据 |
| --- | --- |
| 目录 | `outline()` 默认列出标题；`target` 可改为图表等元素，支持 `depth`、`indent` 与 `outline.entry` 自定义；有语言本地化标题（[Outline 文档](https://typst.app/docs/reference/model/outline/)） |
| 标题与编号 | `heading(numbering: "1.")` 自动编号；`numbering` 支持 `1`、`a`、`I`、`一`、`壹`、`①` 等计数符号和自定义函数；标题可设置 `outlined: false` 不进目录（[Heading 文档](https://typst.app/docs/reference/model/heading/)、[Numbering 文档](https://typst.app/docs/reference/model/numbering/)） |
| 交叉引用 | `<label>` 标签加 `@label` 或 `#ref(<label>)`；普通引用生成局部化的“Section 1”等文本，`form: "page"` 生成页码引用；标题、图表、公式、脚注可引用，也支持参考文献引用（[Reference 文档](https://typst.app/docs/reference/model/ref/)） |
| 脚注 | `#footnote[...]` 自动编号并跨页排版；标签脚注可多次引用；可在页眉重置计数器做每页重新编号；`footnote.entry` 可定制分隔线和条目样式（[Footnote 文档](https://typst.app/docs/reference/model/footnote/)） |
| 代码块 | 三反引号加语言标签触发内置语法高亮；`raw.line` 可用 show rule 增加行号；`codly`、`zebraw` 提供行号、主题、标注、diff 等增强（[Raw 文档](https://typst.app/docs/reference/text/raw/)、[Codly](https://github.com/Dherse/codly)、[Zebraw](https://github.com/hongjr03/typst-zebraw)） |
| 表格 | 内置 `table` 支持列宽、单元格 inset/stroke/fill、`table.header`、`table.footer`、合并单元格；`tablex` 作者已建议大多数场景直接用内置表格，多数能力在 Typst 0.11 合入（[Table 文档](https://typst.app/docs/reference/model/table/)、[tablex README](https://github.com/PgBiel/typst-tablex)） |
| 数学与参考文献 | 内置数学排版；支持 Hayagriva/BibLaTeX 与 CSL；0.15 支持同一文档多个 bibliography；HTML 导出支持 MathML（[0.15.0 changelog](https://typst.app/docs/changelog/0.15.0/)） |
| 中文排版 | `#set text(lang: "zh", region: "cn")` 控制语言和地区；`cjk-latin-spacing: auto` 默认在中西文之间加间距；字体列表可用 `(name: "...", covers: "latin-in-cjk")` 配合 `"Noto Serif CJK SC"` 混排（[Text 文档](https://typst.app/docs/reference/text/text/)、[Noto CJK 仓库](https://github.com/notofonts/noto-cjk)） |
| 可访问 PDF | 默认生成 Tagged PDF；支持 PDF/UA-1、PDF/A-1b 到 PDF/A-4e；PDF 1.4 到 2.0 可指定（[PDF 文档](https://typst.app/docs/reference/pdf/)） |

中文排版注意事项（已核实或社区一手材料）：

- Typst CLI 内嵌字体只有 Libertinus Serif、New Computer Modern、New Computer Modern Math、DejaVu Sans Mono，不含中文字体；需要用 `--font-path` 或 `TYPST_FONT_PATHS` 添加 Noto CJK 等字体，`typst fonts` 可检查发现结果（[Text 文档](https://typst.app/docs/reference/text/text/)）。Noto CJK 使用 SIL OFL 1.1（[Noto CJK 许可证](https://github.com/notofonts/noto-cjk/blob/main/Sans/LICENSE)）。
- Typst 0.15 修复了正文两端对齐时 CJK-Latin 间距不均的问题（[0.15.0 changelog](https://typst.app/docs/changelog/0.15.0/)）。
- 源文件里中文换行可能被当成空格；社区包 `cjk-unbreak:0.2.3`（MIT）用 show rule 去掉 CJK 之间的换行空格（[cjk-unbreak](https://typst.app/universe/package/cjk-unbreak)）。
- 中文排版仍有已知差距；中文社区维护的 `clreq-gap for typst` 针对 Typst 0.15.1 列出了文本布局与参考文献的缺口，选型时应按目标文体重跑样例（[clreq-gap](https://typst-doc-cn.github.io/clreq/)）。

### 1.3 PDF 与 HTML 导出

- **PDF**：默认导出格式。默认 PDF 1.7，可用 `--pdf-standard` 指定 PDF/A、PDF/UA-1 等；默认写入标签，可用 `--no-pdf-tags` 关闭（[PDF 文档](https://typst.app/docs/reference/pdf/)）。0.14 起支持将 PDF 作为图像嵌入（[v0.14.0 release](https://github.com/typst/typst/releases/tag/v0.14.0)）。
- **HTML**：官方文档写明处于活跃开发中，功能很不完整，仅作为实验特性在 feature flag 后提供；CLI 需 `--features html` 或 `TYPST_FEATURES=html`；当前输出单个独立 HTML 文件，**不输出 CSS**，只生成语义化标记，不能把现有 Typst 文档直接视为高质量网页；官方明确写着不要用于生产（[HTML 文档](https://typst.app/docs/reference/html/)）。0.15 新增实验性 bundle 目标用于多页网站，但仍是实验特性（[0.15.0 changelog](https://typst.app/docs/changelog/0.15.0/)）。
- **SVG/PNG**：CLI 支持导出，`typst watch` 的 HTML 实验模式可启动本地预览服务器（[HTML 文档](https://typst.app/docs/reference/html/)）。

---

## 2. 模板生态与 v1 候选

### 2.1 官方模板（typst/templates）

官方仓库只有 8 个模板，全部为 MIT-0 许可，均通过 `typst init @preview/<name>` 使用（[typst/templates](https://github.com/typst/templates)、各模板目录的 `typst.toml`）：

| 模板 | 版本 | 用途 | 是否适合技术长文 |
| --- | --- | --- | --- |
| `unequivocal-ams` | 0.1.2 | 单栏 AMS 风格论文，带定理/证明环境；README 称也适合作为“classy tech report or thesis”的起点 | 可作极简基线，但缺代码块、目录增强、图表辅助 |
| `charged-ieee` | 0.1.4 | IEEE 双栏会议/期刊论文 | 双栏、版面紧，不适合长篇技术选型 |
| `wonderous-book` | 0.1.2 | 虚构类书籍，含标题页、目录、章节页、动态页眉 | 版式可参考，目标文体不符 |
| `dashing-dept-news` | 0.1.1 | 部门新闻简报 | 不适合 |
| `appreciated-letter` | 0.2.0 | 商务信函 | 不适合 |
| `badformer`、`cereal-words`、`icicle` | 0.1.0 / 0.1.0 / 0.1.0 | 互动游戏模板 | 不相关 |

### 2.2 Universe 包机制与许可证

- Typst Universe 的包都在 `preview` 命名空间下，导入时必须写完整版本：`#import "@preview/{name}:{version}"` 或 `typst init @preview/{name}:{version}`（[typst/packages README](https://github.com/typst/packages/blob/main/README.md)）。
- 编译器会按需下载包并缓存到 `{cache-dir}/typst/packages/preview`；Linux 下通常是 `~/.cache/typst/packages/preview`。本地包可放在 `{data-dir}/typst/packages/local/...` 并以 `@local/...` 导入（同上）。
- 每个包的许可证由各自的 `typst.toml` 声明；本节候选均核对过仓库中的 `typst.toml` 或 `typst/packages` 索引记录。截至 2026-12-18 的索引文件含 5510 条版本记录，许可证以 MIT/MIT-0 为主，也有 GPL、LGPL、MPL 等（[Typst Universe 索引](https://packages.typst.org/preview/index.json)）。
- 模板机制：模板包必须在 `typst.toml` 中声明 `[template]`，`typst init` 会复制 `template.path` 目录；`typst init @preview/<name>` 省略版本时默认使用最新版本（[manifest.md](https://github.com/typst/packages/blob/main/docs/manifest.md)、[CLI args.rs](https://github.com/typst/typst/blob/main/crates/typst-cli/src/args.rs)）。Universe 没有独立的 `template` category，模板通过 `[template]` 声明，在搜索页按 Kind 筛选；出版类 category 含 `report`、`book` 等（[CATEGORIES.md](https://github.com/typst/packages/blob/main/docs/CATEGORIES.md)）。
- 许可约束：包必须使用 OSI 认可的许可证或允许的 CC 许可证；官方建议模板目录至少采用无需署名、无需随附许可证文本的许可证，如 MIT-0 或 0BSD（[licensing.md](https://github.com/typst/packages/blob/main/docs/licensing.md)）。已发布版本通常不修改或删除，修复通过发新版本完成（[提交指南](https://github.com/typst/packages/blob/main/docs/README.md)）。

### 2.3 v1 模板候选（已核实信息 + 建议）

| 候选 | 版本 / 最低编译器 | 许可证 | 特点 | 适配判断 |
| --- | --- | --- | --- | --- |
| `@preview/ilm` | 3.1.0 / Typst 0.15.0 | MIT-0 | 面向非虚构报告和书籍；标题页、目录、图/表/代码索引、章标题页脚；示例需要 IBM Plex Mono 与 Lato 字体 | 推荐作为英文技术报告 v1 版式基线；需补中文字体栈，并检查包是否持续更新（2026-12-01 更新） |
| `@preview/bookly` | 5.3.2 / 未声明 compiler | MIT | 学术书籍/论文；多主题、Tufte/marginalia 边注、英文/中文/法文/德文/意文/葡文/西文、前置/正文/附录/后置、目录/图目录/表目录/minitoc、子图 | 适合多章长文或系列文章；模板较重，2026 年 8 月以来主版本迭代较快，需锁版本 |
| `@preview/neat-book` | 0.1.0 / Typst 0.15.0 | MIT | 面向中文教材、数学讲义和技术书籍；中英日韩字体支持、按章编号、三级目录、页眉显示书名与章名、Theorion 定理环境、algorithmic 算法环境、codly + codly-languages、Chicago author-date 文献、附录 A/B、按章重置公式/图/表/算法编号 | 中文技术书/长文最强候选之一；0.1.0 很新、采用量低（README 仍写“尚未发布”，但 registry 已有 0.1.0），`codly-languages` 仓库已于 2026-10-03 归档 |
| `@preview/maxipst` | 0.1.0 / Typst 0.15.0 | MIT | 中文报告：A4、Times New Roman + Noto Serif CJK SC、自动目录、三线表、中文图题/表题、圈号脚注、codly 代码高亮；依赖 `codly:2.0.0` 与 `codly-languages:0.1.8` | 0.1.0 很新（2026-12-14），不建议直接作为核心依赖；中文样式细节适合借到自维护模板 |
| `@preview/hanqing` | 0.1.1 / Typst 0.13.1 | MIT | 中文手册/规范：CJK 字体栈、封面图与保密标记、可选 TOC 样式、条目化侧栏/正文/备注、版本日期戳 | 适合中文手册、规范类长文；代码/文献能力未文档化 |
| `@preview/scripst` | 1.1.3 / Typst 0.14.0 | MIT | article/report/book 三种模式；可选 TOC/页眉；Ratchet 统一公式、图、表、代码编号与引用；默认字体配置含中文字体 | 灵活度高，适合同时写单篇报告和系列文章；采用量一般 |
| `@preview/reprobe` | 0.1.0 / Typst 0.13.0 | MIT | 双栏计算机科学 technical report；固定章节流（Abstract 到 References）、标题编号、IEEE 文献、US Letter；TOC/代码高亮未文档化 | 面向 CS 技术报告，版式偏固定，0.1.0 早期包 |
| `@preview/unequivocal-ams` | 0.1.2 / Typst 0.12.0 | MIT-0 | 官方维护，单栏、定理/证明，稳定简洁 | 适合极简报告或算法理论文；缺少代码块主题和目录增强，适合当薄模板底座 |
| `@preview/ssrn-scribe` | 0.11.0 / 未声明 compiler | MIT | 工作论文/预印本/一般学术稿；核心模板零外部包依赖，可选 CeTZ 图表辅助；英文 SSRN 风格 | 英文研究型长文可选；中文支持需自行配置 |
| `@preview/ori` | 0.2.5 / Typst 0.13.0 | MIT | 中英文笔记、报告、文档模板 | 可作中文版式备选；功能细节需原型验证 |
| `@preview/min-manual` | 0.3.0 / 未声明 compiler | MIT-0 | 面向手册/文档，支持从 Markdown 和源码注释提取文档内容，带参数说明、代码示例、终端模拟、callout | 更适合作为 API 手册模板，长文评论/对比文章匹配度一般 |

建议（非已核实结论）：

1. v1 采用**仓库内自维护的薄模板**，以 `ilm:3.1.0` 或 `unequivocal-ams:0.1.2` 的版式为起点，只引入需要的包（`codly`、`lilaq`、`fletcher`、`algorithmic` 或 `lovelace`、`cjk-unbreak`），中文样式参考 `maxipst:0.1.0` 或 `neat-book:0.1.0` 的字体栈、标题和图表题注配置。
2. 如果目标输出是多章中文技术书或教材，可优先评估 `neat-book:0.1.0`（功能组合最贴近）或 `bookly:5.3.2`（更成熟、更新活跃），但要锁定版本并检查每次升级的破坏性变化。
3. 英文技术报告可评估 `ilm:3.1.0`、`reprobe:0.1.0`；中文手册/规范可看 `hanqing:0.1.1`；不建议以 `charged-ieee` 或 `wonderous-book` 作为 v1 模板。

---

## 3. 复杂图表方案对比

| 方案 | 版本 / 最低编译器 | 许可证 | 定位与语法成本 | 外观上限 | 主要风险 |
| --- | --- | --- | --- | --- | --- |
| Typst 原生绘图 | 内置 / Typst 自身（Apache-2.0） | Apache-2.0 | `rect`、`circle`、`line`、`polygon`、`curve`（Bézier）、`place`、变换；需手写坐标与布局，语法成本随图形复杂度快速上升 | 高，任意矢量图均可画 | 没有节点、锚点、自动连线与布局；复杂架构图维护成本高 |
| CeTZ | 0.5.3 / Typst 0.15.0 | LGPL-3.0-or-later | 受 TikZ/Processing 启发的画布 API，有坐标、节点、锚点、样式、矩阵/树等；中等偏高语法成本 | 很高，适合自定义工程图、几何图、示意图 | LGPL 许可证需法务确认；API 与编译器版本绑定 |
| Fletcher | 0.6.0 / Typst 0.15.0 | MIT（基于 CeTZ） | 节点与箭头图 DSL，适合流程图、状态机、架构图；自动节点间距与连线走向，中等语法成本 | 很高，版式整洁 | 自身 MIT，但依赖 CeTZ，许可证组合仍需检查 LGPL 传递影响 |
| cetz-plot | 0.1.4 / Typst 0.13.1；要求 CeTZ >= 0.5.0 | LGPL-3.0-or-later | CeTZ 的绘图模块，支持折线图、柱状图、饼图、金字塔图、流程图等；中等语法成本 | 高，和 CeTZ 统一风格 | LGPL；包版本较旧，依赖 CeTZ 版本组合 |
| Lilaq | Universe 索引 0.6.0 / Typst 0.13.0；上游主分支 `typst.toml` 已写 0.7.0 | MIT | 科学数据可视化，示例覆盖折线图、散点图、柱状图；语法接近声明式，中等成本 | 高，适合算法复杂度曲线、基准测试对比图 | 版本存在“索引已发布 0.6.0，上游主分支 0.7.0”的差异；包较新 |
| dsviz | 0.2.2 / Typst 0.13.0 | MIT | 用紧凑文本 DSL 画 22 类数据结构/系统图：树、B-tree、链表、数组、栈、环缓冲、矩阵、图、邻接结构、位域、流水线、甘特图、时序图、波形和框图；`#show raw.where(lang: "ds"): ds` 直接嵌入，图中文字由 Typst 排版 | 很适合算法分析长文；内置 Rust/WASM 插件，需 Typst 0.13+；新包、采用量待观察 |
| typed-dsa | 0.7.0 / 未单独核对最低 compiler（基于 CeTZ） | MIT（依赖 CeTZ） | 声明式数据结构/算法图，支持操作过渡与教学 trace（树旋转、AVL、Dijkstra、归并排序等） | 适合算法教学/分析长文；依赖 CeTZ，需检查 LGPL 传递影响 |
| chronos | 0.3.0 / 未单独核对编译器 | Apache-2.0 | 基于 CeTZ 的时序图包 | 中高 | 依赖 CeTZ；使用面较窄 |
| Mermaid（外部工具） | mermaid-cli 12.2.0 | MIT | 文本 DSL，自动布局；适合流程、时序、状态图 | 中高，但风格受 Mermaid 主题限制 | 不在 Typst 包索引中；需 Node/Chromium；SVG 的 `foreignObject` 与 Typst 不兼容风险（见第 4 节） |

补充的代码、算法与表格工具（均已核对 `typst.toml`）：

- `algorithmic:1.0.7`（MIT，Typst 0.13.0）：仿 LaTeX `algorithmicx` 的伪代码排版，适合算法长文（[仓库](https://github.com/typst-community/typst-algorithmic)）。
- `lovelace:0.3.1`（MIT，Typst 0.13.0）：用嵌套列表写伪代码，灵活、低约束（[仓库](https://github.com/andreasKroepelin/lovelace)）。
- `codly:2.0.0`（MIT，要求 Typst 0.15.0）：代码块行号、注解、主题、diff（[仓库](https://github.com/Dherse/codly)）。`zebraw:0.6.3`（MIT，Typst 0.14.0）更轻量，提供斑马纹行高亮（[仓库](https://github.com/hongjr03/typst-zebraw)）。
- `glossarium:0.5.10`（MIT，Typst 0.13.0）：术语表/缩写表（[仓库](https://github.com/typst-community/glossarium)）；另有 `abbr:0.3.1`（MIT）用于缩写表。
- 文献与质量补充：`citrus:0.2.1`（MIT，Typst 0.14.0）提供纯 Typst CSL 处理，支持中英双语文献；`gb7714-bilingual:0.2.3`（MIT，Typst 0.14.0）提供 GB/T 7714-2015/2025 中英双语参考文献；`retrofit:0.3.0`（MIT，Typst 0.15.0）给参考文献加页码回链；`sanity:0.2.0`（MIT，Typst 0.14.0）检查未引用图片、未引用文献和丢失 label。
- 表格优先使用 Typst 内置能力；`tablex:0.0.9` 作者也建议大多数场景改用内置 `table`（[tablex README](https://github.com/PgBiel/typst-tablex)）。
- `codly-languages` 最新索引版本 0.1.9（MIT），其仓库 `swaits/typst-collection` 已于 2026-10-03 归档；依赖它的模板/文档需评估后续维护风险。

建议（非已核实结论）：

- 数据图、复杂度曲线、基准测试对比图选 **Lilaq**（MIT，许可证最省心）。
- 架构图、状态机、流程图选 **Fletcher**；如果组织不接受 LGPL 依赖，则评估原生绘图或接受 Mermaid 图片嵌入。
- CeTZ 适合作者愿意投入时间做高度定制图，且法务接受 LGPL 的场景。
- 算法伪代码选 `algorithmic`（更接近论文惯例）或 `lovelace`（更自由）；代码块选 `codly`。
- 所有语义图表放入 `figure`，提供 caption、标签和 alt 描述；Typst 文档说明原生图形默认作为 PDF artifact 处理，需用 `figure` 的 `alt` 参数补充可访问描述（[Visualize 文档](https://typst.app/docs/reference/visualize/)）。

---

## 4. Markdown + Mermaid 导出路径与 Typst 原生链路差异

### 4.1 候选渲染链路

```mermaid
flowchart TB
  MD["Markdown + Mermaid"] --> M1["Mermaid 预处理：mmdc 输出 PDF/PNG"]
  M1 --> P["Pandoc 3.15 或 Quarto 1.10"]
  P --> T["Typst 模板 / Typst 0.15.1"]
  T --> PDF["PDF"]
  MD --> Q["Quarto HTML 或 Pandoc HTML"]
  Q --> HTML["HTML + Mermaid JS/SVG"]
  TYP["Typst 原生源"] --> T
  T --> HTMLX["HTML（实验，--features html）"]
```

### 4.2 Pandoc 路径（已核实）

- Pandoc 最新版本为 **3.15**（2026-12-16）；3.1.2 起支持 `typst` writer 与 `--pdf-engine=typst`（[Pandoc releases](https://pandoc.org/releases.html)、[Pandoc MANUAL](https://pandoc.org/MANUAL.html)）。
- Typst 输出支持 `--toc`、`--number-sections`、脚注、表格、引用、元数据标题块、本地化和语法高亮；Typst 输出默认使用 Typst 自身的语法高亮，`--syntax-highlighting=...` 可改用内置主题（[Pandoc MANUAL](https://pandoc.org/MANUAL.html)）。
- 默认 Typst 模板提供 `margin`、`papersize`、`mainfont`、`fontsize`、`section-numbering`、`page-numbering`、`columns`、`mathfont`、`codefont`、`linestretch`、链接颜色等变量；可用 `--template` 指定自定义 Typst 模板（[Pandoc MANUAL](https://pandoc.org/MANUAL.html)）。
- **Mermaid 不是 Pandoc 的原生能力**；Pandoc MANUAL 没有 Mermaid 支持说明，Mermaid fenced block 会作为代码块或需外部预处理。
- 典型命令（建议在原型中验证）：

```bash
# 先检查并预处理 Mermaid；或使用脚本逐个渲染
pandoc report.md \
  --pdf-engine=typst \
  --toc --number-sections \
  --template=templates/tech-doc.typ \
  -o report.pdf
```

### 4.3 Quarto 路径（已核实）

- Quarto 当前下载页列出 **1.10.20**（[Quarto download](https://quarto.org/docs/download/)）。
- `format: typst` 会调用 Typst CLI 生成 PDF；官方说明 Quarto 自带 Typst CLI，无需单独安装 Typst；支持 TOC、章节编号、编号格式、页面尺寸/边距、列数、页码、语法高亮、参考文献（默认 Typst 原生 citation 处理，可切到 Pandoc citeproc）、图表目录、book 项目、Marginalia 边注、定理环境、自定义 Typst 模板（[Typst Basics](https://quarto.org/docs/output-formats/typst.html)、[Typst Options](https://quarto.org/docs/reference/formats/typst.html)）。
- 从 Quarto 1.9 起，Typst 输出默认改用 Pandoc Skylighting 做代码高亮；设置 `syntax-highlighting: idiomatic` 可恢复 Typst 原生高亮（[Typst Basics](https://quarto.org/docs/output-formats/typst.html)）。
- Quarto 原生支持 Mermaid 和 Graphviz；Mermaid 在 HTML 中默认用原生 JavaScript 渲染，在 PDF/Typst 等非 JS 格式中默认用 Chrome/Edge 渲染为 **PNG**；可安装 `chrome-headless-shell`；`mermaid-format` 可选 `png`、`svg`、`js`（[Diagrams](https://quarto.org/docs/authoring/diagrams.html)）。
- 已知问题：
  - Quarto 1.8.26 有报告称复杂 Mermaid 图渲染到 PDF（含 `format: typst`）时 Chromium 崩溃并报 `<svg>` 解析错误（[Issue #13842](https://github.com/quarto-dev/quarto-cli/issues/13842)）。
  - Quarto 1.8 之前有报告称 Typst 输出的 Mermaid PNG 不套用 brand 颜色（[Issue #11308](https://github.com/quarto-dev/quarto-cli/issues/11308)）。
  - `mermaid-format: svg` 在较早版本会把 HTML/script 片段写进 `.typ` 导致编译失败；Issue 评论称 1.9 预发布已修复，v1.9.37 源码对 Typst 等非 JS 格式直接写 SVG 文件，并提示多行标签可能被裁剪（[Issue #14016](https://github.com/quarto-dev/quarto-cli/issues/14016)、[mermaid.ts](https://github.com/quarto-dev/quarto-cli/blob/v1.9.37/src/core/handlers/mermaid.ts)）。

### 4.4 Mermaid 渲染与嵌入选项（已核实 + 风险）

| 方式 | 产物 | 适用场景 | 注意事项 |
| --- | --- | --- | --- |
| `mmdc -i diagram.mmd -o diagram.pdf`（可加 `--pdfFit`） | PDF | Markdown 源要嵌入 Typst PDF | Typst 0.14 起支持 PDF 作为图像嵌入；矢量、字体随 PDF 走；需验证页面裁切与尺寸 |
| `mmdc -i diagram.mmd -o diagram.png` | PNG | 兼容性兜底 | 位图，不随 Typst 矢量缩放；Quarto 默认 PDF/Typst 路径就是 PNG |
| `mmdc -i diagram.mmd -o diagram.svg` | SVG | HTML 或浏览器场景 | Mermaid SVG 常含 `foreignObject`，Typst 对其支持不完整，可能丢文字（[typst#1421](https://github.com/typst/typst/issues/1421)、[Discussion #3090](https://github.com/typst/typst/discussions/3090)、[中文社区说明](https://guide.typst.dev/FAQ/mermaid)） |
| Mermaid PDF -> `mutool draw -o final.svg out.pdf` | SVG | 需要 SVG 且要求文字完整 | 社区推荐替代路径；需额外安装 MuPDF `mutool`，需清理 mutool 自动生成的页码文件 |
| `mmdc -i doc.md -o out.md` | 替换 Markdown 中的 Mermaid 块为图片引用 | 基于 Mermaid CLI 的 Markdown 预处理 | Mermaid CLI README 明确支持；默认输出 SVG 引用，遇到 Typst 仍需改用 PDF/PNG |

- `@mermaid-js/mermaid-cli` 最新 npm 版本为 **12.2.0**，MIT，要求 Node.js `>=22.13.0`，peer dependency 为 `puppeteer ^25.0.0`；CLI 提供 SVG/PNG/PDF 输出（[npm](https://registry.npmjs.org/@mermaid-js/mermaid-cli/latest)、[mermaid-cli README](https://github.com/mermaid-js/mermaid-cli)）。Linux 无头环境需准备 Chromium 依赖或使用官方 Docker 镜像 `minlag/mermaid-cli` / `ghcr.io/mermaid-js/mermaid-cli/mermaid-cli`（同上）。
- 另有 `mermaid-filter` 1.4.7（npm，BSD-2-Clause），是 Pandoc Mermaid filter，但依赖 `@mermaid-js/mermaid-cli ^10`，版本链偏旧（[npm](https://www.npmjs.com/package/mermaid-filter)）。v1 更建议用 Quarto 内置 Mermaid 或自己写 20 行左右的预处理脚本调用 `mmdc`，减少旧依赖。

### 4.5 Markdown 与 Typst 原生源链路差异

| 维度 | Markdown + Mermaid -> Typst | Typst 原生源 |
| --- | --- | --- |
| 入口 | Pandoc 3.15（`-t typst`/`--pdf-engine=typst`）或 Quarto 1.10（`format: typst`）；Quarto 原生支持 Mermaid，Pandoc 需预处理 | `typst compile main.typ` |
| PDF 能力 | 通过 Pandoc/Quarto 生成的 Typst 模板与 Typst 编译器获得 PDF/A、PDF/UA 等能力；受模板映射限制 | 完整 Typst 语法、show rule、包系统、PDF 标准与标签能力 |
| 图表 | Mermaid 转为 PDF/PNG/SVG 图片后作为 figure 图片；或 Quarto 内置 Chromium 渲染；不能直接使用 CeTZ/Fletcher/Lilaq 的脚本对象，只能在自定义 Typst 模板中预留插槽 | 原生 CeTZ/Fletcher/Lilaq 图，可与标签、编号、主题、文字样式和 show rule 深度集成 |
| 交叉引用 | Pandoc 依赖手动 label/`pandoc-crossref` 等额外方案；Quarto 提供 crossref（图表用 `@fig-...` 等） | 内置标签与 `@label` 引用，支持标题/图表/公式/脚注 |
| 代码高亮 | Pandoc 默认 Typst 原生高亮；Quarto 1.9 起默认 Skylighting，可设 `idiomatic` 切回 Typst 原生 | Typst 原生，可结合 codly/zebraw 定制 |
| HTML | 走 Pandoc/Quarto HTML，Mermaid 用客户端 JS 或预渲染 SVG；和 PDF 是两条渲染链 | Typst HTML 实验目标，需 `--features html`，不输出 CSS，不适合生产 |
| 维护成本 | 源文件通用，Markdown 工具链成熟；但模板变量受限，PDF 与 HTML 视觉一致性需要额外维护 | 定制自由度最高；作者需要接受 Typst 语法，且 HTML 生产化暂不可行 |

---

## 5. 原型安装与依赖清单

### 5.1 必装与可选组件

| 组件 | 推荐版本 / 来源 | 用途 | 备注 |
| --- | --- | --- | --- |
| Typst CLI | 0.15.1，GitHub Releases 预编译二进制加入 `PATH`，或 `cargo install --locked typst-cli` | 编译 `.typ` 和 `typst init` 初始化模板 | 官方 README 说明系统包管理器版本可能滞后；支持 `typst update`（[Typst README](https://github.com/typst/typst#installation)） |
| 中文字体 | Noto Serif CJK SC / Noto Sans CJK SC（SIL OFL 1.1）或思源系列 | 中文正文、标题、代码中文注释 | 用 `--font-path` 或 `TYPST_FONT_PATHS`；`typst fonts` 检查；默认嵌入字体不含 CJK |
| 模板指定字体 | `ilm` 示例需要 IBM Plex Mono、Lato；`maxipst` 需要 Times New Roman + Noto Serif CJK SC | 还原模板外观 | 未安装会回退到默认字体 |
| Typst 包 | 按模板/原型 `#import "@preview/name:version"` 自动下载 | `codly`、`lilaq`、`fletcher`、`algorithmic` 等 | 缓存到 `~/.cache/typst/packages/preview`；版本必须写全；离线/CI 需预热缓存或放本地包目录 |
| Pandoc | 3.15（最低需支持 Typst writer 的 3.1.2+） | Markdown -> Typst/PDF 或 HTML | 仅 Markdown 链路需要 |
| Node.js + Mermaid CLI | Node >=22.13.0；`@mermaid-js/mermaid-cli` 12.2.0；Puppeteer/Chromium | Markdown 中 Mermaid 转 PDF/PNG/SVG | 仅 Markdown 且用外部 Mermaid CLI 时需要；需要 Linux Chromium 共享库或 Docker |
| Quarto | 1.10.20 | 替代 Pandoc + Mermaid 的一体化链路 | 自带 Typst CLI；使用 Mermaid 打印输出需 Chrome/Edge 或 `quarto install chrome-headless-shell`；需核对自带 Typst 版本是否满足所用包的 compiler 要求 |
| MuPDF `mutool` | 最新稳定版 | Mermaid PDF 转 SVG 的备用路径 | 仅在需要该转换时安装 |
| LaTeX/TeX Live | 不需要 | 无 | 两条链路都不依赖 LaTeX |

### 5.2 原型验证命令（建议，本机未执行）

```bash
# Typst 原生最小验证
typst --version
typst fonts | grep -i -E "Noto (Serif|Sans) CJK"
typst init @preview/ilm:3.1.0 demo
typst compile --font-path /path/to/fonts demo/main.typ demo.pdf
typst compile --pdf-standard ua-1 --font-path /path/to/fonts demo/main.typ demo-ua.pdf

# Markdown + Mermaid 最小验证（Pandoc 路线）
pandoc --version
mmdc --version
mmdc -i docs/diagram.mmd -o build/diagram.pdf --pdfFit
# 在 Typst 模板中通过 #image("diagram.pdf") 引用，再运行 pandoc --pdf-engine=typst

# Quarto 路线
quarto --version
quarto install chrome-headless-shell
quarto render report.qmd --to typst
```

---

## 6. 推荐的候选流水线

以下为建议，不是已验证的编译结果。

### 6.1 主推荐：Typst 原生源 -> PDF

- 版本：Typst 0.15.1。
- 模板：仓库内自维护模板，版式参考 `ilm:3.1.0` 或 `unequivocal-ams:0.1.2`；中文按 `maxipst:0.1.0` 的字体栈（Times New Roman + Noto Serif CJK SC）和 `cjk-unbreak` 思路配置。
- 包：`lilaq`（数据图）、`fletcher`（流程图/架构图，注意 CeTZ 的 LGPL 依赖）、`dsviz` 或 `typed-dsa`（数据结构/算法图，按需）、`algorithmic` 或 `lovelace`（伪代码）、`codly`（代码块）；均为固定版本导入。
- 导出：PDF 使用 `typst compile`；HTML 暂不纳入 v1，等 Typst HTML 脱离实验特性后再评估。

### 6.2 Markdown 源 -> PDF + HTML

两种等效入口，按团队偏好选一个作为 v1 主线：

- **Pandoc 主线**：Pandoc 3.15 + 自定义 Typst 模板 + Mermaid CLI 预渲染 PDF/PNG。流程控制最透明，依赖最少（除 Node/Chromium 外）；需自己处理 Mermaid 预处理和 Markdown 交叉引用。适合已有 Pandoc/CI 流水线的团队。
- **Quarto 主线**：Quarto 1.10.20，使用 `format: typst` 出 PDF，`format: html` 出 HTML；Mermaid 使用原生 `{mermaid}` 单元格，Typst 输出默认 PNG，必要时再评估 `mermaid-format: svg`。上手快，但依赖 Quarto 自带 Typst 版本与 Chrome 渲染，需锁定 Quarto 版本并覆盖复杂 Mermaid 样例。

### 6.3 两条源链路的定位

- Typst 原生链路适合对版式、图表和 PDF 标准要求高的长文，图表可用 Fletcher/Lilaq 原生绘制，交叉引用和样式统一。
- Markdown 链路适合复用现有 Markdown 写作/审查流程；PDF 经过 Typst 获得较好排版，但图表主要是 Mermaid 生成的嵌入图片，HTML 另走 Pandoc/Quarto，需接受两套渲染结果的差异。

---

## 7. 已知风险与待验证项

1. **Typst HTML 导出不可用于生产**：仍需要 feature flag，不输出 CSS，且语义 HTML 需要模板配合；不要把它当成 Markdown 的 HTML 出口（[HTML 文档](https://typst.app/docs/reference/html/)）。
2. **包与模板版本耦合**：`ilm:3.1.0`、`maxipst:0.1.0`、`fletcher:0.6.0`、`cetz:0.5.3` 等要求 Typst 0.15.0；`maxipst` 依赖 `codly:2.0.0`；升级 Typst 0.15.x 或包版本前需重新编译样例。`lilaq` 索引版本为 0.6.0，而上游主分支已是 0.7.0，需以实际发布版本为准。
3. **LGPL 许可证**：CeTZ、cetz-plot 为 LGPL-3.0-or-later；Fletcher 虽为 MIT，但构建在 CeTZ 上。若组织对 LGPL 有政策限制，应优先 Lilaq/原生绘图或做许可证评审。
4. **Mermaid SVG 在 Typst 中可能丢字**：Mermaid SVG 使用 `foreignObject`，Typst 支持不完整（[typst#1421](https://github.com/typst/typst/issues/1421)、[Discussion #3090](https://github.com/typst/typst/discussions/3090)）。原型必须验证 PDF 或 PNG 嵌入路径；不要默认把 `mmdc` 产出的 SVG 直接 `#image()` 进 Typst。
5. **Mermaid CLI 依赖重**：需要 Node.js >=22.13.0、Puppeteer/Chromium 及系统共享库；CI 容器需使用官方 Docker 或预装 Chromium。`mermaid-filter` 仍依赖旧版 mermaid-cli 10.x，维护风险高于直接调用 `mmdc`。
6. **Quarto + Mermaid 在 Typst 输出的历史缺陷**：曾有复杂图渲染崩溃、brand 颜色不生效、SVG 输出写入原始 HTML 等问题；不同 Quarto 版本行为有差异，需用固定版本跑复杂流程图、时序图、多行标签和中文标签样例。
7. **中文排版的剩余差距**：默认字体缺中文，需要显式安装并配置字体栈；源码换行可能引入额外空格；CJK-Latin 间距在 0.15 才修复对齐场景的不均问题；`clreq-gap` 仍列出其他差距，建议用目标字体和真实中文段落做 PDF/UA 与文本抽取验证（[clreq-gap](https://typst-doc-cn.github.io/clreq/)）。
8. **模板成熟度**：`maxipst`、`neat-book`、`reprobe`、`hanqing` 等均为 0.1.x 新包，stars 和实际使用量很低；`bookly` 主版本迭代快；官方模板更新停在编译 0.12 时代；`codly-languages` 仓库已归档。v1 采用自维护薄模板、锁定版本并做编译回归可以降低上游变更影响。
9. **Markdown 映射能力有限**：Pandoc/Quarto 对 Markdown 到 Typst 的模板变量和交叉引用能力有限；Markdown 中无法直接书写 Typst 包 API；Mermaid 图的编号需要依赖 Quarto crossref 或自定义预处理，不能默认继承 Typst 原生 label 机制。
10. **未做本地编译验证**：本机没有 `typst`，且本次没有安装依赖；模板与流水线需要在原型阶段实际编译，尤其是中文字体、PDF/UA 标准、Mermaid PDF 嵌入和 Quarto 自带 Typst 版本。

---

## 8. 主要出处

- Typst Releases：<https://github.com/typst/typst/releases>；v0.15.1：<https://github.com/typst/typst/releases/tag/v0.15.1>；v0.14.0：<https://github.com/typst/typst/releases/tag/v0.14.0>
- Typst Changelog 0.15.0：<https://typst.app/docs/changelog/0.15.0/>
- Typst 文档：HTML <https://typst.app/docs/reference/html/>、PDF <https://typst.app/docs/reference/pdf/>、Outline <https://typst.app/docs/reference/model/outline/>、Reference <https://typst.app/docs/reference/model/ref/>、Footnote <https://typst.app/docs/reference/model/footnote/>、Raw <https://typst.app/docs/reference/text/raw/>、Table <https://typst.app/docs/reference/model/table/>、Text <https://typst.app/docs/reference/text/text/>、Visualize <https://typst.app/docs/reference/visualize/>、Curve <https://typst.app/docs/reference/visualize/curve/>、Place <https://typst.app/docs/reference/layout/place/>
- Typst 包仓库说明：<https://github.com/typst/packages/blob/main/README.md>；Universe 索引：<https://packages.typst.org/preview/index.json>；模板与许可规范：<https://github.com/typst/packages/blob/main/docs/manifest.md>、<https://github.com/typst/packages/blob/main/docs/licensing.md>、<https://github.com/typst/packages/blob/main/docs/CATEGORIES.md>
- 官方模板仓库：<https://github.com/typst/templates>
- 模板与包源码/清单：`typst/packages` preview 路径（如 `packages/preview/ilm/3.1.0/typst.toml`、`packages/preview/bookly/5.3.2/typst.toml`、`packages/preview/cetz/0.5.3/typst.toml` 等）；仓库 README：<https://github.com/talal/ilm>、<https://github.com/maucejo/bookly>、<https://github.com/MaxforCherubim/maxipst>、<https://github.com/xiong-ZH-zq/neat-book>、<https://codeberg.org/songwupei/hanqing>、<https://github.com/An-314/scripst>、<https://github.com/ih1d/reprobe>、<https://github.com/cetz-package/cetz>、<https://github.com/fletcher-package/fletcher>、<https://github.com/cetz-package/cetz-plot>、<https://github.com/lilaq-project/lilaq>、<https://github.com/wesleyel/dsviz>、<https://github.com/GeronimoCastano/typed-dsa>
- Noto CJK：<https://github.com/notofonts/noto-cjk>；Noto CJK 许可证：<https://github.com/notofonts/noto-cjk/blob/main/Sans/LICENSE>
- cjk-unbreak：<https://typst.app/universe/package/cjk-unbreak>；clreq-gap：<https://typst-doc-cn.github.io/clreq/>
- Pandoc MANUAL：<https://pandoc.org/MANUAL.html>；Pandoc Releases：<https://pandoc.org/releases.html>
- Quarto Typst Basics：<https://quarto.org/docs/output-formats/typst.html>；Typst Options：<https://quarto.org/docs/reference/formats/typst.html>；Diagrams：<https://quarto.org/docs/authoring/diagrams.html>；Download：<https://quarto.org/docs/download/>
- Quarto Issues：#14016 <https://github.com/quarto-dev/quarto-cli/issues/14016>、#13842 <https://github.com/quarto-dev/quarto-cli/issues/13842>、#11308 <https://github.com/quarto-dev/quarto-cli/issues/11308>
- Mermaid CLI：<https://github.com/mermaid-js/mermaid-cli>；npm 元数据：<https://registry.npmjs.org/@mermaid-js/mermaid-cli/latest>；mermaid-filter：<https://www.npmjs.com/package/mermaid-filter>；Typst Mermaid 讨论：<https://github.com/typst/typst/discussions/3090>、<https://github.com/typst/typst/issues/1421>
