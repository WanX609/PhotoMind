# 技术选型 01 · 候选依赖与素材许可

核查日期 2026-12-19。主程序及引擎使用 [AGPL-3.0-only](../LICENSE)，插件例外见[许可说明](../LICENSING.md)。以下第三方组件保留各自许可。

## 桌面版 0.17

桌面端按 [NuGet 锁文件](../desktop/packages.lock.json)使用 WebView2 SDK 1.0.4402.50 和 [Velopack 1.2.161](https://www.nuget.org/packages/Velopack/1.2.161)。前者随包保留 SDK 的 LICENSE 和 NOTICE，后者的 [MIT 声明](../desktop/Velopack-LICENSE.txt)复制到程序目录。安装工具 vpk 与运行库使用同版本。桌面构建携带私有 Python 运行时、引擎和所需依赖，不从用户环境复制密钥或配置。

Windows x64 发行包自带 .NET 10。构建脚本按发布时的 `PhotoMind.deps.json` 从对应运行时包复制许可与第三方声明，按 Cargo 锁文件收集本机引擎依赖声明。可在程序目录的 `licenses` 中核对。公开包的 `Source.txt` 指向对应发行标签。

## 引擎 0.9 实际使用

具体版本及包声明见 [dependencies.json](dependencies.json)。在有本地构建缓存的环境运行 `python scripts/dependencies.py` 可重建。Rust 校验和见 [Cargo.lock](../Cargo.lock)。该清单同时包含构建期和某些条件依赖。

| 用途 | 实际选择及许可依据 |
|---|---|
| 原生引擎 | 自编 Rust 画笔、颜色、分块与变换，绑定 PyO3 0.25.1，多线程 Rayon 1.12.0，参数解码 Serde 1.0.230 / serde_json 1.0.157。这四项的包元数据均声明 MIT 或 Apache-2.0。33 个 Rust 依赖的逐项记录另见清单，其中还涉及 Unicode-3.0、LLVM 例外等 |
| Python | 在 Python 3.12.14 用标准库 sqlite3 访问 SQLite 3.53.1，未引入 rusqlite。NumPy 2.5.5 的安装元数据列出 BSD-3-Clause、0BSD、MIT、Zlib、CC0-1.0。Pillow 13.0.0 标注 MIT-CMU。Python 依赖单独安装，未复制进仓库。开发工具另列 |
| 可选 MCP | [MCP Python SDK](https://github.com/modelcontextprotocol/python-sdk) 1.30.0，已安装包标注 MIT。仅在启动 MCP 时载入。CLI、Viewer、Python SDK 运行时不依赖它 |
| 可选视频导出 | 调用用户本机的 [FFmpeg](https://ffmpeg.org/) 和其 `libx264` 编码器。项目不下载、不链接、不随桌面包分发这些二进制文件。若将来打包，须按选定构建的实际配置重新核对许可 |
| 独立解码与验收 | psd-tools 1.28.0（MIT）用于独立解析。Playwright 1.66.0（Apache-2.0）和 pywin32 312（PSF）分别控制本机浏览器与 Photoshop。客户端、浏览器和 Photoshop 由本机提供。分层 PSD 编码由项目自行实现 |
| 对照实验 | [MSYS2 UCRT64 libmypaint 1.6.1-5](https://packages.msys2.org/package/mingw-w64-ucrt-x86_64-libmypaint) 仅由独立基准程序加载。包 SHA-256 为 `d57648965eaba901deee3bd596c150162085b396ced6530bedcff836897bd258`，DLL 摘要见[实验数据](../gallery/comparison.json)。[原包 COPYING](notices/libmypaint-1.6.1.txt) 保留该库声明。未分发其依赖树 |
| 作品与样例 | 画廊作品由仓库中自编程序生成，未使用外部成图、生成图底稿、第三方笔刷包、图层模板或 Klad 源码。图谱标题与对照标签使用本机可用字体由 Pillow 栅格化，仓库无字体文件。纸纹和笔尖测试数据由程序生成 |

这里列出实测环境中读取的元数据，尚未进行面向第三方的完整二进制分发审计。以下保留后续选型的上游依据。

## 候选依赖

| 组件与依据 | 查到的许可范围 | Impasto 的取舍 |
| --- | --- | --- |
| [PyO3 清单示例 v0.25.1](https://github.com/PyO3/pyo3/blob/v0.25.1/Cargo.toml) | MIT 或 Apache-2.0 | 首选 Python 绑定。示例版本仅作许可依据，实施时按目标 Python 和平台选版 |
| [SQLite](https://sqlite.org/copyright.html) 与 [rusqlite](https://github.com/rusqlite/rusqlite/blob/master/Cargo.toml) | SQLite 官方可交付核心为公有领域，Rust 封装为 MIT | 首选工程容器。核对实际链接的 SQLite、绑定层、扩展和编译选项，不把 SQLite 声明套到整个依赖树 |
| [libmypaint 1.6.1](https://github.com/mypaint/libmypaint/blob/v1.6.1/COPYING) | ISC，保留版权和许可声明 | 质量对照和可选适配器。库的授权不涵盖任意笔刷包 |
| [构建依赖](https://github.com/mypaint/libmypaint/blob/v1.6.1/README.md#dependencies) 与 [json-c](https://github.com/json-c/json-c/blob/master/COPYING) | json-c 有单独的版权及许可文本 | 先评估无需 GLib 和 introspection 的最小构建。记录实际链接库、随附 DLL 和各自声明，避免直接打包整个发行环境 |
| [tiny-skia](https://github.com/linebender/tiny-skia/blob/master/Cargo.toml) 与 [Skia](https://github.com/google/skia/blob/main/LICENSE) | BSD-3-Clause 类条款，各自独立声明 | 仅在需要路径或复杂矢量时评估。保留声明、条件和免责文本，另查实际编入的第三方模块 |
| [wgpu](https://github.com/gfx-rs/wgpu/blob/trunk/Cargo.toml) | 工作区声明 MIT 或 Apache-2.0 | 后续 GPU 候选，按启用的平台后端和编译工具重新列清单 |
| [PhotoshopAPI](https://github.com/EmilDohne/PhotoshopAPI/blob/master/LICENSE) | BSD-3-Clause | 评估导出。另核对所选 Python wheel 内的原生依赖和第三方声明 |
| [ag-psd](https://github.com/Agamnentzar/ag-psd/blob/master/LICENSE) | 主体 MIT，另标明部分颜色转换系数来自 Apache-2.0 的 pdf.js，库内图像和笔刷明确排除 | 仅评估写入能力，测试图片自制。分发前核对最终打包内容与第三方声明 |

## 最容易误判的三个边界

1. **MyPaint 笔刷包**。[逐路径声明](https://github.com/mypaint/mypaint-brushes/blob/master/Licenses.dep5) 将默认文件列为 GPL-2+，将 brushes 下的笔刷数据列为 CC0-1.0。[项目说明](https://github.com/mypaint/mypaint-brushes#readme) 也区分笔刷和安装脚本。若需要内置样例，只选逐文件确认的笔刷数据并记录来源，不整体搬入仓库。
2. **Krita 与 Klad**。[Krita 整体为 GPLv3](https://krita.org/en/about/license/)，个别源码另有声明。[Klad 授权说明](https://github.com/klad-app/klad#license) 对应用与单独许可部分作了区分。本轮仅比较其公开行为，无需复制程序、画笔、Skill 或示例作品。
3. **用户自己导入的资产**。文件能读取，不代表可以随软件或工程转交第三方。记录资源来源、许可依据、内容摘要和可否嵌入。工程分享前列出授权不明确或缺失的资源，允许替换、保留外部引用或明确选择烘焙。外部引用缺失时不能承诺可重放。对自制和许可允许的素材优先内嵌，验证离开原路径仍可重开。

## 进入实现与分发时核对

- 每项记录确切标签或提交、下载来源、内容摘要、使用角色和许可证原文位置。区分构建工具、运行库、示例、字体、纹理和基准图片。
- 按实际构建检查 Rust 锁文件、Python 包、原生链接库及可选 JS 导出器。列出最终随软件交付的内容、所选双许可分支、必要版权声明和第三方通知。
- 若最终分发形态与现有授权冲突，优先换依赖或缩小打包范围。对无法确认的再分发权单独核实。此清单不表示已完成整套产品的许可审计。
