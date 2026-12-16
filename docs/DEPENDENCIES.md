# 技术选型 01 · 候选依赖与素材许可

核查日期 2026-12-16。仅供工程选型，尚未引入任何候选代码、二进制或笔刷。这里记录上游声明及拟采取的处理方式。浮动分支是调研依据，不能替代确定版本后的实际分发清单。Impasto 自身许可仍待项目所有者确定。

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
