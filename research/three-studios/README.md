# 三款绘画工具复测指南

[中文交互报告](https://wanx609.github.io/PhotoMind/) · [匿名入口](https://wanx609.github.io/PhotoMind/?blind=1#gallery) · [全部下载](https://github.com/WanX609/PhotoMind/releases/tag/study-teton-2026) · [测量协议与勘误](PROTOCOL.md) · [汇总数据](../../experiments/evidence/three-studios/results.json)

研究对象是同一视觉模型从一幅照片出发，使用各工具的原生二维接口完成可编辑作品的全过程。所有任务都由脚本驱动，不测试不同产品的人类界面。每次创作都从空白工程开始，演示画和此前正在创作的任务没有计入。

下列四栏按固定顺序展示[第一轮](../../experiments/reports/THREE_STUDIOS.md)。后两轮见[全部原尺寸成稿](../../experiments/finals/three-studios/)。

| 参考照片 · Z3lvs · CC0 | PhotoMind 0.17.0 | Arachne 0.4.0 | Klad 1.0.7 |
|---|---|---|---|
| ![大提顿山脚的谷仓](teton.jpg) | ![第一轮 PhotoMind](../../experiments/finals/three-studios/03-pm.png) | ![第一轮 Arachne](../../experiments/finals/three-studios/02-ar.png) | ![第一轮 Klad](../../experiments/finals/three-studios/01-kl.png) |

## 先复核数据，不调用模型

下载每轮各一份 `teton-rN-projects.zip` 与 `teton-rN-records.zip`，再下载 `teton-results.json` 以及控制组、图层、快照实录、重放四份 ZIP。放在同一文件夹。核对 [Release](https://github.com/WanX609/PhotoMind/releases/tag/study-teton-2026) 中的 SHA256SUMS.txt。下载目录还可以放一份独立报告。下例从 PhotoMind 仓库根目录运行，使用 Python 3.12。

```powershell
py -3.12 -m venv .venv-audit
$python = (Resolve-Path .venv-audit\Scripts\python.exe).Path
& $python -m pip install numpy==2.5.5 Pillow==13.0.0
& $python research/three-studios/audit.py D:\path\to\downloads
& $python research/three-studios/build_site.py site --standalone site/report.html
```

如需在网页中播放三轮同屏视频，请额外下载 `teton-r1-compare.mp4` 到 `teton-r3-compare.mp4` 放入下载目录。给 `build_site.py` 增加参数 `--videos D:\path\to\downloads` 后，会核对三个短片与实验 JSON 中的摘要。单文件版可以在断网时回看。四栏视频由每个阶段的真实快照等分成五秒片段，末尾再停两秒。四幅图均为相同比例，视频缩放只用于展示。

`audit.py` 直接读 ZIP 的字节和事件，校验每个文件的摘要，检查回应与落笔脚本、输入图片名、用量、费用、进程采样、四阶段画面、图像指标、匿名评委槽位和均分。它不执行作品里的脚本。发布的清单和脚本允许别人发现抄写或统计错误。记录来自本地客户端，没有模型平台的账单签章。

- 以 `01-kl` 为例。同轮记录包的 `trials/01-kl/stage4.json` 是成稿元数据。读 `file` 获得相对位置，例如 `attempt-04/art.klad`。`.klad` 是一整个目录，不能只拷贝其中的 JSON。`.photomind` 和 `.arcd` 为单文件。`stage1.png` 到 `stage4.png` 是原生输出。
- `call-*/request.txt` 是每次提交给视觉模型的文本。`stats.json` 列出图像附件的顺序，附件对应相同的 `references/teton.jpg` 和上一稿的 PNG。`events.jsonl` 记录客户端事件，`answer.json` 保存结构化创作回复。`attempt-*/source.py`、`batch-*`、`native.json`、`samples.json` 和 `frame-*` 记录每次实际执行，含失败尝试。大部分耗时字段为秒，RSS 原始单位是字节。压缩包中个人目录和会话号经过脱敏，原始工作台数据和可重建缓存不发布。
- `judging/round-N/panel-N/key.json` 可把 A、B、C 对回工具。每轮使用三次独立机器评分，作品顺序由三份成稿字节摘要的固定随机种子确定，再轮换，使每幅各占一次首、中、末位置。[完整评审问题](blind.py)和原始反馈随包保留。评委和画师使用同一模型，评审数不能当作九名不同的人。
- `teton-process.zip` 是实测执行时输出的阶段画面，时间戳在 JSON 内。每次快照展示 0.8 秒，末帧 2.4 秒，删除等待。`teton-replay.zip` 是实验后生成的细分回放。两种视频均为无声 H.264，均不计入成绩。没有录制用户屏幕或创作模型的内部思考。

跨轮统计可以直接打开 `teton-stages.csv`。每行是一幅作品的一个完成阶段。时间、调用、代码字节和费用是截至该阶段的累计值，RSS 是此前最高观测值。每幅取 `stage=4` 统计成稿，避免将四个累计值加在一起。图像指标只测当前稿与参考图，改动面积相对于前一稿。空白表示无对应测量。附上 CSV 后，`audit.py` 会对照 JSON 交叉核对。

## 可选的交互测试

在有 Google Chrome 的机器上，下载三个同屏 MP4 并按上文带 `--videos` 构建，或直接下载独立 HTML。在复核环境中安装 `playwright==1.66.0`，运行下列命令。脚本会检查四稿换图、视频播放和定位、匿名入口与各轮选择、预算滑块、键盘取景、改稿滑杆和多种显示宽度。第二个参数指定截图位置。

```powershell
& $python research/three-studios/check_report.py site/report.html .artifacts/report-screens
```

## 对应工具与安装

2026-12-20 UTC 按各自的正式版本冻结。使用 Windows 11 x64、Python 3.12.14、Node 24.14、Rust 1.100.1、FFmpeg 9.0.2。硬件见[实验记录](../../experiments/reports/THREE_STUDIOS.md)。不要安装到现有工程环境中。建议把 `$lab` 选在本地短路径的新目录。

| 路径 | 版本和来源 | 实际入口 |
|---|---|---|
| `pm-env` | [PhotoMind v0.17.0](https://github.com/WanX609/PhotoMind/releases/tag/v0.17.0)，提交 `1335276`，引擎 0.9.0 | `from impasto import Canvas`，进程内调用本地编译的 release wheel |
| `klad` | [klad-app/klad v1.0.7](https://github.com/klad-app/klad/releases/tag/v1.0.7)，提交 `49cc961`，[官方画师文档](https://github.com/klad-app/klad/blob/v1.0.7/docs/skill/SKILL.md) | 每份原生工程用 `klad apply`、`ls`、`render` 等命令，关闭遥测 |
| `arachne` 与 `arc-verified` | [AvroraCL/arachne v0.4.0](https://github.com/AvroraCL/arachne/releases/tag/v0.4.0)，提交 `9b5084f`，[原生教学](https://github.com/AvroraCL/arachne/blob/v0.4.0/manual/en/teaching.md) | 官方 Windows x64 包的 `arachne.exe` 和配套 `server.mjs`。每阶段新起本机服务和私有数据目录，按修订号画笔触，保存 `.arcd` |

```powershell
$lab = "D:\pm-study"
$rs = (Resolve-Path research/three-studios).Path
New-Item -ItemType Directory -Path $lab,"$lab\references","$lab\pm-wheel"
Copy-Item "$rs\teton.jpg" "$lab\references\teton.jpg"
py -3.12 -m venv "$lab\driver-env"
py -3.12 -m venv "$lab\pm-env"
$driver="$lab\driver-env\Scripts\python.exe"
$python="$lab\pm-env\Scripts\python.exe"
& $driver -m pip install psutil==7.2.2
& $python -m pip install psutil==7.2.2 numpy==2.5.5 Pillow==13.0.0
maturin build --locked --release -i $python -o "$lab\pm-wheel"
& $python -m pip install --no-deps (Get-Item "$lab\pm-wheel\*.whl").FullName
git clone --branch v1.0.7 --depth 1 https://github.com/klad-app/klad.git "$lab\klad"
$env:CARGO_HOME="$lab\cargo-home"
Push-Location "$lab\klad"
cargo build --locked --release -p klad-cli
Pop-Location
git clone --branch v0.4.0 --depth 1 https://github.com/AvroraCL/arachne.git "$lab\arachne"
$zip="$lab\Arachne-0.4.0-windows-x64.zip"
Invoke-WebRequest "https://github.com/AvroraCL/arachne/releases/download/v0.4.0/Arachne-0.4.0-windows-x64.zip" -OutFile $zip
if ((Get-FileHash $zip).Hash -ne "a9ff0df6effb02dc69975e332644b166ce869364c379c1bd087f1a75eff395a2") { throw "Check archive" }
Expand-Archive $zip -DestinationPath "$lab\arc-verified"
```

基准中使用两个仅供本实验的 Python 环境。Klad 与 Arachne 共用只含 psutil 的无状态脚本调度器，各自的程序、服务、存储和工程均独立。PhotoMind 另用原生 wheel 环境。两套解释器同版本。各试次的目录、Git 根、模型上下文和上一阶段输入均分离。官方分发的 Arachne 包校验值如上。实测二进制指纹供核对，源码重建受工具链和路径影响。

| 本次测量的文件 | SHA-256 |
|---|---|
| `impasto/_native.pyd` | `16340009e3a36555a4bd38028c897b70d815a34309ee8ef355c335ab82d96108` |
| `klad.exe` | `e8915c047acc6438753774dd649bbd8beb9fc402e2eb19baf4607bdbb9265b47` |
| `arachne.exe` | `9005106c7e91d6506f4c9f87a3594907fca5bb7971872ec8ad10e15b60963b4f` |

## 不使用模型，验证可编辑工程

每轮工程包中的 `START-HERE.txt` 列出三款软件各四稿的具体位置，第四稿为成稿。先核对压缩包 SHA-256。安装上面的本地软件后，可以用下列命令检查全部 36 份工程，也可以追加 `--round 1` 只查首轮。校验程序每次只取一个工程，在新的空目录里用对应工具重开、重新合成并核对全部 RGBA 像素，不执行随包发布的画师脚本。此复验与报告中的首次重开计时分开。

```powershell
& $python -E -s -X utf8 "$rs\check_projects.py" $lab D:\path\to\downloads
```

## 再画一遍

以下步骤会消耗模型用量。应在独立、最小权限的测试系统内执行，先审阅来源。模型调用使用已登录的 Codex CLI 0.171.0 原生可执行文件，需要账户有 `gpt-6.3-astra` 访问权。重新请求模型不保证生成同一策略或图像。原画只由已存的工程和 PNG 定义。

1. 顺次使用 `01-kl 02-ar 03-pm`、`04-pm 05-kl 06-ar`、`07-ar 08-pm 09-kl`。一幅完成后再进行下一幅。每个新目录只运行一次 `prepare.py`。`$codex` 请指向实际的 `codex.exe`。
2. 每阶段调用一次 `artist.py`，它只发送该软件速查、共同提示、当前稿已确认代码、最近图层摘要前 3500 字符和照片。第二阶段起附一张当前稿。模型不直接操作文件。预检时在当前环境里嵌套启动写沙箱失败，正式测量统一用只读、临时会话，让画师返回结构化脚本。这个安排把本机权限问题和绘画行为分开。
3. 先用 `review.py` 打印 AST 摘要，并阅读返回的代码。审核通过后才执行。审核工具本身不提供隔离。禁止文件、进程、网络、外部绘制、像素提取、跨稿读取与其他绕行。不要帮画师补代码。失败后把程序原始反馈交回同一试次的下一次请求，保留前一版本。每个成功阶段的 `stageN.json` 和 PNG 都由原生程序输出。模型可用 `LOOKUP` 查本地文档。每次请求都会占用上限。
4. 以 `stage4.json` 为完成标记。每次最多 12 个响应，4 个成功阶段，40,960 字节已接受创作代码。每次模型请求前核算剩余时间并设置超时。原生执行结束时复查累计活跃时间，超过 1,800 秒的结果需单列。模型调用的总时长包括启动、网络与返回，模型内部推理时长不可见。原生执行在独立进程树内测量，包含启动、脚本计算、后端、绘制、保存和原生图像输出。审核、操作者排队、评阅与后处理排除在活跃时间外。
5. 完成整轮三幅之后调用 `blind.py` 三次轮换评阅（一次命令自动运行三次）。每个位置等权，不选一张最好的画来比较。判分提示在 `blind.py`，创作提示在 [prompt.txt](prompt.txt)，引擎入口分别在 [pm.txt](pm.txt)、[ar.txt](ar.txt)、[kl.txt](kl.txt)。三份接口说明遵循各自的使用方式，长度和示例不同，可能影响选笔及用量。

```powershell
$env:PYTHONUTF8 = "1"
$env:IMPASTO_LIVE = "0"
$env:KLAD_NO_TELEMETRY = "1"
$label = "01-kl"
& $python "$rs\prepare.py" $lab $label kl

# 以下三条命令按阶段执行，每次先查看并审核代码
& $python -I "$rs\artist.py" $codex $lab $label "$lab\references\teton.jpg"
& $python -I "$rs\review.py" "$lab\trials\$label"
& $python -I "$rs\review.py" "$lab\trials\$label" --execute-reviewed

# 每幅完成后
& $python -E -s -X utf8 "$rs\reopen.py" $lab $label
& $python -E -s -X utf8 "$rs\visibility.py" $lab $label
& $python -I "$rs\recordings.py" $lab $label

# 每轮结束后，依次使用 1、2、3
& $python -E -s -X utf8 "$rs\blind.py" $lab 1 $codex

# 所有创作和评分已结束，例示汇总
& $python -E -s -X utf8 "$rs\controls.py" $lab
& $python -E -s -X utf8 "$rs\dense.py" $lab 01-kl 02-ar 03-pm 04-pm 05-kl 06-ar 07-ar 08-pm 09-kl --reviewed
& $python -E -s -X utf8 "$rs\compare.py" $lab 1 2 3
& $python -E -s -X utf8 "$rs\archive.py" $lab --round 1 --round 2 --round 3 --catalog --extras
```

`--catalog` 会更新当前仓库的实验图片和结果 JSON。复测时请在独立副本或工作树中运行，保留原始版本。相同的目录结构与软件环境可以用于另一个作者的复核。下载包不含程序安装目录、模型凭据、个人图像、工作台缓存或本机绝对启动路径。无须上传个人工程。

## 异同与测量范围

- 每次接收一份经过审阅的脚本计为一次绘画工具提交。调用模型的次数、脚本提交、文档查阅、原生 CLI 子进程与画面回视分别记录。Python 的进程内调用、批量笔触和矢量节点没有统一换算。脚本由模型自主选择，不能把这次采用的笔法外推为软件上限。
- GPU 使用 Windows PDH 进程计数器，约 200 ms 一次。进程树没有匹配读数则留空。约 20 ms 的 CPU/RSS 采样会遗漏极短进程，RSS 可能重复计算共享页。云端显卡和服务器账单不可见。每次请求用 [OpenAI 价格表](https://developers.openai.com/api/docs/pricing/) 对应短上下文费率估算，输出包含推理，不重复计费。客户端网络时间和本机负载都可能影响排名。
- [metrics.py](metrics.py) 使用白底 sRGB，Lanczos 缩放到 96 × 64。亮度 SSIM 用等权 7 × 7 有效窗口，Lab 平均色差以 D65 白点计算。纹理比在 1200 × 800 上测相邻亮度差的均方根。第三、四阶段任一颜色通道差值超过 3/255 算入改稿面积。指标完全在绘画之后运行。
- `controls.py` 使用随机种子 52994 的相同 1,000 段，每款 6 次，独立于作品打分。`visibility.py` 是补充实验。每次复制最终工程，隐藏最后一个可见层、保存、重开、恢复，对照 RGBA。PhotoMind 用 `configure`，Klad 用 `set`，Arachne 用官方工作台 [图层按钮](https://github.com/AvroraCL/arachne/blob/v0.4.0/workbench/console/public/image-document-editors.mjs) 发送的 `image/updateLayer` 操作。该入口随版本可能变化。
- 原生重开直接验证最终工程的像素。细分重放另行验证。PhotoMind 直接调用程序的历史视频导出。Klad 与 Arachne 按更小的批次重放已审阅脚本，逐阶段校验原生合成的像素，过滤连续重复帧，再用 FFmpeg 编码。视频用于演示，重放速度、切分粒度与工具实际吞吐量相互独立。
