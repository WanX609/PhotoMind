# PhotoMind CLI · 一个工程从起稿到交稿

[中文手册](MANUAL.md) · [English walkthrough](MANUAL.en.md#command-line) · [完整接口与 MCP](INTEGRATION.md) · [SDK](SDK.md)

命令行和 Python 都能独立工作。外部 Agent 可直接用一条命令读取修订号、保留原稿试画、再决定是否采用。使用桌面版无需另行配置 Python。下面命令的 `photomind` 与 `impasto` 调用同一入口。Windows 版 0.20.1 内置 Impasto 0.9.2。更改显示语言不改变命令、字段和磁盘路径。

## 选择启动方式

**不装桌面也能画。** 使用 [Codex、Claude Code 或 DeepSeek Harness 插件](https://github.com/WanX609/PhotoMind-Integrations) 时，先查找已有引擎。首次安装需同意下载。手动下载可选 [Windows x64](https://github.com/WanX609/PhotoMind/releases/download/v0.20.0/photomind-windows-x86_64.zip)、[Linux x64](https://github.com/WanX609/PhotoMind/releases/download/v0.20.0/photomind-linux-x86_64.tar.gz)、[Mac Apple 芯片](https://github.com/WanX609/PhotoMind/releases/download/v0.20.0/photomind-macos-arm64.tar.gz) 或 [Mac Intel](https://github.com/WanX609/PhotoMind/releases/download/v0.20.0/photomind-macos-x86_64.tar.gz)。从[同一发行页](https://github.com/WanX609/PhotoMind/releases/tag/v0.20.0)取得同名 `.sha256` 文件，核对后完整解压。工程保存在安装目录外。

| 场景 | 做法 |
|---|---|
| Headless 独立引擎 | 在解压目录执行 `./impasto --help`，Windows 则执行 `.\runtime\python.exe -I -B -X utf8 -m impasto --help`。后文用 `photomind` 代表去掉 `--help` 后的命令。引擎自带 Python，导出视频另需 FFmpeg |
| Windows 便携版 | 完整解压。在解压目录的 PowerShell 中运行 `.\current\runtime\python.exe -m impasto --help`。将后文的 `photomind` 换成这个命令的 `--help` 之前部分 |
| Mac 预览版 | 将应用放到「应用程序」，运行 `/Applications/PhotoMind.app/Contents/Resources/bin/photomind --help`。脚本使用这个完整路径 |
| Python 环境 | 在 CPython 3.10 及以上新建虚拟环境，选好下表对应的 wheel，执行 `python -m pip install ./下载的文件.whl`，在激活的环境里调用 `photomind` |
| 源码或其他平台 | 需要 Rust 和 Python 开发环境。[从源码安装](START.md#安装和打开)。此方式也可安装可选的 MCP 依赖 |

**Python 包**　[Windows x64](https://github.com/WanX609/PhotoMind/releases/download/v0.20.0/impasto_paint-0.9.2-cp310-abi3-win_amd64.whl) · [macOS 15+ Apple 芯片](https://github.com/WanX609/PhotoMind/releases/download/v0.20.0-mac.4/impasto_paint-0.9.2-cp310-abi3-macosx_15_0_arm64.whl) · [macOS 15+ Intel](https://github.com/WanX609/PhotoMind/releases/download/v0.20.0-mac.4/impasto_paint-0.9.2-cp310-abi3-macosx_15_0_x86_64.whl)。使用普通 CPython。pip 还会安装 NumPy 和 Pillow。已有环境可以先检查 `photomind --version`。

## 用两笔走完一轮

把 [light.json](examples/light.json) 和 [retouch.json](examples/retouch.json) 存进新的空文件夹。下面的 PowerShell 示例使用虚拟环境中的 CLI。命令行参数里的路径可以有空格，传递 JSON 用 UTF-8 文件可免去 shell 转义。

```powershell
$doc = photomind new study.photomind 480 300 | ConvertFrom-Json
$paint = photomind apply study.photomind --base $doc.revision --input light.json | ConvertFrom-Json
photomind preview study.photomind crop.png --box 160 90 320 210 --size 480
photomind diff study.photomind --without $paint.refs.beam
$head = photomind info study.photomind | ConvertFrom-Json
photomind stage-edit study.photomind option.photomind compare.png --base $head.revision --input retouch.json
```

打开 `compare.png` 查看前后与差异。主稿仍是第一版。喜欢候选时，使用原先读到的修订号执行下一段。放弃时可以直接保留候选待以后比较。不要在发生冲突后盲目换成最新修订号再写。

```powershell
photomind accept study.photomind option.photomind --base $head.revision
photomind history study.photomind
photomind preflight study.photomind psd
photomind export study.photomind study.psd
photomind export study.photomind study.png
```

命令失败时检查退出码和错误回执，停止依赖它的操作。`--base` 冲突时重新读 `info` 和 `history`，检查别人新增的内容，再保留两份或以新稿重做试画。导出存在同名文件时用新文件名。需要替换才传 `--overwrite`。

**自动验证**　在仓库根目录用 `python docs/examples/check_cli.py`。需要将 CLI 放在 PATH 中。也可以在脚本名后传入完整命令，例如 `python docs/examples/check_cli.py python -m impasto`。脚本在临时目录完成上述流程，另外核验旧修订被拒绝、撤销重做和 ORA 导出。只清理这次测试自己新建的目录。

## 接力时先看简报

从桌面版 0.19.0、Impasto 0.9.1 起，桌面包和 Headless 均支持 `photomind info study.photomind --brief`。桌面版 0.18.0 继续用 `photomind info study.photomind`。可用 `photomind info --help` 确认。

简报返回当前修订号、尺寸、印刷分辨率、活动图层、标签名和从底到顶的图层。普通图层只列 ID 和名称。分组、父级、隐藏、锁定、蒙版、剪贴及混合等非默认设置会保留。已从 `apply` 拿到修订号时可直接复用，避免为了取同一个编号重复查询。

查笔触数量时去掉 `--brief`。需要标签成员时加 `--tags`，需要最近几稿时加 `--recent 4`。当前源码可以从工程目录和版本记录回答这些查询。旧稿没有笔数索引时还会读取笔触页头。只有 `--brushes` 需要载入完整笔触。快速查询只校验所读记录，写入前仍会校验整个工程和 `--base`。

## 给其他人或 Agent 一份可编辑副本

保留原稿，另选一个新文件名。默认生成兼容格式，包含所有分支、逐笔历史、图层和撤销位置。副本不会接管原工程的保存路径。

```sh
photomind export study.photomind handoff.photomind
photomind preflight study.photomind photomind --policy compact
photomind export study.photomind small.photomind --policy compact
photomind export small.photomind compatible.photomind
```

**仅在双方都支持紧凑格式时用 `--policy compact`。** 先用 `photomind export --help` 查看是否有 `compact`。它把同一支画笔的不同不透明度分开存，笔刷印章和配方只存一次。节省多少取决于作品。旧版会拒绝读取 v2，交给旧版前用新版执行最后一行转回 v1。直接在原文件上续存会沿用它的格式。两种导出都不会覆盖已有工程，`--overwrite` 也不例外。

## 创建与复用工具

在单独的工作区放入[水光画笔](examples/tidelight.json)。第一条命令给 Agent 查看如何编写自己的画法。接下来的命令保存、查询、打包并从包里读取接口。

```sh
photomind reference authoring
photomind technique tide --input tidelight.json
photomind reference tool:tide
photomind technique tide --pack artist.tide.pmpack
photomind reference tool:tide:artist.tide.pmpack
```

把返回的 `use` 放入绘画动作列表即可调用。要看动作源码用 `photomind reference technique:tide`。工作区没有变化时，可以直接复用带修订号的调用。另见[交给画师](MANUAL.md#分享画笔)和[组合成独立画笔](KIT.md#组合后独立使用)。

安装好 `photomind` 后可在离线手册解压目录运行 `python check_cli.py --tools photomind`。脚本用临时工作区验证跨目录复用、参数边界和撤销。

## 常用命令索引

| 意图 | 命令 | 关键点 |
|---|---|---|
| 发现能力 | `reference`、`guide`、`technique` | 只查询需要的笔刷、方法或技法。具体参数用 `photomind 子命令 --help` |
| 起稿 | `new` | 明确的 `.photomind` 路径写入指定位置。只传标题时自动归档，返回实际路径。也可用 `--preset 4k`、`--ppi 300` |
| 读状态 | `info`、`history`、`tags`、`ops`、`inspect` | 先查版本、图层和标签，再小范围取操作，避免整份工程进入上下文 |
| 看画面 | `preview`、`look`、`focus`、`review`、`sample` | 优先缩略图与问题区域。`--box` 用左、上、右、下四个画布像素坐标 |
| 查影响 | `find`、`probe`、`diff`、`preview-selection` | 空间相交只说明候选笔迹。用移除某笔后的差异判断可见影响 |
| 比较方案 | `try-brushes`、`preview-edit`、`stage-edit`、`accept` | 临时预览与可跨进程保留的候选都可用，采用时核对版本 |
| 参考配色 | `apply`、`preview-edit` | 允许从参考图取色时，在同一次绘制中用 [`reference_palette`](COLOR_MATCH.md#guide-new-paint) 微调新颜料。默认使用指定颜色 |
| 接收改稿 | `import-layers`、`stage-edit` | 打开或接回 [PSD、ORA](LAYERED_EDITING.md)，也可以用已有预览和候选流程[参考图校色](COLOR_MATCH.md#adjust-a-finished-painting) |
| 写入 | `apply`、`name-version`、`undo`、`redo`、`restore` | 一组相关动作一次提交。撤销与重做也要传入当时版本的 `--base` |
| 交付 | `preflight`、`export` | [分层 PSD、ORA、色彩兼容与视频](EXPORT.md)。`--bundle` 打包交付。视频需要 FFmpeg |
| 观看或接入客户端 | `view`、`mcp` | `view` 只读查看已保存修改。安装 MCP 可选依赖后用 `photomind mcp --root 工作区`。客户端只授权专用工作区 |

## 窗口和无头模式

- 普通绘画保持默认。CLI 不会主动打开窗口，Windows 用户可在创作中途从「实时绘画」选择画布。明确离线、批处理和性能测试才在相应进程中设置 `IMPASTO_LIVE=0`。
- Windows 要从第一笔看，先移除当前终端里设置的 `IMPASTO_LIVE=0`。用 `photomind new "雨后" 1800 2400 --watch "D:\PhotoMind\PhotoMind.exe"`，把路径换成实际启动器。收到 `watch=ready` 后沿用返回的 `project`，不要再次新建。观看失败也先检查回执和已有文件。[完整接力流程](INTEGRATION.md#实时开画)
- 如需只读浏览，`photomind view study.photomind` 会启动本机查看器。按 Ctrl+C 关闭。使用 `--no-browser` 仅启动服务。不要把本机服务直接暴露到公网。
- 无需为每位 Agent 写一个新工具。长时间循环可在 Python 进程里复用 `Canvas.open(path)`，按意图划分 `with c.edit("…")`，保存后把路径、修订号、最后改动、待确认问题交给下一位。
