# 第三方许可文本

平台 wheel 会捆绑下列库。构建时本目录整个复制进 wheel 的 `cpp_arch_check/native/licenses/`，每个 wheel 都带全部文本，不只是它捆绑到的那部分。文本逐字取自 conda-forge 包自带的 `info/licenses`，同一组件在三个平台的包里文本相同；包的版本由 `pixi.lock` 决定。

| 组件 | conda-forge 包 | 许可 | 文本 |
| --- | --- | --- | --- |
| LLVM、Clang、Python clang bindings | `clang-23`、`libclang13`、`libclang-cpp23.1`、`libllvm23`、`python-clang`，23.1.6 | Apache-2.0 with LLVM Exceptions | `LLVM-LICENSE.TXT` |
| libc++ | `libcxx`，23.1.7 | Apache-2.0 with LLVM Exceptions 或 MIT | `libcxx-LICENSE.TXT` |
| LLVM OpenMP runtime | `llvm-openmp`，23.1.x | Apache-2.0 with LLVM Exceptions；Intel OpenMP runtime 另有 BSD 和 MIT 许可 | `openmp-LICENSE.TXT` |
| libxml2 | `libxml2-16`，2.15.4 | MIT | `libxml2-Copyright` |
| zlib | `libzlib`，1.3.2 | Zlib | `zlib-LICENSE` |
| Zstandard | `zstd`，1.6.0 | BSD-3-Clause | `zstd-LICENSE` |
| libiconv | `libiconv`，1.18 | LGPL-2.1 | `libiconv-COPYING.LIB` |
| liblzma | `liblzma`，5.8.3 | 0BSD | `liblzma-COPYING.0BSD` |
| Visual C++ 2015-2022 Runtime | `vc14_runtime`，14.52.37029 | Microsoft 软件许可条款 | `MSVC-runtime-LICENSE.TXT` |

## 升级依赖之后

1. 从新包里取出 `info/licenses` 下的文件，覆盖本目录的同名文件：

   ```sh
   curl -fsS -o pkg.conda <pixi.lock 里该包的 url>
   unzip -p pkg.conda 'info-*.tar.zst' | tar -xf - --include 'info/licenses/*'
   ```

2. 更新上表的版本号。
3. 构建没有自动核对许可文本。升级后如果新捆绑进来一个表里没有的库，把它的许可文本放进本目录，并在表里加一行。
