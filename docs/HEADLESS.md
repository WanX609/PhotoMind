# Headless 发行约定

用户装完插件就可以提出绘画请求。先离线发现兼容引擎，缺失时说明来源、目标目录并征得同意，验证通过后继续原任务。桌面端可选。引擎提供完整 CLI 和 Python SDK，构图、笔法和是否试画留给模型。无常驻服务。FFmpeg 等可选外部工具另装。

## 维护者发布

修改 `scripts/headless.version` 中的独立发行号并合入 main，自动创建预发布，保留桌面版 latest。手动运行 Portable Headless 默认只构建和验证，可把四个包及各自的校验文件先上传到同一提交的发行草稿。正式发布时已有四个包就跳过重复构建。没有预先上传时，正式发布事件会在对应标签构建并追加附件。由 GITHUB_TOKEN 触发的发布不会产生后续工作流。只有在 main 手动取消 `build_only` 时才会从手动运行创建独立预发布。禁止覆盖已发包。

四个平台原生编译，解压到新路径后经 new、apply、info --brief、export 验证，全部成功才发布。目标为 Windows x64、macOS 15 Intel 和 Apple Silicon、Ubuntu 22.04 x64 或兼容 glibc 环境。运行时来自 [uv 托管的 CPython](https://docs.astral.sh/uv/concepts/python-versions/)，保留运行时和依赖的许可。更新 Python、NumPy 和 Pillow 时检查各架构 wheel。保留对应标签的完整源码。

在插件仓库更新 shared/headless.version 前，下载同一 tag 的四个 photomind-* 包和同名 .sha256 校验文件，在干净用户目录测试首画、离线复用、错误摘要和回退。摘要与包同源，防传输损坏，信任边界是 GitHub 发布账户和 HTTPS。不要将未发布的版本推广到插件市场。

## 本机构建

使用 Rust、Python 3.12、maturin 和 uv，在干净的源码副本中执行以下命令。第二步将本次构建所需的依赖许可放入 wheel。Windows 请传入实际 wheel 文件名。

```sh
cargo fetch --locked
python scripts/native_notices.py python/impasto/_licenses
maturin build --release --locked -i python -o wheels
python scripts/headless.py wheels/*.whl portable
```

解压后使用绝对路径运行 impasto，Windows 使用 runtime/python.exe -I -B -X utf8 -m impasto。SDK 可用包内解释器运行。不要把工程保存在安装目录中。
