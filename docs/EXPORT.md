# 交付成图与可编辑文件

继续逐笔修改请交付 `.impasto`。给 Photoshop 或其他绘图软件接手时，一并交付分层 PSD 和用来核对外观的 PNG。可直接试用同一版的[原生工程](../gallery/canopy.impasto)、[分层 PSD](../gallery/canopy.psd)与[合成图](../gallery/canopy.png)。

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
| PSD | 8 位 RGB、透明度、栅格图层、嵌套组、名称、显隐、层序、不透明度、常规剪贴、图层蒙版和合成预览 | 边长不超过 30,000，总文件小于 2 GiB，至多 8,000 个含分组标记的记录，层名最多 255 个 UTF-16 码元 |
| OpenRaster / ORA | 图层 PNG、层序、组、名称、显隐、不透明度、合成图与缩略图 | 普通层的蒙版烘焙入透明度并列入 `baked_masks`。不传递锁定状态。剪贴及组蒙版需要显式合并 |

以上交换格式均不保留可独立操作的原生笔触、生成批次、笔刷参数、标签和历史。图层内部的笔刷与滤镜按该修订栅格化。PSD 依据 [Adobe 格式说明](https://www.adobe.com/devnet-apps/photoshop/fileformatashtml/) 独立写入，ORA 依据 [OpenRaster 文件布局](https://www.openraster.org/baseline/file-layout-spec.html) 和[图层栈](https://www.openraster.org/baseline/layer-stack-spec.html)组织文件。

### 需要确认的合并

图层级擦除依赖下方颜色，不能单独把擦除层转换成一层透明像素。默认 `policy="strict"` 返回 `ready=False` 并阻止导出。捕获 `ExportError` 可读 `error.report`。先核对 `merged_layers` 中的原因和每个受影响 ID。明确接受后可用同一修订与 `policy="merge"` 重试，合并范围是当前隔离组内从底层到相关效果及其剪贴链。上方无关层与其他组继续独立。全部内容都被迫合并时 `flattened` 为真。绘画层内部的一笔橡皮不触发整层合并。

普通、正片叠底、滤色、叠加、变暗、变亮、线性减淡、差值、柔光分别映射到目标格式的对应混合模式。独立编辑器可能使用不同的混合色彩空间、透明度精度和剪贴规则。Impasto 使用线性 sRGB，不能承诺外部重合成逐点相同。PSD 的半透明合成预览还存在 8 位白底消色的量化误差。没有 PSD 导入和无损往返承诺。

## 实测

在 Windows 的 Photoshop 24.5.0 打开一次性测试副本。下图从左到右是原图、隐藏树冠、把树冠向右移 24 像素且向下移 11 像素。两次隐藏树冠后背景与树干的像素差为 0。移动引起 178,384 个像素变化，旧轮廓和新轮廓外的变化为 0。原始测试 PSD 摘要未变。[原始记录](photoshop.json)

![Photoshop 对树冠移层和显隐的结果](photoshop.png)

[独立读取结果与 Photoshop 实测](handoffs.json)分别检查文件中的合成预览以及编辑器重新打开后渲染的画面。下表统计 RGBA 四通道绝对差，范围为 0 到 255。样图的合成底面不透明。

| 样图 | Photoshop 顶层数 | PSD 和 ORA 内嵌预览 | Photoshop 重合成平均差 | 99 分位 | 最大差 |
|---|---:|---|---:|---:|---:|
| 海岬 | 13 | 与原图相同 | 0.41 | 13 | 71 |
| 蓝釉与柑橘 | 13 | 与原图相同 | 0.33 | 11 | 60 |
| 末班渡轮 | 24 | 与原图相同 | 1.48 | 29 | 61 |
| 银莲花 | 12 | 与原图相同 | 0.67 | 14 | 62 |

另一个半透明测试专门检查两级组、中文名称、蒙版、隐藏层和 60% 不透明度。Photoshop 实测已通过这些属性检查。独立读取器使用 psd-tools，另测不透明像素块的强制重合成、移动和显隐。ORA 用独立的 ZIP、XML 和 PNG 解析核对，未在所有外部绘图软件逐项试用。

### 复现

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_exports.py -q
.\.venv\Scripts\python.exe benchmarks/deliver.py
```

第二条命令把四张样图的 PSD 和 ORA 写到 `.artifacts/delivery`。如 Windows 已安装 Photoshop 和 `.[photoshop]` 依赖，可显式运行 `python benchmarks/photoshop.py` 与 `python benchmarks/deliver.py --photoshop`。这两个实测入口只操作新建副本，关闭自己的测试文件，恢复对话框设置。
