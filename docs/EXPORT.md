# 交付成图与可编辑文件

新建原生工程默认导出 16 位线性 sRGB 的 PSD。在 Photoshop 中保留嵌入的 `PhotoMind Linear sRGB`，可以直接显隐、调不透明度、另存和继续编辑。无需全局修改 Photoshop 的混合设置。文件会比常规 8 位大。要交给只支持传统 PSD 的应用，在桌面选「PSD 兼容版」，或使用 `--psd-depth 8`、`psd_depth=8`。旧 `--proof` 和 `proof=True` 仍可传入，取消静态对色层。

从 PSD 或 ORA 新建的工程会记住导入时的合成空间和位深。希望画师改完后仍能逐笔修改原稿，请保留原生工程，用[接收外部改稿](MANUAL.md#接回外部改稿)核对并采用返回文件。详见[实测范围和 Agent 用法](LAYERED_EDITING.md)。

浮点画面直接量化为 16 位通道，保留原生图层、独立蒙版和透明度。文件使用 [Adobe PSD 规范的 Lr16 结构](https://www.adobe.com/devnet-apps/photoshop/fileformatashtml/)，通过 [ICC.1 的单位色调曲线](https://archive.color.org/specification/ICC.1-2022-05.pdf)表达线性光。忽略 ICC 的阅读器会显示过暗。预览工具先压到 8 位再转色也可能损失暗部精度。出版时建议保留原 PSD，将合成副本转换至目标配置。

用 [《赤岸》改稿和重开对照](../experiments/reports/SALT_CAPE.md#可编辑的-16-位-psd)检查 21 个图层和 2 个蒙版。在 Photoshop 24.5 中，16 位版显隐和修改顶层不透明度后的单通道最大差均为 1/255，8 位版为 60/255。

[0.9 独立读取复验](../experiments/evidence/native-loop/wheel.json)使用站台和浮标两份真实工程，核对 12 层与 5 层的名称、内嵌预览及单层显隐。两份 PSD 和 ORA 的内嵌预览都与原图一致。psd-tools 重合成站台时每通道平均绝对差 3.39，最大 74。下文的 Photoshop 测量来自之前的样图。

继续逐笔修改请交付 `.photomind`。给 Photoshop 或其他绘图软件接手时，一并交付分层 PSD 和用来核对外观的 PNG。可直接试用同一版的[原生工程](../gallery/canopy.impasto)、[分层 PSD](../gallery/canopy.psd)与[合成图](../gallery/canopy.png)。

## 十幅风景的改稿验证

用 PhotoMind 0.13.0 导出[十幅风景](../experiments/reports/TEN_LANDSCAPES.md)的 16 位分层 PSD。在 Windows 版 Photoshop 24.5.0 中，每次只打开一份临时副本。隐藏顶层、恢复可见、把顶层不透明度改为 55%，另存为新的分层 PSD 并重新打开。验证涵盖 210 个图层和 3 个图层蒙版，包括一幅顶层采用叠加混合的作品。

- 十份均保留图层顺序、名称、显隐、分组标志、蒙版存在状态、位深和内嵌色彩配置。隐藏顶层会实际改变画面。
- 每一步用 Photoshop 生成合并副本，转换为 sRGB 8 位 PNG，与 PhotoMind 执行同样操作的结果比较。不透明度按另存文件中实际量化的值计算。三种状态的 RGB 单通道最大差均为 1/255。另存重开后的合并图与另存前逐像素一致。
- 另用 psd-tools 独立读取 PSD 中存储的合成图，和源工程的线性浮点颜色、透明度比较，单通道最大差低于 1/65535。该项只验证文件内的合成图。Photoshop 的重合成由前两项单独验证。

[逐幅结果](workflow-measurements.json)中的 `psd` 包含各项误差和显隐影响范围。测试复用[改稿与比色步骤](../benchmarks/linear_delivery.py)，仅测试默认 16 位交付。其他混合模式、调整层、第三方阅读器以及 8 位兼容版仍以实际文件为准。

## 一次交付给 Photoshop

默认输出到工程旁的「导出」目录，重名自动编号。要集中管理成品，在「设置 → 保存与导出 → 导出位置」中选择「固定文件夹」。Windows 桌面、CLI 和 Python 共用此选择。手动指定的路径优先，受限工作区内的 MCP 仍在工程旁导出。

导出平面图像时可指定像素宽高，例如 `impasto export scene.photomind cover.png --output-size 1200 800`。Python 的 `doc.export_info`、`doc.export` 与 MCP 的 `preflight`、`export` 对应 `output_size=[1200, 800]`。尺寸只应用于导出结果，保持原比例时请传入等比尺寸。

Python 可用 `doc.export(format="png")`、`doc.export(format="mp4")` 或 `doc.deliver()`，也可以继续传入完整输出路径。

桌面版在「导出 → 交付 Photoshop」选一个存放位置。程序新建同名文件夹，重名时自动加序号。里面有同一版的分层 PSD、用来核色的 PNG 和可继续改稿的 `.photomind`。交付不会切换正在编辑的工程，也不会替你保存对原工程的修改。原生工程含历史版本，发给外部人员前请确认是否要分享这些内容。

```powershell
impasto export gallery/koi.impasto Lotus --bundle
```

SDK 使用 `doc.deliver("Lotus", revision=doc.version)`。MCP 在 `export` 中传 `bundle=true`。输出为新目录，三种入口都遵守 PSD 合并策略。三份文件复用同一个版本的合成结果，三个文件全部写完才发布目录。CLI 和 SDK 不覆盖已有目录。指定的版本必须是当前版本。导出旧版或单独图层时用下方的单文件接口。

## 绘画过程视频

打开有至少两个回放步骤的工程，选「导出 → 绘画过程视频…」。在实时观看页先点「打开保存版」。导出锁定开始时的版本，之后可以继续改稿。视频只含画面，不录界面、指令或声音。**历史中曾出现而后来覆盖的画面也可能出现在视频里**，分享前请先看一遍。

- 「倍速」以当前分支第一笔到最后一笔的用时为基准，默认「原速」。思考时间计入总长，所有动作按原顺序均匀分布，不额外停留。选 2× 就把 12 分钟的创作压缩到 6 分钟。每个选项旁会显示片长。成功导出后会记住设置，快速导出沿用倍速，并按当前工程重新计算片长。
- 按 30 帧/秒取最近帧，至少保留首尾两帧。原始计时缺失、倒退、短于两帧，或原速超过一小时时，默认选用定长 30 秒。缺少计时时可按 30 秒估算倍速。长工程可选择加速到一小时以内的倍速。
- 也可选 15、30、60 秒或完整回放。定长和创作原时长会将密集笔触合在一帧。完整回放每步一帧，无法拆开的旧记录和复合编辑各占一步。定长与完整回放在片尾展示成稿 2 秒。
- 输出为 MP4（H.264、BT.709、YUV 4:2:0）。按画布方向适配 720p、1080p 或 4K 的边界，方形和竖构图也保留，界面显示实际像素。原尺寸选项的上限是横向 3840 × 2160 或竖向 2160 × 3840，奇数边补齐到偶数。历史画布尺寸变化时居中适配。透明区域默认白底，可改颜色。
- 本机需安装带 `libx264` 的 [FFmpeg](https://ffmpeg.org/download.html)，将可执行文件目录加入 `PATH` 后重启 PhotoMind。Windows 也会查找 `%LOCALAPPDATA%\ffmpeg\bin`。没有编码器时仍可保存工程、回放和导出图片。视频先在目标目录写临时文件，完成后才替换目标。可用进度条旁的「取消」终止。

```powershell
impasto preflight scene.photomind mp4 --speed 2 --resolution 720
impasto export scene.photomind process.mp4 --resolution 1080
impasto export scene.photomind preview.mp4 --speed 2 --resolution 720
impasto export scene.photomind all.mp4 --duration 0 --resolution 0 --background "#202020"
```

预检可用 `doc.export_info("mp4", speed=2, resolution=720)`，返回实际尺寸 `size`、总帧数 `frames` 和用于绘制的帧数 `motionFrames`。先看 `ready` 与 `issues`。默认 MCP 使用 `export` 加 `check_only=true`，完整模式还可调用 `preflight`。预检不生成视频。

Python 可用 `doc.export("process.mp4", speed=2, resolution=1080)`。CLI、Python 和 MCP 的 `export` 共用相同参数。倍速 `speed` 为 0.25 到 64 的数值，与固定时长 `duration` 二选一。都省略时采用上述默认策略。`duration` 可选 1 到 3600 整秒，短于 8 秒时片尾最多占四分之一。`duration=0` 为完整回放，`resolution=0` 为原尺寸（最高 4K）。通过 `revision` 选择截止版本。无需打开桌面窗口。

## 单文件导出

```python
from impasto import Canvas

doc = Canvas.open("gallery/canopy.impasto")
version = doc.version
report = doc.export_info("psd", revision=version)
if report["ready"]:
    doc.export("delivery.psd", revision=version)
    doc.export("delivery.png", revision=version)
else:
    print(report["issues"], report["merged_layers"])
```

`export_info(format, revision=..., layer=..., policy=..., background=...)` 返回预检信息。成功导出会返回相同结构。`layer` 选择隔离层或组，即使其在原工程隐藏。导出必须使用已提交版本。编码及同步完成后才替换同名输出文件，失败保留上一份文件。原生保存的同名保护仍然独立生效。

| 格式 | 输出 | 限制 |
|---|---|---|
| PNG | 8 位 RGBA，透明背景 | 已合成 |
| JPEG / JPG | 8 位 RGB，`quality=95`，范围 1 到 100 | 有透明像素时须传入不透明的 `background="white"` 等底色，有损编码 |
| WebP | 8 位无损 RGBA | 需要启用 WebP 的 Pillow，单边至多 16,383 像素 |
| TIFF / TIF | 8 位 RGBA，Deflate | 单幅合成 |
| PSD | 默认 16 位线性 sRGB，可选 8 位 sRGB、透明度、栅格图层、嵌套组、名称、显隐、层序、不透明度、常规剪贴、图层蒙版和合成预览 | 边长不超过 30,000，总文件小于 2 GiB，至多 8,000 个含分组标记的记录，层名最多 255 个 UTF-16 码元 |
| OpenRaster / ORA | 图层 PNG、层序、组、名称、显隐、不透明度、编辑锁、合成图与缩略图 | 普通层的蒙版烘焙入透明度并列入 `baked_masks`。接收方可能忽略编辑锁。剪贴及组蒙版需要显式合并 |

以上交换格式均不保留可独立操作的原生笔触、生成批次、笔刷参数、标签和历史。图层内部的笔刷与滤镜按该修订栅格化。PSD 依据 [Adobe 格式说明](https://www.adobe.com/devnet-apps/photoshop/fileformatashtml/) 独立写入，ORA 依据 [OpenRaster 文件布局](https://www.openraster.org/baseline/file-layout-spec.html) 和[图层栈](https://www.openraster.org/baseline/layer-stack-spec.html)组织文件。

### 需要确认的合并

图层级擦除依赖下方颜色，不能单独把擦除层转换成一层透明像素。默认 `policy="strict"` 返回 `ready=False` 并阻止导出。捕获 `ExportError` 可读 `error.report`。先核对 `merged_layers` 中的原因和每个受影响 ID。明确接受后可用同一修订与 `policy="merge"` 重试，合并范围是当前隔离组内从底层到相关效果及其剪贴链。上方无关层与其他组继续独立。全部内容都被迫合并时 `flattened` 为真。绘画层内部的一笔橡皮不触发整层合并。

支持的混合模式直接映射到目标格式，导出前可以预检。独立编辑器可能使用不同的混合色彩空间、透明度精度和剪贴规则。引擎支持线性或编码 sRGB 合成。极低透明度处仍有量化误差，使用其他编辑器重合成时应对照核色 PNG。

## 早期 8 位兼容版实测

在 Windows 的 Photoshop 24.5.0 打开一次性测试副本。下图从左到右是原图、隐藏树冠、把树冠向右移 24 像素且向下移 11 像素。两次隐藏树冠后背景与树干的像素差为 0。移动引起 178,384 个像素变化，旧轮廓和新轮廓外的变化为 0。原始测试 PSD 摘要未变。[原始记录](photoshop.json)

![Photoshop 对树冠移层和显隐的结果](photoshop.png)

[独立读取结果与 Photoshop 实测](handoffs.json)分别检查文件中的合成预览以及编辑器重新打开后渲染的画面。下表统计 RGBA 四通道绝对差，范围为 0 到 255。样图的合成底面不透明。

| 样图 | Photoshop 顶层数 | PSD 和 ORA 内嵌预览 | Photoshop 重合成平均差 | 99 分位 | 最大差 |
|---|---:|---|---:|---:|---:|
| 海岬 | 13 | 与原图相同 | 0.41 | 13 | 71 |
| 蓝釉与柑橘 | 13 | 与原图相同 | 0.33 | 11 | 60 |
| 末班渡轮 | 24 | 与原图相同 | 1.48 | 29 | 61 |
| 银莲花 | 12 | 与原图相同 | 0.67 | 14 | 62 |
| 锦池 | 8 | 与原图相同 | 2.63 | 32 | 73 |
| 秋叶 | 3 | 与原图相同 | 0.79 | 21 | 39 |

《莲池游鲤》（表中的锦池）有 8 个顶层条目，含 3 个组。展开后共 23 个绘画层及 4 个图层蒙版。ORA 将这 4 个蒙版烘焙在对应图层，PSD 保留独立蒙版。两者仍保留 3 个组。通过 `--bundle` 复测时，PSD 内嵌预览、核色 PNG 和重新打开的原生工程画面一致，工程可查看 52 个历史版本。Photoshop 24.5.0 重新合成后的色差与表中一致，可用 PNG 对照。

在 Photoshop 24.5.0 里继续修改这份分层文件，选中「乌金」组的「眼 · 点睛」右移 2 像素、上移 1 像素，再把同组带蒙版的「叠鳞 · 细金」不透明度设为 55%。另存新的 PSD，关闭并重新打开。23 个绘画层、3 个组、4 个蒙版及名称、顺序、显隐都保留。8 位不透明度重读为 54.9%。与修改前相比，71,348 个像素改变，两个图层范围外变化为 0。另存前和重开后从 Photoshop 导出的画面逐像素一致。见[分层另存检查](../benchmarks/photoshop.py)与[原始记录中的 layered_save](photoshop.json)。

另一个半透明测试专门检查两级组、中文名称、蒙版、隐藏层和 60% 不透明度。Photoshop 实测已通过这些属性检查。独立读取器使用 psd-tools，另测不透明像素块的强制重合成、移动和显隐。ORA 用独立的 ZIP、XML 和 PNG 解析核对，未在所有外部绘图软件逐项试用。

### 复现

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_exports.py -q
.\.venv\Scripts\python.exe benchmarks/deliver.py
```

第二条命令把六张样图的 PSD 和 ORA 写到 `.artifacts/delivery`。如 Windows 已安装 Photoshop 和 `.[photoshop]` 依赖，可显式运行 `python benchmarks/photoshop.py` 与 `python benchmarks/deliver.py --photoshop`。这两个实测入口只操作新建副本，关闭自己的测试文件，恢复对话框设置。

## 从取色到交付

Windows 本机，960 × 720，Rayon 8 线程。每种条件启动 3 个独立进程，表中为中位数，详见[九次实测](canopy-workflow.json)。可用 `python benchmarks/handoff.py --rounds 3` 重跑。

| 观察方式 | 初绘含取色 / ms | 重画 / ms | 保存、重开及重做 / ms | PNG / ms | PSD / ms | 交付总计 / ms | 进程峰值工作集 / MiB |
|---|---:|---:|---:|---:|---:|---:|---:|
| 关闭 | 73.8 | 53.6 | 74.3 | 153.2 | 58.3 | 413.9 | 127.4 |
| 请求两张画面 | 72.9 | 55.5 | 74.6 | 151.1 | 57.7 | 429.7 | 166.0 |
| 首次连接停读，另一个连接正常读取 | 71.7 | 57.3 | 74.8 | 150.0 | 56.9 | 414.3 | 165.9 |

起点为完成背景、树干及首次合成的画布。计时包含 2 次批量取色（共 5,000 点、20,000 字节）、3,000 笔、两笔高光、替换成 2,000 笔、撤销、保存、跨会话重做、再次保存和导出。每次画图会话共进入原生绘制 12 次，独立查看器的绘制另计。查看器启动约 26 ms，启动、交付后的等待及独立解码验证单列，不计入交付。停读连接直到交付才读响应头，不能据此推断长时间断网时的吞吐量。机器负载会影响小幅计时差异。

9 次结果的 RGBA 摘要一致。每次审计都找到 2,002 笔，撤销一次回到 3,002 笔。背景和树干的线性浮点通道逐像素一致，两笔高光的参数、顺序、ID 不变。PNG 和 PSD 内嵌合成图均与工程一致。试去树冠生成批次后有 154,579 个像素的 RGB 改变。这里测量 SDK 工作流，模型调用与阅读成本见[外部 Agent 试用](../experiments/reports/AGENT_TRIALS.md)。
