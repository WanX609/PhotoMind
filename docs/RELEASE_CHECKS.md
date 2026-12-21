# PhotoMind 发行文件核验

## 桌面版 0.20.0 · Impasto 0.9.2

[Windows 与独立引擎](https://github.com/WanX609/PhotoMind/releases/tag/v0.20.0) · [Mac 预览版 4](https://github.com/WanX609/PhotoMind/releases/tag/v0.20.0-mac.4) · [发布源码](https://github.com/WanX609/PhotoMind/commit/f00b63ebadd7c69810c4a40b266d4d71d4724e5c) · [四平台无头测试](https://github.com/WanX609/PhotoMind/actions/runs/50852387206)

正式版 19 份附件，Mac 预览版 5 份。标签均指向 `f00b63e`，逐项核对过 GitHub 记录的文件大小及 SHA-256。可选的[水光画笔](https://github.com/WanX609/PhotoMind/releases/download/v0.20.0/artist.tide.pmpack)由正式版 CLI 根据手册示例生成，1,146 字节。没有打进程序。两种架构的 [Mac 构建与自测](https://github.com/WanX609/PhotoMind/actions/runs/50852319736)均通过。

| 发布前检查 | 范围与结果 |
|---|---|
| 同一支画笔 | 从[水光画笔](examples/tidelight.json)创建工具、打包、查看参数，再组合成独立工具。第二个工作区只带组合结果，拒绝越界输入后仍能落笔并撤销回原修订。用 `python check_cli.py --tools photomind` 可在解压的手册目录复测。 |
| Agent 与桌面 | Windows 便携版隐藏窗口实测工具库、试画、菜单、切换工程、手动编辑、撤销和交接。使用本地测试响应驱动 Agent 交接，不评价模型能力。另测实时绘画、人机协作插件、视频导出与崩溃恢复。 |
| 轻量化 | 101 个数据包的测试目录，基础查询无需读包。一次请求内重复 20 次调用同一工具只读取一次。MCP 仍提供 8 个入口。 |
| Windows 差分 | 在隔离目录用 0.19.0 的更新接口检查本地源。手动模式未主动检查，仅提醒时未下载，允许下载后可应用差分。更新后的 2,502 个应用文件与新便携版逐一比对一致，测试原稿及偏好保留。 |
| 限制 | Windows 程序无 Authenticode 签名。Mac 为本机签名预览版，未经 Apple 公证。Windows 最大化和还原仍偶有较长停顿，见下表。 |

**跨版本与跨进程。** 用 0.19.0 保存「鎏金勾线」工具并打包。同一修订号在两版中分别调用独立文件和包内工具，四份 PNG 完全一致，原文件未改写。另用 0.20.0 便携版运行默认 MCP 标准输入输出服务，创建、打包并组合水光画笔。仅把组合结果交给新目录的 CLI，两个进程生成的 PNG 完全一致。Windows 隔离配置下也验证了该数据包的安装、启用、停用与移除。

**无头开销。** 在同一台 Windows 机器上用两版便携包内的 `python.exe -I -B -X utf8`。关闭实时观看，固定 OpenBLAS 1 线程、Rayon 8 线程。各预热一次，随后按旧、新、新、旧顺序重复五轮，每版各 10 个独立进程。时间从创建进程前到 `from impasto import Canvas` 完成并输出第一行。再建 360 × 240 画布，填色、新增图层、画一笔并合成。内存为两个时点的进程树 USS 中位数，不代表峰值或桌面整体内存。

| 版本 | 导入完成（毫秒） | 导入完成（MiB） | 合成完成（MiB） | 默认简报（UTF-8 字节） |
|---|---:|---:|---:|---:|
| 0.19.0 | 179.25 | 19.40 | 22.75 | 918 |
| 0.20.0 | 178.73 | 19.44 | 22.79 | 993 |

两版输出像素一致。普通绘制没有载入数据包、参数约束、工具组合或 MCP 模块。`compact_reference()` 的紧凑 JSON 额外包含 29 字节的工具查询主题和 46 字节的分层交换、配色主题，未附工具详情。字节数不等同于模型 token 数。样本差距不足以说明哪版更快。

**窗口操作。** 在同一台 Windows 测试机上交替运行旧版、新版、新版、旧版。每轮测工程目录和画布各 32 次原生切换，另测 24 次标题栏按钮操作。计时到页面收到尺寸变化后的帧回调，不能代表显示器呈现时间。按 `desktop/check_runtime.py --resize --transitions 32` 采样，未打开工具库。

| 便携版 | 次数 | 中位数（毫秒） | P95（毫秒） | 最慢（毫秒） | 至少 300 毫秒 |
|---|---:|---:|---:|---:|---:|
| 0.19.0 | 176 | 19.85 | 362.2 | 479.4 | 13 |
| 0.20.0 | 176 | 20.35 | 361.3 | 497.7 | 13 |

26 个慢样本中，首次计算客户区结束到下一条窗口消息的间隔都超过 300 毫秒。样本量不足以断言两版性能相同或确定系统等待的具体原因。[计时口径与历史样本](WINDOW_PERFORMANCE.md)

## 桌面版 0.19.0 · 2026-12-21 UTC

[Windows 与独立引擎](https://github.com/WanX609/PhotoMind/releases/tag/v0.19.0) · [Mac 预览版 3](https://github.com/WanX609/PhotoMind/releases/tag/v0.19.0-mac.3) · [接入插件 0.2.1](https://github.com/WanX609/PhotoMind-Integrations/releases/tag/plugins-0.2.1) · [公开下载复测](https://github.com/WanX609/PhotoMind/actions/runs/50760872244)

两个主程序标签都对应 [c937dac](https://github.com/WanX609/PhotoMind/commit/c937dac4c3edc12405b1ce6ea897c86da686de94)。公开后重新下载正式版的 17 个和 Mac 预览版的 5 个附件，逐一比对大小及 SHA-256，均与发布前一致。独立用户环境另测了插件的 6 个附件。三个插件共 31 个包内文件与对应源码一致。

| 场景 | 验证结果 |
|---|---|
| Windows 旧版升级 | 将 0.18.0 便携包分别解压到两个临时目录，用旧版自带的更新接口从本地目录和 GitHub 正式源升级。手动模式不主动检查，提醒模式只检查，选择自动下载后能准备更新。另用 0.16.3 从本地目录跨版更新，原先开启的自动检查迁移为提醒模式。三次都在退出后应用更新，重新启动核对核心文件、更新偏好和 26 层示例原稿。未覆盖每一种旧安装或代理网络。 |
| Windows 安装与编辑 | 全新 Windows 托管环境实际安装下载的安装包，另测便携包及 Python wheel。隔离 Windows 桌面使用正式便携包检查画布、快捷键、回放、标签页、插件更新与回退、恢复、导出及人机交接。另启动 13 次检查中英日韩切换及语言包升级、停用、修复和恢复。 |
| 最大化与还原 | 在上述隔离桌面单次测试中，工程目录和画布各切换 24 次，合计 48 次的响应中位数为 11.2 ms，最高 26.5 ms。另在三幅原稿回放中切换 18 次，最高 27.2 ms，进度持续向前。计时到尺寸变化后的首个动画帧回调，未测屏幕实际显示时刻。不能据此排除其他环境的偶发卡顿。 |
| 笔刷与撤销 | 以《雾里的晚祷》《苔痕之间》《春日湖畔》为序，手动编辑测试在另一个画布落笔再切回，恢复后撤销分别用时 20.6、28.0、44.2 ms。首次使用湿油画笔分别用时 20.5、166.8、749.3 ms。大工程首次落笔仍有明显等待。 |
| 无头与接入插件 | [四平台原生构建](https://github.com/WanX609/PhotoMind/actions/runs/50757283376)均通过解压、建稿、落笔、图层简报及导出。Windows 以默认设置和关闭观看两种方式分别读写三份原稿副本，逐像素比对一致。另验 MP4 倍速导出。三个接入插件的脚本在 Windows 共用同一份引擎，通过试画、冲突拒绝、PNG、分层 PSD 和 MP4 导出。[Linux 发行任务](https://github.com/WanX609/PhotoMind-Integrations/actions/runs/50761555610)另验实际下载和首画。没有测模型能否主动选中技能。 |
| macOS 15+ | [Apple 芯片与 Intel 原生构建](https://github.com/WanX609/PhotoMind/actions/runs/50757276050)检查启动、工程读写、撤销重做、冲突保护、导出及 CLI。公开包复测另检查签名完整性、四种语言资源、CLI 和独立 Python wheel。仅临时签名，未经 Apple 公证。Windows 发行包也没有代码签名。 |

### 公开原稿渲染对照

使用[校验清单](../scripts/published.json)下载 [0.17.0 的三份可编辑原稿](https://github.com/WanX609/PhotoMind/releases/tag/v0.17.0)，用 0.19.0 的发行引擎重绘并与公开 PNG 逐像素比较。下表为存在差异的像素数。Mac 最大单通道差异为 1 级，输出与[已有的分架构指纹](../scripts/preview-render-hashes.json)完全相符，未调整容差。

| 原稿 | 图层 / 修订 | Windows x64 | Mac Apple 芯片 | Mac Intel |
|---|---:|---:|---:|---:|
| 雾里的晚祷 | 26 / 27 | 0 | 0 | 0 |
| 苔痕之间 | 15 / 9 | 0 | 2 | 3 |
| 春日湖畔 | 20 / 20 | 0 | 10 | 8 |

## 桌面版 0.18.0 · 2026-12-20 UTC

[Windows x64](https://github.com/WanX609/PhotoMind/releases/tag/v0.18.0) · [macOS Preview 2](https://github.com/WanX609/PhotoMind/releases/tag/v0.18.0-mac.2) · [日语与韩语语言包](https://github.com/WanX609/PhotoMind-Languages/releases/tag/v1.0.1) · [此次三平台公开下载复测](https://github.com/WanX609/PhotoMind/actions/runs/50686830020)

| 检查 | 范围 |
|---|---|
| Windows 语言 | 解压正式便携包，在临时资料中启动 13 次。检查中英日韩界面、实际落笔、撤销重做和导出位置。用韩语重开中文工程，检查图层名和笔触。 |
| 语言包 | 用签名的 1.0.0 升级到 1.0.1，回退，再升级。另测停用、破损、修复和卸载。详见[复现步骤](LOCALIZATION.md#检查)。 |
| Windows 更新 | 将 GitHub 下载的 0.17.0 便携版分别解压到两个独立目录。使用旧版自带的更新器，分别从本地发行目录和 GitHub 公开源升级。手动模式未主动检查，提醒模式只检查，选择自动下载后在下次启动准备更新。两份都在退出后更新到 0.18.0，保留更新偏好。 |
| 跨版更新，2026-12-21 补测 | 复制 0.16.3 便携版，保留本机发布目录作为来源。旧版找到 0.18.0，按要求下载，重启前仍能找回待应用的更新。改成仅手动检查后退出，使用更新器实际应用完整包。单独启动新版，核对核心文件、版本和更新偏好，确认未自动检查。隔离桌面上的工程目录、插件、保存、恢复与重启均通过。 |
| 无头工作 | 升级后读取《雾里的晚祷》26 个图层，检查试画、过期版本保护、撤销重做和 PNG、PSD、ORA 导出。另用干净的便携版检查中断恢复与 2 倍速视频导出。 |
| macOS | [双架构构建日志](https://github.com/WanX609/PhotoMind/actions/runs/50684951545)记录了 Apple 芯片和 Intel 的四语言窗口启动、读写、冲突保护、导出和 CLI 检查。Mac 版仅做临时签名，未获 Apple 公证。 |

以上升级均由临时测试程序调用便携版自身的更新接口，使用隔离的测试资料。未在现有用户安装上执行升级。GitHub 上发布的程序与旧版原稿、独立 CLI 按[各自的标签和校验值](../scripts/published.json)复测。桌面语言不会写入原稿。后文的逐像素数据来自首次公开的原稿与对应版本。

## 桌面版 0.17.0 · 2026-12-20 UTC

[Windows 0.17.0](https://github.com/WanX609/PhotoMind/releases/tag/v0.17.0) · [macOS Preview 1](https://github.com/WanX609/PhotoMind/releases/tag/v0.17.0-mac.1) · [发布包复测脚本](../scripts/check_published.py)

### 可复现的检查

- 从 Releases 按[固定的标签、文件名和 SHA-256](../scripts/published.json)下载。Windows 的 GitHub 托管环境运行静默安装和解压便携版，两条路径独立跑 CLI。Mac 两种架构分别解包检查签名及运行工具。再把对应 wheel 装进独立 Python 环境，重复[同一套无头操作](examples/check_cli.py)。
- [Mac 两种架构的构建与窗口检查](https://github.com/WanX609/PhotoMind/actions/runs/50663821841)包括解压后启动、已有工程、新笔触、撤销、重做、导出、其他作者抢先保存后的冲突保护。CI 没有模拟用户 Mac 上所有下载隔离策略。
- 在各平台从 GitHub 下载三个原稿，检查层数、历史和全尺寸导出。Windows 用便携包渲染。以仓库的原始 PNG 解码所得 RGBA 为准。发布脚本不从展示图生成工程。

### 跨平台结果

[逐文件测量日志](https://github.com/WanX609/PhotoMind/actions/runs/50667104592)。表格为导出后与仓库 PNG 至少相差一个通道的像素数。每个非零差异的最大绝对值都是 8 位通道中的 1。原因尚未定位到具体运算。

| 工程 | 像素数 | 图层 / 版本 | Windows x64 | Mac Apple 芯片 | Mac Intel |
|---|---:|---:|---:|---:|---:|
| 雾里的晚祷 | 2,160,000 | 26 / 27 | 0 | 0 | 0 |
| 苔痕之间 | 3,840,000 | 15 / 9 | 0 | 2 | 3 |
| 春日湖畔 | 3,840,000 | 20 / 20 | 0 | 10 | 8 |

最初要求全部平台与 Windows 展示图逐像素相同，因此 Mac 两项任务报错。继续保留那次记录。后续仍检查每个像素，明确记录跨平台差异。Mac 预览版另固定[四个已观察到的原始 RGBA 摘要](../scripts/preview-render-hashes.json)，任何新增偏差都要复核。不要据此承诺跨 CPU、色彩管理器或不同 PSD 软件之间完全一致。

[再次从公开文件复测](https://github.com/WanX609/PhotoMind/actions/runs/50667412944)已在全部三种环境通过，包含 Windows 安装程序与便携版、各平台单独安装的命令行包及上述工程。Mac 偏差按已知像素摘要逐项核验。

### Windows 更新

在隔离目录复制已有的 0.16.3 便携版，用旧版自带的更新器读取同一发布文件夹里的清单和 0.17.0 完整包。核对手动模式在启动时不检查，恢复检查后能识别新版。准备、重启前恢复待更新状态、退出后应用更新均已验证。升级后运行上述 CLI 检查，打开《雾里的晚祷》确认原稿的 26 层和 27 个版本。该试验未修改原有安装。

另从普通用户访问的 [latest 清单](https://github.com/WanX609/PhotoMind/releases/latest/download/releases.win.json)核对稳定版本、包大小、SHA-1 与 SHA-256。此项与旧版文件夹升级是两条独立测试。未在一台已有旧版安装程序的真实用户电脑上执行完整在线升级。Mac 预览发布使用独立预发布标签。
