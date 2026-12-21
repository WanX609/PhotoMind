# PhotoMind 发行文件核验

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
