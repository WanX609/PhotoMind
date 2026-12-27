# Python SDK · 0.9

## 纸面、积色和风格笔记

用 `print(reference("guides"))` 列出笔记，用 `print(reference("guide:watercolor"))` 只读取一条。在画室里可以关闭或修改它。也可调用 `impasto.painting_guide("graphite")`。技法包括 overpaint、glazing、hatching、wet 和 dry。名字有重叠时，`reference("wet")` 查笔刷，`reference("guide:wet")` 查湿混技法。见[提示词编辑器](VIEWER.md#绘画提示词)。

`wash` 预设在整笔结束后按局部累计覆盖率给薄涂边缘加色。把 `pooling` 从 0 调到 1 可以加强这种效果。可叠加使用 wet 和 pickup，纯推色 wet=1 不沉积新色。它近似纸上干边，不随时间扩散。可用 `charcoal` 的宽侧锋扫暗面，`pencil` 画细线，两者均可使用压感。旧画笔的 pooling 缺省为 0。使用新参数的画笔需要新版引擎读取。

## 从底稿沿色块铺笔

```python
from impasto import Canvas, reference

c = Canvas(640, 400)
c.gradient((0, 0), (0, 400), "#18456b", "#ffcb8b")
c.ellipse(430, 146, 48, 48, "#fff3b5")
c.polygon([(0, 190), (380, 310), (640, 268), (640, 400), (0, 400)], "#264346")
print(reference("guide:oil"))
ids = c.overpaint(sizes=[38, 18, 7], budget=4000, threshold=8, protect=.7, seed=5)
if ids:
    c.configure(opacity=.85)
    c.update(ids[-1], color="#f8dda2")
    c.save("sunset.photomind", feedback="preview").save("brushed.png")
```

默认读取调用瞬间的合成结果，新建并激活顶层 Overpaint。返回逐笔 ID，空白区域返回空列表且不新增图层。一次调用对应一个撤销步骤，也可在 `edit` 内和其他动作一起提交。依赖底稿，不能放进可重试的单层 batch。CLI 和 MCP 可用 apply 中的 `{"op":"overpaint","budget":2000,"as":"marks"}`。大批量返回只列首尾 ID 和总数，后续同批动作仍可引用 `$marks`。

用 `source="远山"` 只读某层或组，用 `box=(20,30,350,270)` 限制画布像素范围。有选区时直接写 `with c.selection(mask): ids = c.overpaint()`，引擎自动按选区外框取图。同时给 box 时取交集，空交集直接返回空列表。透明区域不落色。细长或分散的小块会从有效像素中补选落点，笔数上限很小时仍可能遗漏部分区域。

可选 `threshold=8` 打开自适应补笔。首轮之后，每档开始前读取实际目标层，在候选落点比较底稿和已画颜色，把笔数优先留给差距大的位置。分数取两个值中较大者（按有效透明度缩放的最大 RGB 通道差、缺失覆盖度的四分之一）。只画高于阈值的位置，阈值范围 0 到 255，越高通常笔数越少。省略时保持原先按局部对比度选点的行为，省掉中间渲染。它和 Klad 的 OKLab 阈值单位不同。

`focus=(320,70,520,220)` 只把最细一档限制在指定矩形内，粗笔仍会画到外面。只有一档时整次受限。希望每一档都不出界时用 `box` 或选区。

默认新层用固定图层蒙版保护边缘和选区，移动笔触时蒙版留在原处。也可指定已有目标 `layer=层ID`，这时每一笔单独套用选区，反复叠笔会累积颜色。用 `brush="filbert"` 选择其他笔刷。direction 是平坦区的角度，variation 是取色扰动，protect 从 0 到 1 增强局部细节保护，不保证保留每一根细线。必须保留的内容请用独立图层置顶。

sizes 为 1 到 8 个严格递减的直径，每档 1 到 512 像素。budget 为 1 到 100000 的笔数上限，平坦区域可能用不完。笔数相同的宽笔、湿笔和小干笔开销不同。种子固定可在同一环境复现，工程直接存储所有生成的路径。见[设计与来源](KLAD_STUDY.md)。

## 当场试画和采用

同一进程里可以直接接收草稿。每份候选从原稿的当前版本分出，使用一次 `edit` 合并各笔。传入旧版本的候选或中途又提交过一次的候选会报版本冲突。换人接手可改传保存的工程路径。

```python
from impasto import Canvas

c = Canvas(320, 200)
c.gradient((0, 0), (320, 200), "#614b82", "#ffb477")
v = c.version
trial = c.draft()
with trial.edit("试铺晚霞"):
    trial.overpaint(budget=400, sizes=[22, 9], seed=5)
    trial.configure(opacity=.65)
trial.review_changes(v)[1].save("sky-comparison.png")
c.accept(trial)
c.save("sky.photomind")
```

只想试一笔、看前后差别就用 `c.try_edit(lambda d: d.overpaint(budget=300))`。它返回图片，自动带上当前选区。单独创建的 `draft()` 不带选区、自动保存或观看者。

需要当场比较或交给另一个会话选稿时，把 2 到 4 个命名函数传给同一个入口。函数各自在一次独立编辑内运行，直接在 d 上作画。每个方案从同一底稿出发，传入 box 仅裁观察图。候选文件必须用新路径。未传 keep 时只返回观察图。

```python
from impasto import Canvas

c = Canvas(320, 200)
c.fill("#202d48")
c.save("art.photomind")
c.try_edit({
    "warm": lambda d: d.stroke([(70, 60)], "#ffd277", 22, brush="soft"),
    "cool": lambda d: d.stroke([(70, 60)], "#87ddff", 22, brush="soft")
}, keep="lights.photomind", box=(0, 0, 150, 120)).save("pair.png")

# 看图选稿后，可在另一进程中继续
c = Canvas.open("art.photomind")
c.accept("lights.photomind", choice="warm")
with c.edit("加一层细节"):
    c.layer("积雪")
    c.stroke("M12 80 Q45 73 100 88", "white", 3)
c.accept("lights.photomind", choice="cool", replace="warm")
c.save("art.photomind")
```

拼图按输入顺序编号，长名和非 ASCII 名可从 `image.info["choices"]` 读取。可以传 `label="车灯"`，历史中会带上总标题和方案名。交接时直接 `d=Canvas.open("lights.photomind")`，`d.summary()["choices"]` 按显示顺序给出方案名与版本 ID。`d.review_versions()` 可以重看底稿和各方案。候选工程的历史里各方案是同一版本的分支，打开时停在最后一个方案。接收时只把指定的完整编辑取回主稿，不重跑程序。主稿已更改会拒绝采用，撤销一次即可回到底稿。给回调的 d 用于绘画，回调自己写入的外部文件及全局随机源由调用者管理。

已经选过方案再换稿时，用 `replace="之前选的名字"`。需要保留带有方案索引的候选文件。程序校验共同底稿和两方案有差别的完整图层，替换后保留与方案无关的改动和后来在顶端添加的独立层或组。涉及层上又有手工改动、原有图层树已调整、剪贴关系可能改变或后来新增的标签会失效时，拒绝整次替换。按层替换可能改变该层新建对象的 ID。可先在 `d=c.draft()` 上换稿并查看 `d.look(since=c.version)`。最终显示也取决于保留层的混合和遮挡。

从[第一幅画](START.md#第一幅画)开始。想看完整的“取底色、生成、重画、保住补笔、保存、重开”流程，可以直接运行 `python examples/canopy.py`。每次都在 `.artifacts/canopy` 下创建独立目录，输出疏密两张 PNG 和保留两种状态的原生工程。

## 随版本保存插件数据

插件可以用普通绘画层保存可见内容，并把可编辑的源数据和素材作为附件放进同一次 `edit`。未安装插件时仍可查看、导出和撤销这些图层。宿主只保存不可变字节，不执行附件，也不会按其中的路径读取文件。插件需自行检查格式、版本和关联图层是否仍与源数据匹配。

```python
import json
from impasto import Canvas

c = Canvas(480, 240)
with c.edit("添加标志", base=c.version):
    layer = c.layer("标志")
    mark = c.ellipse(120, 120, 64, 64, "#166659")
    c.set_attachment("studio.logo", json.dumps({"layer": layer, "mark": mark}).encode())
c.save("logo.photomind")

# 一次只读事务内拿到当前修订和指定附件，无需解码笔迹及其他图片
base, data = Canvas.peek_attachment("logo.photomind", "studio.logo")
c = Canvas.open("logo.photomind")
with c.edit("更新标志", base=base):
    info = json.loads(data)
    c.tint(info["mark"], "#BD442E")
    info["ink"] = "#BD442E"
    c.set_attachment("studio.logo", json.dumps(info).encode())
c.save()
```

- `c.attachment_names()` 返回按名称排序的元组。`c.attachment(name, revision=...)` 读取历史版本，省略版本读取当前状态。键不存在时返回 `None`，空字节串 `b""` 也是合法内容。`c.set_attachment(name, None)` 从当前版本移除该键，早期历史仍保留数据。请勿存入密钥。
- 名称至多 128 个字符，用点分隔至少两段，每段以小写英文字母开头，可跟小写字母、数字或连字符。每项上限 16 MiB，每个版本最多 256 项、合计 64 MiB。全历史按内容去重后最多 256 MiB，附件目录共享后共计最多 262,144 个条目。超过预算会取消提交。
- `peek_attachment` 只校验定位所需的元数据和所读取的附件。实际改稿请打开完整工程，用返回的版本号做 `edit(base=...)` 检查，保存时 SDK 还会检查磁盘写入令牌。多个工作区间需要明确约定每个命名空间的用途，附件名不提供访问控制。
- 原生工程、另存副本、自动恢复和撤销保留附件。PSD、ORA 和平面图像仅交付画面或图层。**不支持附件的旧版可以查看普通图层，但用旧版重新保存会丢失附件索引**，交接可编辑原稿时请使用支持此接口的版本。

**图层来源标记（可选）**　Windows 桌面源码版识别一种索引约定。例如用 `example.svg` 保存不超过 2 MiB 的 UTF-8 JSON `{"schema":1,"records":{"logo":{"layer":"图层 ID"}}}`，再将源码存为 `example.svg.source-` 加上 `hashlib.sha256(b"logo").hexdigest()`。记录键用 ASCII。每条记录对应一个源码附件。桌面取索引名称的末段（最多 10 个字符）转成大写显示，例如 `SVG`。同层有多个来源时按索引名排序显示第一个。标记只说明索引和附件名有关联，不加载插件、不执行内容、不校验源码完整性。写回前仍须自行校验版本、绘画操作及源码。

## 连续改稿

### 换色与取色

对已确认的笔、形状和渐变可用 `c.tint(ids, "#209c93", amount=.9)`。按每个源色的灰度，在黑、目标色、白之间插值，保留原透明度、几何、笔刷和渐变位置。目标色须不透明，amount 从 0 到 1。灰度使用 sRGB 字节的 0.299、0.587、0.114 权重。湿笔拾取、后续叠色或剪贴会影响合成后的亮度。要统一成一个确切颜色可用 update，重配渐变用 recolor。

同构图参考图可用 `c.match_colors("reference.jpg", base=c.version, preview=True)` 预估校色结果。返回 `before` 和试算成功时的 `candidate`，含平均色差 `mean_de76` 和画面减参考图的 `bias_lab`。传 `amount=0` 只测量，默认 1，可选 `layer` 指定一个绘画层。去掉 `preview=True` 后，仅当合成画面的采样误差下降才写入一个版本。跨会话要保留看到的候选，见[参考图校色](COLOR_MATCH.md)。

`c.palette(box, count=6)` 返回最多 6 个常见十六进制 RGB，支持 layer 和 revision。每轴最多取 384 个样点，每通道 16 档，按不透明度总量排序，每档取接近均值的实际样点。少量细节可能被跳过。精确取色可用 sample 或 sample_many。

`ridged_oil` 的 relief 参数在纤维笔尖横截面上按载色斜率模拟左上受光，和单独计算高度的 relief_stroke 不同。仍然是一条可以 update 的路径，不提供真实体积或跨笔高程。`watercolor` 用 wicking（圆笔）调节纸面吸收在边缘造成的不规则起伏，pooling 决定收笔后的边缘积色。没有模拟水流或干燥时间。两个新参数范围都是 0 到 1，默认零，沿用旧笔刷时省略，使用这两个参数的预设文件版本为 3，需 0.9 或更新的读取器。

### 观察和定位

同尺寸的两个工程可直接对照。以另一个已打开的画布 `other` 作基准，`c.look(since=other)`、`c.find(since=other)` 和 `c.edit_report(other,within=box)` 分别回答哪里变了、目前哪些笔是新增或改过的、框外有多少像素不同。对同一工程分支，图层和笔迹用持久 ID 匹配，逐层比较属性、批次和原笔迹内容。重开文件不计入改动。相同外观若由不同 ID 画成，仍会列为源数据差异。仅调整顶层顺序时报告给出 `root_order_changed`。图层清单看整个工程，`box` 限制像素计数范围，`within` 将计数拆成框内和框外。

保存时传 `c.save("art.photomind", feedback="look", since=v).save("review.png")` 可一次看到全图、改动位置和局部前后图。默认跟父版本比较。只看不存用 `c.look(since=v, size=320)`。图上标的是原画布坐标。灰度 `mode="gray"`、五档明暗 `"values"`、水平翻转 `"mirror"` 只改变预览，`grid=50` 标出坐标。面板最长边为 size，范围 1 到 2048。

检测按合成 RGBA8 精确计数，尝试沿超过 24 像素的水平或垂直空隙拆成两处。无可见变化标为 Unchanged。全幅变化只呈现前后两张。可用 `c.look(box1, box2, since=v)` 指定关心的局部，像素计数仍指整图。不比较时可给四个框。返回的 Pillow 图像在 `image.info["impasto"]` 中包含原始框、画面差异和面板在拼图中的范围。超 4 兆像素且缩小到不足四分之一面积时使用线性预乘色分块平均。精确读色用 `c.sample`。

- `c.inspect(mark)` 的 `bounds` 是绘制范围，带选区时另有 `selection_bounds` 表示非零选区外框。要收紧旧笔触或渐变，用 `c.constrain(mark, c.silhouette("山体", only=base_shape))`。新旧遮罩相乘，保留对象 ID 和标签，支持撤销。
- `c.ellipse(..., opacity=.5)` 和 `c.polygon(..., opacity=.5)` 将颜色自身的透明通道乘以 0.5 后存入对象。图层不透明度另算。
- `c.inspect(mark) == old.inspect(mark)` 逐项比较报告字段，包含完整采样数组。位图内容和选区蒙版只凭这些字段可能无法区分。核对完整图层内容、ID 和合成像素请用 `c.edit_report(old)`。

- 复用图层用 `c.activate("远山")`。新建用 `c.layer("天光", below="远山")` 或 `above=`，继承锚点所在组。普通新层放在整组剪贴层上方，不拆开剪贴关系。绘制、批次、观察、导出和图层操作中的 `layer=` 可以传唯一层名。历史读取按当时名称查找。跨改名、重名时传 ID。
- `with c.selection(c.silhouette("远山", only=base_shape)):` 内铺渐变，只覆盖指定底形的独立渲染透明度。省略 `only` 取整层，`revision=` 可取旧版。选区是固定快照，不跟随之后的改动。
- 动笔前记下 `v = c.version`，改后用 `info, strip = c.review_changes(v)`，再用 `strip.save("review.png")` 看前后与差异。默认按全图统计、自动裁切到变化附近。显式 `box=` 限制统计与画面，`after=` 可指定结束版本。右图保留每个缩略格内最大的 RGBA 字节差，黑色表示没有超过 `tolerance`。差异大小不能判断好坏。
- 只取回若干旧笔时用 `c.restore_marks(ids, v)`。按 ID 恢复旧几何、颜色、选区与笔刷，保留当前层次、标签和其余笔迹。当前已删除或旧版找不到的 ID 会使整次操作失败。显式加 `remove_new=True` 可以删除所选 ID 中后来新增且没有标签引用的笔。湿笔、遮挡或之后的滤镜仍会影响合成结果。
- 只取回一块外观时用 `patch = c.restore_region("远山", v, box)`。从同 ID 图层读原始 RGBA8，按当前选区覆盖，透明也能替换。可在 `with c.selection(mask):` 中省略框。空选区返回 None。补片是新的像素操作，可单独删除。当前蒙版、混合模式和不透明度仍生效，需先解除透明度锁定。不能跨工程使用版本 ID。
- `d = c.draft()` 后用 `d.restore_layer_content("远山", v, base=d.version)` 从同 ID 旧层替换**整层绘制内容**。保留当前名称、蒙版、属性与层序，其他层不回退。会覆盖这一层之后的补笔，建议先在草稿比较。锁定或会丢失被标签引用的对象时拒绝。三种恢复均可在 CLI/MCP 的动作列表中使用。

- `c.review_versions([a, b, None], box=(0,0,320,240)).save("compare.png")` 按给定顺序看 2 至 6 个版本，保持相同构图和裁切。`None` 对应当前画面。一次返回一张图，不替 Agent 决定保留哪版。

## 光色和笔触

想只查某个工具，可在 Python 里调用 `impasto.reference("ribbon", "gouache", "inside")`，得到参数签名、用途、是否支持动作列表和笔刷的实际设置。CLI 用 `impasto reference ribbon gouache inside`，MCP 的 `painting_reference` 接受可选的 `topics` 名称列表。

### 沿形体排笔

只需一条中心线就能画一束顺着形体转弯的笔触。下面的笔束从窄到宽再收尖，横向颜色从暗到亮再转暗。所有笔触都有自己的路径、压力、随机种子和 ID。

```python
from impasto import Canvas

c = Canvas(320, 240)
c.layer("布料")
c.ellipse(160, 120, 145, 90, "#4d293f")
with c.inside("布料", feather=2):
    folds = c.ribbon("M25 100 C88 15 178 227 300 120",
                     [0, 45, 60, 35, 0],
                     ["#4e2843", "#b64e50", "#ec936e", "#8f354d"],
                     brush="gouache", count=12, seed=19)
    c.update(folds[7], color="#ffbd8c")
info, strip = c.review_changes()
```

- `width` 是沿中心线等弧长分布的整束标称宽度，单位像素。可传单个数，也可传 1 至 256 个宽度值。实际覆盖还受笔尖、收锋和压力影响。横向调色板在从左往右走笔时由上到下排列。急转弯处外侧笔线可能交叉，可减小宽度或拆成两段。
- `count` 控制独立笔触数，`irregularity` 控制小幅横向偏移与笔压差异，范围 0 至 1。只给单次排笔加遮罩也可直接传 `inside=对象ID或层名`。适用于 CLI 和 MCP 的 `ribbon` 动作。
- Python 的 `with c.inside(source, layer=None, feather=0):` 取来源层或单个对象的透明度快照，叠加已有选区，临时激活目标层。默认在来源层落笔。羽化仅向内，过窄形状会消失。退出后自动恢复之前的目标。它约束新增笔触，不限制 `update` 或 `delete`。独立调用产生一次可撤销修改，也可放进已有的 `edit` 中。
- `silk` 适合收尖的细笔，`gouache` 带同层湿混。在 `0 < wet < 1` 且笔尖沾到已有颜色时，`pigment` 控制从线性光混合到先开平方再混合、最后平方的过渡。它是压低混色亮度的近似，未模拟光谱。默认值为 0，旧工程不变。新增笔刷设置需要重新构建原生模块。
- `c.review_changes()` 默认比较当前稿与前一稿。处于 `edit` 中时，比较进入事务前与当前预览。`c.review_versions()`、CLI 和 MCP 的 `review` 省略版本列表时对照最近两到三稿。`c.recent_versions()` 沿当前分支查找图层树或内容有变化的版本，跳过单纯切换目标层、改标签的记录。它不渲染来判断画面异同，图层改名也算一稿。可显式指定历史版本，撤销记录不变。

### 渐变与调色

用 `c.shade(start, end, stops)` 创建一个可调色对象。色标可写成等距颜色列表，或从 0 到 1 严格递增的 2 至 256 个位置与颜色对。颜色用 CSS 或 RGB、RGBA 字节，内部在预乘透明度的线性光空间插值。普通渐变在两端外延续端点颜色，光晕请把末端透明度设成 0。

```python
from impasto import Canvas

c = Canvas(320, 200)
body = c.ellipse(160, 100, 100, 72, "#664456")
s = c.shade((90, 46), (184, 150), [(0, "#ffdf96"), (.48, "#bd5549"), (1, "#52284c")],
            inside=body, grain=.08, seed=7)
g = c.shade((108, 66), (174, 68), ["#fff9dda0", "#ffd18d00"],
            radial=True, aspect=.43, smooth=True, inside=body)
c.recolor(s, ["#ffecaf", "#dc775c", "#512c4c"])
c.broken_stroke([(92, 68), (120, 53), (159, 47)], "#fff1b6", 4, length=16, spread=2)
```

- `inside` 接受单个绘制对象 ID、图层 ID 或唯一层名，取当下独立渲染的透明度，叠加当前选区。默认在来源层顶端追加，可用 `layer=` 指向另一绘画层。它会覆盖同层重叠内容，蒙版也不会跟随后续形状变动。省略时使用当前绘画层及选区，无选区时影响全画布。
- 径向模式以起点为中心，终点指定半径方向和长度，`aspect` 是垂直半径与该半径之比。可用 `c.recolor(g, smooth=True)` 原位软化光晕边缘，采用逐通道单调分段三次插值，两端斜率为零。默认分段线性。`grain` 从 0 到 1 调亮度颗粒，锚定画布。旧双色渐变也可用 `recolor` 转成新对象，保留 ID 和原有层序。
- `broken_stroke` 沿一条开放路径落下多笔，`length` 控制平均分段长度，`spread` 控制横向偏移，单位均为像素。返回独立的笔触 ID，可单独移动、删除或换笔。CLI/MCP 的动作列表也支持 `shade`、`recolor`、`broken_stroke`，`inside` 可引用同次操作的 `$别名`。
- 新建的 `oil`、`filbert`、`dry` 默认用 `shape="fiber"`。它按笔宽限制刷毛密度，平滑毛束之间的载色变化，给笔印间距加入可复现的扰动。旧工程保留原有笔尖，旧脚本如需旧采样可显式传 `shape="bristle"`。新渐变与新笔尖需要更新后的原生模块，老版本无法读取这些新操作。

## 坐标、颜色与读回

- `Canvas(width, height, tile_size=128, parallel=True, cache_mb=512)` 初始带一层透明画布。单边 1 至 32768 像素，总计不超过 134217728 像素。分块边长为 16 至 1024 之间的二次幂。缓存预算不限制历史、用户持有的快照、输入资源和临时缓冲区。
- 左上角原点，X 向右、Y 向下。正角度在画布上顺时针。像素 `(i,j)` 的中心为 `(i+0.5,j+0.5)`，点采样向下取整，整数矩形为左闭右开。
- CSS 颜色、三或四个字节均可作输入。计算使用预乘 Alpha 的线性 sRGB 浮点值。`read()` 输出直通 Alpha 的 sRGB 字节，`read(linear=True)` 输出直通 Alpha 的线性 float32。二者都是只读 NumPy 数组，形状 `(height,width,4)`。`c.copy(box)` 返回可写副本。
- `sample` 适合一个点。要检查一小片区域的多个点，用 `c.sample_many(points, layer=..., revision=...)`。还可指定 `only` 或 `without`。引擎按坐标范围计算颜色，湿笔会回溯取色来源，必要时重绘整层。若要反复读取同一张快照，先取 `s = c.snapshot()`，再调用 `s.sample_many(points)`。`c.sample` 在事务内能看到此前的落笔，`s` 的颜色一直不变。`layer=` 选择隔离层或组，包含自身蒙版和不透明度，忽略外层合成及自身显隐开关。
- `c.view(box, size=(w,h))` 允许嵌套 `crop`。`size` 传单个整数时保持长宽比。`to_canvas`、`to_local` 均保留小数。`v.sample` 默认取源像素，`filtered=True` 取与 `v.image()` 相同的缩放结果。`v.stroke` 和 `v.polygon` 以视图点为输入，笔宽仍为画布像素。视图自己的连续写入会更新写入版本，观察图保持固定。其他提交、撤销或过期历史视图会触发 `ConflictError`，重新观察后再决定操作。
- `before.changes(after, box=None)` 返回变化像素数、画布坐标中的最小包围矩形和最大单通道差，无变化时 `bounds` 为 `None`。`before.diff(after)` 返回逐通道绝对差数组。两项都以 RGBA8 计量。`c.snapshot(without=ids)` 可临时去掉一笔或多笔来比较，不改变图层、锁、标签与历史。

### 检查平移后的细节

<!-- quick links -->
[绘画速查](QUICK_PAINT.md) · [改稿速查](QUICK_EDIT.md)

`operations(layer, details=True)` 返回点数、首尾坐标、选区标记及适用的颜色和笔宽，无需展开全部采样。`inspect(id)["points"][:, :2]` 统一读取笔迹中心线、多边形顶点、渐变两端或位图的原点、右上、左下三个定位点。滤镜返回空点列。原有 `args` 与笔触的七列采样仍可用。

若要查散在不同层上的同一色系，试 `q=c.find(box,hue="red",limit=16)`。按原始 RGB 的 HSV 色相与目标色在色环上的最短距离筛选，`tolerance` 默认 15 度，范围 0 到 180。RGB 最大与最小通道差小于 12 的近灰色不匹配。`hue` 和 `color` 二选一。默认 `color` 按源 RGB 精确匹配，容差单位为通道字节。二者都不会识别物体或反推出正确选区。先用 `print(q)` 或 `c.preview_selection(q,box=box)` 查看 1 到 16 个候选。

`q=c.find(box,layers="ink",size=[1,8],limit=12)` 由上往下找可编辑层的笔迹和多边形，省略 box 查全图。默认按包围盒相交筛选，包含跨界和被遮挡的对象。可组合 kind、原色 color（各 RGB 通道容差 tolerance）、直径 size、源 alpha 乘笔刷不透明度 opacity（均为闭区间）、笔尖 shape、预设 brush（忽略笔刷不透明度，其他参数须一致）。`print(q)` 用行号代替长 ID，`q.ids[i]` 对应 `q.rows[i]`。

加 `since=v` 只查相对旧稿新画或改过参数的对象，按**当前**位置查。已删除、仅图层属性改变的笔不会列出。可用 `c.read(only=ids)` 或 `c.read(without=ids)` 单独核对。

`visible=True` 会逐个临时移除候选并重渲染，返回合成后框内有差异的项、变化像素数及最大通道差。不搜索包围盒外通过滤镜间接影响框内的笔。每次最多检查 32 个候选，普通查询最多 512 个。q.checked 是本页检查数。保持同一版本和条件，以 `offset=q.next` 继续直到 next 为 None。

`c.update(id,path=points)` 原位换多边形或笔触路径，保留 ID。笔触指定 `preserve_channels=True` 时按采样序号比例插值旧压力、时间、倾角和旋转，显式输入的通道优先。默认按新路径初始化。删除有标签引用的对象须用 `c.delete(ids,detach=True)`，同步移除相应引用和因此变空的标签，可一起撤销。

```python
from impasto import Canvas
c = Canvas(320, 200)
c.fill("navy")
with c.selection((100, 30, 180, 140)):
    ids = [c.stroke([(140, 20), (140, 150)], "ivory", 42)]
before, boat = c.snapshot(), c.snapshot(only=ids)
c.transform(ids, translate=(-48, 0))
assert boat.changes(c.snapshot(only=ids), translate=(-48, 0), tolerance=15)["count"] == 0
assert before.changes(c.snapshot(), within=(40, 20, 190, 160))["outside"] == 0
```

`only` 只重放指定操作，保留原图层结构和绘制顺序。它与 `without` 互斥。`c.read(without=["提箱", mark])` 临时隐藏整个层或组并去掉一笔。按所看版本解析笔触 ID、图层 ID 或唯一层名，笔触 ID 优先。省略底色、剪贴底层或湿混来源可能改变效果，仍应另外比较全图。

`translate` 将旧快照按整数像素平移后与新快照比较，空白处补透明，越界裁切，采用预乘 RGBA8 以减弱近透明边缘的色差。省略时按直通 RGBA8 比较。仅统计差值大于 `tolerance` 的像素，默认 0。`max_delta` 始终报告实际峰值。示例阈值可按画面调整。

CLI 可用 `ops --details` 和 `diff --before REV --only ID1 ID2 --translate -48 0 --tolerance 15`，MCP 的 `operations` 和 `changes` 支持同名参数。SDK 的 `image`、`view`、`sample` 和 CLI、MCP 的预览与取色也支持 `only`。取色时重新传入 ID，预览坐标框只负责定位。

### 用同一条轮廓勾线、选区和排笔

`geometry.path` 将单段绝对坐标 M、L、Q、C、Z 转为点列。曲线每段默认 16 步，可以传 `steps`。不解析 SVG 文件、相对命令、弧线或多个子路径。点列可以用于笔触、套索或平涂。工程只保存落笔结果。

```python
from impasto import Canvas, geometry

c = Canvas(320, 260)
edge = geometry.path("M160 25 C118 20 140 88 90 126 Q40 223 152 232 C270 238 243 152 209 112 Q182 78 179 38 Z")
rows = c.brush_fill(edge, "#833420", 22, end_color="#ffee80",
                    direction=67, bend=23, pitch=5, brush="oil", seed=8)
with c.selection(c.lasso(edge)):
    c.stroke([(153, 66), (133, 110), (99, 147)], "#fff3b9", 27, brush="satin")
c.stroke(edge, "#632c14", 2, brush="pencil")
assert all(m["kind"] == "stroke" for m in c.operations())
c.export("fruit.png")
```

- `c.lasso(path, feather=0)` 自动闭合轮廓，按奇偶规则返回与画布等大的只读 uint8 蒙版，不向历史写入操作。可传给 `selection` 或图层蒙版。羽化半径为 0 到 256 像素，非零时边界向两侧扩散。
- CLI、MCP 和 Python SDK 的 `stroke`、`erase`、`polygon`、`brush_fill` 可直接给 `path` 传上述路径字符串。需要自己处理点列时也可用 `geometry.path` 转换。
- `c.brush_fill(path, color, size=24, ...)` 沿 `direction`（从右向下顺时针角度）逐行绘制。`pitch` 为相邻行间距，默认笔径的 38%，最小 0.25 像素。正的 `bend` 使行中点向行进方向的右侧弯曲，单位是像素。`end_color` 在各行之间按 RGBA 字节插值，缺省用单色。`angle` 仍表示笔尖角度。最多 16,384 行。
- 返回按落笔顺序排列的稳定 ID，支持批次、单笔修改和一次撤销。JSON 操作也支持 `brush_fill` 和预览框。图形轮廓只作选区，工程没有额外底色块。干笔、透明度或大间距会露底，羽化边缘可随反复叠色加深，湿混仍会读周边颜色。希望单色完全覆盖时直接用 `polygon`。

### 从一个像素找到可改的笔触

只需比较一个像素时，用 `c.sample(x,y,without=id)` 观察拿掉该笔后的颜色。也可传多笔 ID 或指定 `revision=旧版本`。试去只影响这次读取，不改变工程。`python examples/trace_eye.py` 展示了无需预先知道标签的做法。

1. 先按点查询各层的 `operations(layer, box=(x,y,x+1,y+1))`。包围框可能比真实笔迹大。
2. 依次忽略候选操作，筛出会改变当前合成颜色的对象。颜色相同或被完全挡住的笔迹可能没有独立影响。两笔完全重合时，单独去掉其中任意一笔都可能看不出差别。
3. 选定目标后用 `snapshot(without=...)` 检查组合效果。对实际修改前后的完整快照调用 `changes`，检查目标区域外的变化。涂抹和模糊会把颜色传到笔迹原范围以外，必要时扩大查询范围或直接传入相关 ID。

逐个试去的开销随候选数增加。可先缩小图层范围，或直接比较一批笔触。引擎不会在落笔时自动执行这项检查。

可以直接用 `c.probe(x, y, layer=None, limit=32, offset=0)` 完成上面的候选试去。`layer` 只限制查找范围，判断依据仍为最终合成色。返回 `tested` 中的 `changed`、`without_rgba` 和下一页 `next`。间接影响可能来自候选框以外。

### 先试画再决定

`c.draft()` 从当前提交创建独立画布，复用不可变历史和写时复制图块。它继承图层、标签、操作 ID 和撤销位置，有独立的修订、缓存记录和文件归属。临时选区、自动保存与查看器仍属原会话。可以丢弃草稿或另存新工程，不会覆盖原文件。

只需交付另一份可编辑工程时，直接用 `c.export("copy.photomind")`。当前源码默认写 v1，`c.export("compact.photomind", policy="compact")` 写 v2。它们都要求新文件名和已提交的完整画布，保留历史及笔触编号，不更改 `c.save()` 的目标。可先调用 `c.export_info("photomind", policy="compact")` 查看 `project_format`。给旧版使用时请先[导回 v1](CLI.md#给其他人或-agent-一份可编辑副本)。

```python
from impasto import Canvas

c = Canvas.open("gallery/summer.impasto")
base = c.snapshot()
proposal = c.draft()
dot, flare = proposal.tags()["高光·近眼"]
with proposal.edit("移动并缩小高光"):
    proposal.update(dot, size=18, color="#fff0ad")
    proposal.transform([dot, flare], translate=(-21, 9))
impact = base.changes(proposal.snapshot(), within=(610, 600, 905, 829))
assert impact["inside"] == 1179 and impact["outside"] == 0
assert c.version == base.version
```

`changes(..., box=...)` 限定统计范围。`within=...` 在统计范围内另计目标框内外的变化。它检查当前合成的 RGBA8，隐藏层改动、未跨过量化阈值的浮点变化和标签调整可能没有视觉差。需要检查对象级改动时另行比较图层和操作。

## 画笔

`stroke` 和 `strokes` 接受内置笔刷名称或不可变的 `Brush`。`from impasto.brush import preset_names` 后用 `list(preset_names())` 查看全部名称，不必构造笔尖。`Brush.preset("fan")` 只加载所需预设。`from impasto import PRESETS` 仍返回包含全部 `Brush` 的字典。桌面顶部的画笔菜单可以用中文或英文名搜索这些预设。见[笔刷图谱](../gallery/brushes.png)。

另有两支内置笔刷。`satin` 使用带偏心亮脊的柔边笔尖，随走笔方向转动，适合布料折光。用 `secondary` 给另一侧加色。反向落笔会交换亮暗侧。`glaze` 单笔不透明度上限为 36%，适合分笔叠加天空和阴影。运行 `python examples/harbor_brushes.py .artifacts/new-swatches` 生成下图。从上到下为 filbert、satin、glaze，左列单色，右列双色。

![三种笔刷的同轨迹对照](../experiments/evidence/harbor/swatches.png)

```python
import numpy as np
from impasto import Brush, Canvas, geometry

c = Canvas(720, 400)
weave = np.array([[255, 119], [158, 235]], dtype="u1")
brush = Brush.preset("filbert", secondary="#fadd8e", bristles=36)
brush = brush.with_texture(weave, strength=.6)
path = geometry.cubic((62, 320), (286, -130), (418, 525), (648, 72), steps=120)
pressure = np.sin(np.linspace(0, np.pi, len(path))).clip(0, 1)
mark = c.stroke(path, "#184444", 112, brush=brush, pressure=pressure, seed=8)
c.update(mark, pressure=pressure ** .6, secondary="#fa9971")
brush.save("linen.brush")
c.export("ribbon.png")
```

| 控制项 | 用法 |
|---|---|
| 输入 | 每点 2、3、4、6 或 7 列，依次为 x、y、压力、时间秒数、倾角 X/Y、旋转度数。压力在 0 至 1，倾角分量在 −1 至 1。缺省压力 1，时间步长 1/120 秒。单笔可以用 `pressure`、`time`、`tilt`、`rotation` 传标量或逐点值 |
| 笔尖 | 直径 `size` 为 0.01 至 4096。`aspect` 短长轴比，`angle` 方向，`follow` 跟随路径，`hardness` 硬度，`spacing` 是笔印间距与直径之比 |
| 动态 | `pressure_size`、`pressure_flow` 分别控制压力作用到直径和流量的强度，`pressure_gamma` 改曲线。`velocity` 让快速运笔变细，`tilt` 控制倾斜响应，`taper` 给两端收笔 |
| 颜料 | `flow` 逐印叠加，`opacity` 限制整笔覆盖。`secondary` 在笔尖短轴另一侧装入第二种 RGB 颜色。`depletion` 控制沿程衰减，`variation` 改变亮度。`wet` 从已有颜色混入，`pickup` 控制更新速度，只读本层此前的画面。湿笔为数字混合，未模拟真实颜料厚度 |
| 纹理 | `grain` 纸纹，`bristles` 毛束数，`tips` 多头，`scatter` 散布，`jitter` 随机缩放和角度变化。`seed` 为 32 位无符号整数，批量调用按顺序递增并回绕 |
| 轨迹 | `geometry.cubic`、`ellipse`、`resample`、`smooth`、`transform` 生成二维点列。`c.bezier(p0,p1,p2,p3,...)` 直接画曲线。路径落笔后记录实际采样点 |

**导入与复用**。`Brush.from_tip("tip.png", invert=False)` 接受图像、路径或 uint8 数组。有透明度时取 Alpha，否则转为灰度。白色沉积颜料。`brush.with_texture(image, strength=.7)` 按画布坐标平铺纸纹。单张笔尖或纹理最大 4096 × 4096。`Brush.load` 读取自有预设。两种像素资源都会内嵌原生工程，源路径可以移除。

`import_myb("brush.myb")` 读取 MyPaint JSON 的部分基础值。检查 `result.unmapped` 和 `result.fidelity` 后再使用 `result.brush`、`result.diameter`。不保证动态曲线、散布和拾色与原生 MyPaint 一致。尚未支持 ABR 或 Krita 预设。导入第三方笔刷前需要确认素材本身可被嵌入和交付。

单笔 `stroke` 的点列允许混用 XY 和 XY 加压力，缺省压力为 1。带时间等其他列仍要统一宽度。颜色字符串 `rgba(214,186,104,0.30)` 支持小数透明度，整数仍按字节解释，全不透明用 `1.0` 或 `255`。

## 沿曲面铺色和局部修形

两条开放曲线按相同方向提供，比如瓷瓶从口到底的左右边缘。引擎按各自弧长对齐，保留两侧折点，在中间插入过渡笔触。它不会推断三维形状。方向相反或边界交叉可能让笔触扭结。需要精确实底时可先用同轮廓铺色。

```python
from impasto import Canvas

c = Canvas(160, 160)
a = "M55 16 C65 66 6 62 48 142"
b = "M105 16 C95 66 154 62 112 142"
rows = c.flow_fill(a, b, ["#10375d", "#89cbea", "#276695", "#081f3c"],
                   12, pitch=3, brush="oil", seed=5)
v = c.view((10, 50, 90, 130), size=240)
c.push(rows, center=(38, 90), delta=(-7, 3), radius=32)
v.compare().save("shape.png")
v = v.refresh()
```

- `flow_fill` 接收两个 M/L/Q/C 路径或点列。颜色表是跨笔触的 1–256 个等距色标，按行中心取色。间距依据两轨最宽处，收窄处会密集叠色。默认笔刷为 filbert，可用 `feather`、`wet`、`pickup` 和已有笔刷选项。超过 16,384 行或一百万个采样点时需简化曲线或增大间距。
- `v.compare()` 左侧保留观察时的图像，右侧取当前合成，`v.refresh()` 获取同框新视图。两者都能指定 `layer`、`revision`、`only` 或 `without`，原视图的筛选条件不会自动继承。比较不会解除旧视图的写保护。也可以用 `v.brush_fill` 在局部坐标中排笔。
- `push(ids, center, delta, radius)` 对笔触中心线、多边形和随笔保存的选区一起做局部推移，保留 ID、压力和笔径。拖动距离最多为半径的一半，较大位移可以分次做。保存的选区会重新采样，画布外的选区会裁掉。笔刷覆盖、湿混及后续合成可能影响圈外像素。位图、渐变、滤镜和图层蒙版不参与变形。撤销可恢复原始数据。
- CLI/MCP 的 `flow_fill` 接受 `frame`，两条轨道的位置按预览换算。`push` 使用原画布坐标，只能在普通编辑中调用。

- `c.blend_edge(path, size=16, reach=8, pitch=4, strength=.6, pickup=.22)` 沿同层两色交界线交替向两侧做短距离湿混。路径用开放点列或 M/L/Q/C 数据。reach 是单侧距离，pitch 是间距，pickup 越高越快换成当地颜色。只会采样目标层，透明空层不会混到下方颜色。返回普通笔触 ID。
- `f = c.filter("contrast", 1.1)` 后可用 `c.tune(f, 1.04)` 在原位置调参。保留 ID 和原选区，后续高光不会被一起调色。它只作用于该图层此前的内容，不支持跨层调整。

## 分阶段保存、观察和改稿

需要人接管时，在关键阶段显式 `save`，或用 `autosave(path)` 让每次提交都落盘。启用协作后，桌面端发出的停止请求可使当前写入方收到 `impasto.DrawingStopped`。此时结束这轮写入，保留最后保存版。等交接完成，再用 `Canvas.open` 读取对方交回的工程。无头创作保留实时连接的默认设置，无须打开桌面或安装插件，用户可在绘画途中加入。仅在明确要求离线、批处理或性能测试时为该进程设置 `IMPASTO_LIVE=0`。跨工作区交换画法可用 `TechniqueBook.pack` 和 `install_from_pack`。[纯画法包](KIT.md#跨工作区分享工具)可供桌面和无头 Agent 共用。

正常退出时，有观众的进程会尽量送达最后一次预览。大工程仍在渲染时，根据进度最多等待 90 秒，渲染连续 12 秒无进展会停止等待。强制终止进程可能中断预览，已成功保存的工程仍可打开。若没有观看者，无需另外启动发送线程。

- 每轮用 `with c.edit("调整手部轮廓"):` 记录一条可撤销历史。退出后 `c.checkpoint("art.photomind")` 保存工程，再原子更新同目录的 `art.preview.png`。可指定第二参数为预览 PNG 路径、`max_side=640` 和局部 `box`。预览写入失败不撤销已经保存的工程，最终全尺寸成图用 `c.export("art.png")`。
- `c.review_layer("黄梨", box=(320,270,620,550)).save("review.png")` 并排返回合成图、单层、隐藏该层后的合成。用 `c.transform_layer("黄梨", translate=(0,14), ids=[glint])` 一次平移绘画层所有对象与额外选定的高光。接受图层 ID 或唯一层名，不自动判断相关性。图层蒙版固定；遇到滤镜等不可变换的内容时整次失败。
- `c.mesh(ids, box=(0,0,120,120), offsets=grid)` 用 3×3 至 32×32 的位移网格调整笔触、多边形和随笔选区。grid 按行列给出每点的 (dx,dy)，外圈固定为零。过陡的位移会被拒绝，可改为多次小幅移动。长线会补点，保留笔径和 ID，撤销可还原。位图和渐变不支持。
- `a = c.adjustment("色调","saturation",.8,opacity=.7)` 在当前根栈顶增加实时调整层，不改变绘画目标。可指定 `parent` 限制在某组，或用 `mask` 限制范围。支持与 filter 相同的五种效果，用 `c.tune(a,.95)` 调参，`c.configure(a,visible=False)` 隐藏。仅对同栈下方的合成生效，不能作为剪贴底层。单独观察调整层是透明画布。含调整层的工程需要新版读取，PSD/ORA 严格导出会提示冲突，`policy="merge"` 烘焙受影响的下方图层。效果在 8 位显示空间处理，大画布采样可能需要重新合成。
- `brush="scumble"` 用低流量、较软的鬃毛边缘轻擦底色，适合断续的反光、薄雾和物体转面。

## 分层与图像操作

- `group(name,parent=...)` 与 `layer(name,parent=...)` 返回 ID，只有新建绘画层时自动切换目标。`activate(id)` 切换目标，`move_layer(id,parent=None,index=0)` 移到底部，`remove_layer(id)` 连同子层一起移除。
- `configure(id, name=..., visible=..., locked=..., opacity=..., mode=..., mask=..., clip=..., alpha_lock=...)` 可只传需要改变的字段。祖先锁同时保护子层。蒙版是等尺寸 L 图、布尔或 uint8 数组，`None` 移除。剪贴层与紧邻下方的非剪贴兄弟层先独立合成，保留其透明轮廓。剪贴擦除只作用于这一组。锁定 Alpha 只约束后续落笔。
- 层和笔触都可用 `normal`、`multiply`、`screen`、`overlay`、`darken`、`lighten`、`add`、`difference`、`soft_light`、`erase`。组按隔离方式合成。没有 Photoshop 的穿透组及全部混合选项。
- `with c.selection((x0,y0,x1,y1)):` 或带灰度蒙版限制新操作。嵌套时相乘，原始选区会随操作保存。`c.flood(x,y,color,tolerance=0,source=snapshot)` 以各 RGBA8 通道与种子点的最大容差选取四连通区域。默认读当前合成，可传隔离层快照。`s.region(x,y,tolerance=...)` 只返回选区。
- `fill`、`gradient(start,end,color1,color2,radial=False)`、`polygon`、`ellipse` 产生可寻址操作。`c.write(array,xy,replace=False)` 接受 Pillow 图像或 RGB/A 字节数组。默认叠加，`replace=True` 会用源透明像素覆盖目标。`paste` 是叠加写入。`filter(kind, amount)` 在当前层追加可删除的亮度、饱和度、对比度、锐化或模糊效果，对应 `brightness`、`saturation`、`contrast`、`sharpness`、`blur`，目前在 8 位显示空间计算。
- `inspect(id)` 返回对象详情。`update` 可改笔触或色块颜色。`transform(ids, translate=(dx,dy), scale=(sx,sy), angle=deg, origin=(x,y))` 先缩放、再旋转和移动。轨迹直径不跟随缩放。位图保留源像素，按组合变换重新采样。`duplicate(ids,layer=...)` 返回新 ID，`delete(ids)` 删除操作。
- 变换默认带走对象绘制时保存的选区。要沿用旧版固定在画布上的裁切效果，传 `move_selection=False`。整数平移保留选区字节，其他变换双线性采样。每次变换会裁掉画布外的选区，需要恢复时请撤销。当前临时选区与图层蒙版不动。纸纹、湿混等依赖画布位置或底色的效果仍可能变化。
- `operations(layer,box=...,batch=...,limit=...,offset=...)` 按绘制顺序查找，包围框是保守候选，不能证明对最终像素有贡献。`tag(name,ids)` 可关联不同层的操作，用空列表解除引用。未解除的引用会阻止删除或替换。

## 重跑与保存

普通调用各记一条历史，`with c.edit("说明", base=version):` 可合并。`with c.batch("名字", layer=lid) as b:` 只在一层追加绘图，内部可以多次读图。批次与普通事务不能互相嵌套。执行中抛出异常则撤回本次暂存。

| 目标 | 调用与结果 |
|---|---|
| 重画一组 | `with c.batch("新版本", layer=lid, replace=b.id, base=c.version) as next_batch:`。进入后从原位置移除旧内容，结束时原位提交。批次 ID 保持，成员 ID 更新，`next_batch.replaced_ids` 列出已失效的旧 ID |
| 保住手修 | `c.batches(lid)` 的 `modified` 表示批内有手修。显式检查后用 `overwrite=True, base=已检查版本` 才能覆盖。批外高光位置和 ID 保留 |
| 请求重试 | 给批次传唯一 `request_id`。同内容重试会重见首次输入、复用原 ID，并返回 `b.replayed` 和 `b.revision`，不再提交。换内容使用新请求 ID。调用方 Python 仍会运行，外部文件写入等副作用由调用方负责 |
| 命名与分稿 | `c.name_version(id, "第一稿")` 给已有版本起名，空字符串移除名称，保存后持久化。`other = c.fork(id)` 保留截至这一稿的提交记录，另存到其他路径后独立修改。 |
| 历史 | `history(limit=...)` 按提交顺序列出。`undo`、`redo` 移动当前位置。撤销后新建提交仍能在历史中找到旧后续。`restore(id)` 保留当前历史，另建一条恢复提交 |
| 工程 | `save(path)` 首次写入使用临时文件并抢占空闲文件名。后续保存只写入新内容，过期写入者收到 `ConflictError`。`autosave(path)` 在提交、撤销、重做边界保存，传 `None` 关闭。`Canvas.open` 只读取数据，不运行脚本。旧会话如需接纳外部新版本，重新打开文件 |
| 交付 | `export_info("png")` 显示会失去的可编辑数据。`export(path, revision=..., layer=...)` 输出指定版本的 RGBA8 PNG，覆盖同名 PNG。另支持 PSD、ORA、JPEG、TIFF 和 WebP。见[格式与预检](EXPORT.md)。原生工程是持续编辑的依据 |

一个工程实例的修改由创建它的线程串行执行。跨线程读画面可传递冻结的 `Snapshot`。同版本、同平台和同渲染环境下已验证重放，跨平台逐位一致性未验证。
