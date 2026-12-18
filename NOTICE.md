# NOTICE

## 上游参考

本仓库的 `tech-docs` 插件（`skills/docs-research`、`skills/docs-write`、
`skills/docs-review` 及周边打包）是新的技术文档流程，灵感来自以下项目的流程结构：

- 项目：`academic-research-skills`（ARS）
- 作者：Cheng-I Wu（GitHub：[Imbad0202](https://github.com/imbad0202)）
- 地址：<https://github.com/imbad0202/academic-research-skills>
- 上游许可证：Creative Commons Attribution-NonCommercial 4.0 International
  （CC BY-NC 4.0），<https://creativecommons.org/licenses/by-nc/4.0/>
- 参考提交：`fc0e7f761c4944cff60f0758146fa0380fbe46f8`（`fc0e7f7`）

上游项目采用 CC BY-NC 4.0 许可证；原始 LICENSE 与 NOTICE 仍在上游仓库提供。
本仓库与上游作者无关联，也未获其背书。

## 改动说明

技术文档 skills 使用中文重写，面向开发者技术写作，聚焦技术选型/方案对比报告与
算法分析/评测长文。相对上游做法的改动包括：

- 用三个 skills 替代学术论文、审稿人与流水线流程：`docs-research`、`docs-write`、
  `docs-review`。
- 移除学术同行评审角色、APA/LaTeX 输出、期刊与系统综述流程，以及原有的
  Claude Code hooks。
- 新增 Markdown + Mermaid 源流程，以及使用自维护薄模板和固定包版本的 Typst
  源流程。
- 新增 CodeBuddy 与 OpenCode 插件打包，以及构建/检查脚本。

本仓库未复制任何上游源码文本、脚本、模板或文档文件。新增 skills、参考文档、
模板与打包代码按 `LICENSE` 中的 MIT License 授权。

## 上游同步

上述上游提交仅用于署名记录。本仓库不自动同步上游。未来若直接复用受版权保护的
上游文本、脚本或模板，该复用部分仍受上游 CC BY-NC 4.0 条款约束（或需另行取得
许可），并须单独标注。
