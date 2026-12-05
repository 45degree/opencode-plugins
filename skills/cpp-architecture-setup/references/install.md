# 下载与选择检查器

使用 Python 3.13 至 3.15。缺少可用副本时，在项目根目录创建 `.cpp-architecture/bin/`，从 `45degree/skills` 的 `preview` release 下载本机资产。私有仓库需要 `gh` 已登录且有读取权限。

macOS Apple Silicon：

```sh
gh release download preview -R 45degree/skills --pattern "cpp-arch-check-*-macosx_11_0_arm64.pyz" --dir .cpp-architecture/bin --clobber
```

其他平台替换 `--pattern`：

- Linux x86_64：`cpp-arch-check-*-manylinux_2_35_x86_64.pyz`
- Windows x86_64：`cpp-arch-check-*-win_amd64.pyz`

若 `bin/` 中有多个版本，验证选用的版本后，将旧副本移到子目录，使后续检查只匹配一个 `cpp-arch-check-*.pyz`。
