# Issue tracker：本地 Markdown

- 每个功能使用 `.scratch/<feature-slug>/`；规格写在 `spec.md`。
- 实现票据各用一个 `issues/<NN>-<slug>.md`，从 `01` 编号。
- 规格和票据在文件开头用 `Status:` 记录分诊状态。评论追加到 `## Comments`。
- 发布时在对应功能目录创建文件；读票时按用户给出的路径或编号定位。

## Wayfinding operations

- 路线图写在 `.scratch/<effort>/map.md`；决策票写在同目录的 `issues/NN-<slug>.md`。
- `Type:` 记录 `research`、`prototype`、`grilling` 或 `task`；`Blocked by:` 列出阻塞票号。
- 按编号选首张未认领、未解决且阻塞票均已解决的决策票。开始前保存 `Status: claimed`。
- 解决后在 `## Answer` 写结论，改为 `Status: resolved`，再将摘要和票据链接加入路线图的 `Decisions so far`。
