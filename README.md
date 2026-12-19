# PhotoMind · Impasto 绘画引擎

[Windows 桌面版](desktop/README.md) · [山湖小屋同底稿铺笔](experiments/reports/BRUSHWORK.md) · [并排看图](experiments/gallery.html#brushwork)

在 PhotoMind 主会话里输入绘画要求，使用本机 [Codex 直接创作](desktop/README.md#在画布里用-codex-创作)，或把工程交给其他 Agent。可以实时观察、补充要求、逐笔回放和跨会话改稿。「导出 → 交付 Photoshop」一次生成分层 PSD、核色 PNG 和保留笔迹历史的原生工程。Windows 入口在 `dist\PhotoMind\PhotoMind.exe`，单独使用引擎时无需安装桌面版。

桌面版按 **Ctrl K** 打开[工具库](desktop/README.md#工具库)，可试画、查找并修改原笔迹、导入其他人或 Agent 制作的绘画工具。试试[鎏金勾线](examples/techniques/鎏金勾线.json)，也可[发布自己的笔刷](docs/KIT.md)。

想看另一个会话画画，点桌面版右上角 **实时绘画**。可直接选正在画的工程，也可以先点「等待下一幅画」。Codex 等独立沙箱可用「通过工作文件夹连接」。[查看用法和限制](desktop/README.md#实时绘画)

[离线盲看](experiments/gallery.html?blind=1#long) · [三幅画，六轮换人接手](experiments/reports/LONG_STUDIO.md) · [保留提箱换回暖光](experiments/reports/NIGHT_SHIFT.md) · [五幅技法接力](experiments/reports/STUDIO_KIT.md) · [Impasto 与 Klad 实测](experiments/reports/NATIVE_LOOP.md)

[绘画速查](docs/QUICK_PAINT.md) · [接手和改稿](docs/QUICK_EDIT.md) · [工具清单](docs/TOOLS.md) · [自建工具](docs/KIT.md) · [实验归档指南](experiments/GUIDE.md)

[绘画实验索引](experiments/README.md) · [工程](experiments/projects/) · [实验报告](experiments/reports/) · [成稿 PNG](experiments/finals/) · [过程与数据](experiments/evidence/)

让已有的 Agent 用 Python 逐笔画画。可以先取色、写一个过程生成一万笔，再对着局部预览精修一笔。每笔、图层、资源和撤销历史都能保存。无需 GPU、图形界面、模型密钥或绘画 Skill。

按需查用法可直接运行 `impasto reference stroke gouache ribbon` 或在 Python 中调用 `impasto.reference("stroke", "gouache", "ribbon")`，只返回所选方法和笔刷参数。用 `impasto guide --list` 列出可选的绘画笔记，在[画室](docs/VIEWER.md#绘画提示词)里可以编辑、关闭和新建。见[沿形体排笔](docs/SDK.md#沿形体排笔)、[沿已有色块铺笔](docs/SDK.md#从底稿沿色块铺笔)、[原地试画](docs/SDK.md#当场试画和采用)。

**0.9 开发版** · Rust CPU 画笔与分块合成 · Python SDK · SQLite 原生工程 · [命令行和 MCP](docs/INTEGRATION.md) · [实时观看与回放](docs/VIEWER.md) · [分层 PSD、ORA 与成图交付](docs/EXPORT.md)。[查看整体验收结果](docs/ACCEPTANCE.md)。当前开发仓库为私密仓库。

本机可从[可编辑实验包](experiments/projects/README.md)的 `native-loop.zip` 接手站台和港湾。想先看原尺寸过程，用[六轮同步盲看页](experiments/GUIDE.md#六轮原图同步对照)，按住 B 切到上一稿。

| 板绘 · [海岬](gallery/headland.impasto) | 油画 · [蓝釉与柑橘](gallery/citrus.impasto) | 日系插画 · [末班渡轮](gallery/summer.impasto) |
|---|---|---|
| ![海边的灯塔](gallery/headland.png) | ![静物](gallery/citrus.png) | ![海风中的人物](gallery/summer.png) |
| [绘制过程](examples/headland.py) | [绘制过程](examples/citrus.py) | [绘制过程](examples/summer.py) |

三张图从空白画布绘制。画笔、程序化排笔、平涂路径和渐变共同参与构图。打开原生工程无需执行绘画脚本。

另有一幅只用渐变打底和画笔绘制的[《银莲花》](gallery/anemones.png)，可查看[双色笔尖和纸纹脚本](examples/anemones.py)或[打开原生工程](gallery/anemones.impasto)。

### 《锦池》· 从一尾鱼到眼睛里的一笔高光

![锦鲤游过睡莲](docs/koi-preview.png)

这幅 [1600 × 1920 成图](gallery/koi.png)包含 40,028 笔、319 个色块和一次渐变。两尾鱼和睡莲各有图层组，23 个绘画层分别保留了鳞片、鳍、眼睛和水纹。打开[原生工程](gallery/koi.impasto)能回顾 52 个修订。最后一次修改先在副本中提亮一只鱼眼的高光，再验证实际提交和试画一致。眼睛范围内有 93 个像素改变，框外为零。[绘画程序](examples/koi.py) · [试画记录](docs/koi.json) · [分层交付实测](docs/EXPORT.md)

运行 `python examples/koi.py --layered` 可在 `.artifacts/koi/` 下另建一份原生工程、PNG、PSD 和 OpenRaster。用 `impasto view gallery/koi.impasto` 回看各阶段。

[《迎风》人物插画实验](experiments/reports/WINDWARD.md) · 对照 Impasto 和 Klad 的厚涂与日系六轮改稿，查看终稿、五官细节和同路径换笔尖的效果。

## 快速改稿

[《迎风》再改五轮](experiments/reports/SECOND_LOOK.md) · 观察 Agent 是否会主动修正人物结构，查看前后对照和单独移动鼻尖的试稿。

[一页改稿速查](docs/QUICK_EDIT.md) · 用 `f=c.focus((20,20,120,100))` 框选完整路径，`f.image()` 同时看全图、局部和隐藏选中对象后的局部。用 `d=f.trial((5,-2))` 在独立副本试移，`f.image(d)` 看效果。也可用 [CLI 和 MCP](docs/INTEGRATION.md#框选与试移)。

[《晚灯》第二次六轮实验](experiments/reports/AFTERLIGHT.md)记录了新渐变、断续笔触和原位调色的使用情况，另附同一批笔触在新旧笔尖下的局部对照。[光色与笔触 API](docs/SDK.md#光色和笔触)

画室右上角的「提示词」可编辑、复制、恢复默认和保存。默认不附加到 Agent 参考信息。见[画室设置](docs/VIEWER.md#绘画提示词)和[分层改稿实验](experiments/reports/REVISION_TRIAL.md)。

[《晚灯》六轮对照](experiments/reports/LONG_TRIAL.md) · [连续改稿 API](docs/SDK.md#连续改稿)。用 `c.activate("远山")` 复用层，`c.layer("天光", below="远山")` 插入新层。改前记下 `v = c.version`，改后用 `info, strip = c.review_changes(v)` 看前后与差异。误删可在草稿上用 `d.restore_layer_content("远山", v)` 恢复该层的全部绘制内容。

```python
from impasto import Canvas

c = Canvas(800, 640)  # 改稿用 Canvas.open("art.impasto")
c.fill("#244360")  # 仅新画打底
print([(l["name"], l["id"], l["count"]) for l in c.layers()])
# 改稿可按唯一层名或 ID 操作
# c.review_layer("风铃").save("check.png")  # 全图、单层、隐藏该层
# c.transform_layer("风铃", translate=(-30,0))  # 同移其他层的笔触可加 ids=[...]
with c.edit("调整亮部"):
    c.layer("反光")
    c.stroke([(35, 52), (60, 45)], "#ffebba", 6, brush="oil")
c.checkpoint("art.impasto")  # 写入工程，另存 art.preview.png 观察
```

用 `c.operations(layer_id, box=(x0,y0,x1,y1))` 查候选操作，用 `c.inspect(id)` 看细节。`c.transform(ids, translate=(dx,dy))` 移动多笔，`c.image(without=ids)` 预演移除。用 `c.undo()` 回退，`c.save("art.impasto")` 保存，`c.export("art.png")` 输出全图。Python 可读 `impasto.painting_guide()`，CLI 可用 `impasto guide`，未启用则为空。

## 局部绘制与改稿

画面局部的可选操作见下表。路径可以用来自同一轮廓的坐标点，尺寸单位为画布像素。

| 用途 | Python SDK |
|---|---|
| 只在已有形体里落笔 | `with c.inside("衣领", feather=2):` 内正常作画，自动切换目标层，向内羽化，结束后恢复之前的绘画层。也可传单个对象 ID。 |
| 沿发束、折痕或受光面排笔 | `ids = c.ribbon("M30 40 C50 20 95 68 120 112", [0,28,18,0], ["#342642","#a98184","#30273e"], count=9, brush="silk", seed=3)`，沿路径变宽，颜色横跨笔束，可选 `inside=底形ID`，每笔可改。 |
| 薄厚与混色 | `c.stroke([(60,20,.3),(80,48,1),(112,66,.25)], "#eaad83", 26, brush="gouache", wet=.32, pigment=.8)` 同层湿混，pigment 越高越压低混色亮度。 |
| 快速检查刚才的改稿 | `info, strip = c.review_changes()` 后 `strip.save("check.png")`，并排看上版、当前、差异，自动裁切。可选 `box=(左,上,右,下)`。 |
| 多色标明暗、局部罩染 | `s = c.shade((0,0),(0,160), [(0,"#273655"),(.7,"#a28595"),(1,"#ffc494")], inside=shape_id, grain=.06)`。inside 可用单个对象 ID 或唯一层名，默认画在来源层。省略 inside 铺满当前选区或画布。 |
| 椭圆光晕、调色 | `g = c.shade((90,60),(150,60), ["#fff8cadd","#ffa85866","#ff814400"], radial=True, aspect=.6, smooth=True)`。可用 `c.recolor(g, ["#ffefbcaa","#ffba6000"])` 原位换色。 |
| 沿路径断续用笔，逐笔可改 | `ids = c.broken_stroke([(20,40),(90,34),(190,52)], "#d7b18c", 5, length=19, spread=3, brush="filbert", seed=42)` |
| 同一局部对照多稿 | `c.review_versions([v1,v2,None],box=(0,0,200,160)).save("versions.png")`，None 为当前画面。 |
| 沿两条同向开放曲线铺色，保留每一笔 | `ids = c.flow_fill("M20 20 Q0 60 20 100", "M75 20 Q120 60 75 100", ["#153050","#afdcff","#295381"], 12, brush="oil", pitch=3)` |
| 观察局部，再看改稿前后 | 改前 `v = c.view((0,0,120,120), size=256)`，改后 `v.compare().save("check.png")`，用 `v = v.refresh()` 继续在新画面操作 |
| 沿同层色块交界线湿混 | `ids = c.blend_edge([(45,20),(55,80)], 16, strength=.5)` |
| 推动笔触与多边形，连同保存的选区 | `c.push(ids, center=(50,50), delta=(5,2), radius=25)`，位移不超过半径一半 |
| 原位调节图层内的滤镜 | `f = c.filter("saturation", .85)`，随后可用 `c.tune(f, .95)` |

## 安装和打开

从源码构建需要 Python 3.10 以上、近期稳定版 Rust 和平台链接器。Windows 需要 MSVC 的 C++ 构建工具。以下命令在项目根目录执行。

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
.\.venv\Scripts\python.exe examples/retouch.py
```

第一次安装会拉取依赖。已安装的环境可以直接运行最后一行，它在内存中精修三份样例，逐像素验证撤销和重做，把对比图写到 `.artifacts/retouch/`，不修改样例。只需运行 SDK、CLI 和查看器时安装 `python -m pip install .` 即可，接入 MCP 用 `python -m pip install ".[mcp]"`。

Windows 双击[打开画室.cmd](打开画室.cmd)看《海岬》，或把工程拖到启动器上。观看者可独立隐藏图层、放大、取色和回顾历史。用命令行可以直接查询画面，或启动查看器跟随文件保存。

```powershell
.\.venv\Scripts\impasto.exe info gallery/canopy.impasto --tags
.\.venv\Scripts\impasto.exe probe gallery/summer.impasto 756 701
.\.venv\Scripts\impasto.exe view gallery/headland.impasto
```

![查看画面、图层和历史](docs/studio.png)

画布可用 `impasto new coast.impasto --preset 4k` 或 `impasto new coast.impasto 3600 2400` 创建。`impasto reference canvas` 列出预设和桌面尺寸限制。MCP 使用 `painting_reference(topics=["canvas"])` 查询，同一个 `create` 支持 `preset` 或像素宽高。Python 可用 `Canvas(3600, 2400)`，从 `doc.size` 读取原始尺寸。透明画布可用第一笔 `fill` 铺底。

导出 PSD 默认使用 16 位线性 sRGB，保留可编辑图层和蒙版。Photoshop 打开时保留嵌入的色彩配置。需要兼容旧应用时可用 `impasto export coast.impasto coast.psd --psd-depth 8` 或 `doc.export("coast.psd", psd_depth=8)`。见[导出说明](docs/EXPORT.md)。

有终端的 Agent 可以直接执行 `impasto reference index`。在支持 MCP 的客户端中按[接入说明](docs/INTEGRATION.md)配置后，默认提供 8 个工具，用 `--full` 可以展开到 23 个。需要简短绘画提示时再选用[可选 Skill](extras/impasto-paint/SKILL.md)。安装 Impasto 不会修改客户端或自动加载 Skill。

## 离线画册

在已安装开发依赖的环境运行下面的打包程序。它会从仓库内的六份工程导出 PSD 和 OpenRaster，逐层对照后把工程、两种分层文件、PNG 原图和缩略图打包。可选 `--layers` 复用已有的分层文件，仍会检查蒙版内外的图层像素。目标目录和同名 ZIP 需要使用新名字。

```powershell
.\.venv\Scripts\python.exe scripts/portfolio.py --output .artifacts/my-gallery
```

双击 `.artifacts/my-gallery/index.html` 即可浏览。分享 `.artifacts/my-gallery.zip` 时请保留整个目录结构。接收者解压后用浏览器打开 `index.html`，无需 Python 或联网。方向键切换作品，点击画面可在新标签页查看原图。每幅的四种文件均在 `art` 子目录，`manifest.json` 提供 SHA-256 校验值。

## 第一幅画

```python
from impasto import Canvas

c = Canvas(640, 400)
c.gradient((0, 0), (0, 400), "#3277a3", "#ffdeb2")
c.layer("帆")
sky = c.snapshot()
color = sky.sample(400, 330)
with c.batch("三道风") as wind:
    for i in range(3):
        y = 210 + i * 42
        c.stroke([(80, y, .08), (280, y-32, 1), (555, y-87, .04)],
                 color, 26, brush="filbert", seed=40+i)
glint = c.stroke([(452, 95), (478, 90)], "white", 5, brush="ink")
c.tag("高光", [glint])
c.export("breeze.png")
c.save("breeze.impasto")
```

`c.save` 保护同名工程。继续编辑已有文件用 `Canvas.open("breeze.impasto")`。在同一会话的同一路径再次保存会增量提交。原生工程保留历史，PNG 是合成图。

## 让程序读画布、重画和精修

- `c.stroke(path, color, size, brush="ink")` 返回稳定 ID。点列是 `(x, y)` 或 `(x, y, pressure)`，压力为 0 到 1。单个点也能盖印。颜色用 CSS 字符串或 RGB(A) 整数。尺寸为直径，单位是画布像素。
- 画布料折光可试 `brush="satin"`，大面积薄涂可试 `brush="glaze"`。[同轨迹笔刷对照](experiments/evidence/harbor/swatches.png)
- 勾轮廓可以用 `geometry.path("M20 40 Q60 5 90 50 L40 80 Z")`，返回坐标点列。硬边色块用 `polygon`，想保留可修改的排笔可用 `ids = c.brush_fill(path, "#8b431e", 22, end_color="#f5d05a", brush="oil", direction=65, bend=18, pitch=5)`。也可以用 `with c.selection(c.lasso(path, feather=2)):` 在轮廓内自由落笔。[完整示例](docs/SDK.md#用同一条轮廓勾线选区和排笔)
- `c.strokes(paths, colors, sizes, brush="filbert", seed=7)` 接受 `N × P × 2/3/4/6/7` 数组，每笔 P 个点。颜色和尺寸可以统一或逐笔提供。返回 N 个 ID。不同长度的轨迹可在 `with c.batch("名字"):` 中循环调用 `stroke`。
- `c.fill(color)` 铺底，`c.ellipse(cx,cy,rx,ry,color)` 画椭圆，`c.polygon(points,color)` 画封闭色块。`c.flood(x,y,color,tolerance=0)` 按连通像素填色。`c.erase(path,size)` 擦去目标层内容。
- `c.sample(x,y)` 取当前合成色，返回 `(r,g,b,a)` 四个 0 至 255 的整数，`c.sample_many(points)` 将 N × 2 坐标转为只读 N × 4 数组。`fixed = c.snapshot()` 固定底图，`fixed.read((x0,y0,x1,y1))` 返回只读 H × W × 4 的 RGBA8 数组。右下边界不包含在区域内。用 `layer=图层ID` 隔离图层。
- `layer = c.layer("树冠")` 创建并激活图层。`c.active` 为当前 ID。`c.layers()` 按从底到顶返回各层信息，`c.summary()` 返回工程摘要。`c.operations(layer, box=..., limit=10)` 查范围相交的操作，`c.inspect(id)` 读取参数。
- `with c.batch("树冠", layer=layer, replace=old.id, base=c.version) as new:` 原位重画生成批次。用 `c.batches(layer)` 找到原 ID。读取暂存画面时已去除旧批次，独立补笔保留。批内被手改时抛出 `ConflictError`。异常退出回滚。
- `with c.edit("修高光"):` 合并一次撤销。`c.update(id, color="gold", size=8)` 改笔，`c.transform(ids, translate=(8,-2))` 移动。`c.delete(id)` 删除。用 `c.tag(name, ids)` 维护跨层引用，`c.tags()` 查回。
- `c.view((x0,y0,x1,y1), size=512)` 返回最长边 512 的固定视图，可用 `v.image()` 看图，`v.sample(x,y)` 取源像素，`v.stroke(...)` 用视图坐标落笔。**仅位置跟随视图缩放，笔宽始终用原画布像素**。`v.to_canvas(x,y)` 和 `v.to_local(x,y)` 双向换算，`v.sample(x,y,filtered=True)` 可取缩放后的显示色。工程已被其他操作修改时须重新观察。
- `c.undo()`、`c.redo()`、`c.history()`、`c.restore(version)` 在重开后仍可使用。`c.autosave(path)` 在提交和撤销时自动保存。`c.export("final.png")` 输出当前合成。`c.image(max_side=512)` 返回 Pillow 缩略图。

`c.operations(layer)` 返回按绘制顺序排列的字典列表，每项有 `id`、`kind`、`batch`、`bounds`。`len(c.operations(layer, batch=old.id))` 可核对单批笔数。`c.batches(layer)` 返回包含 `id`、`name`、`modified`、`count` 的列表。循环试验建议用独立输出目录或新文件名，避免覆盖已经手工编辑的工程。

改稿时先用 `c.operations(layer, details=True)` 看起止点、颜色和选区标记。各类对象都可通过 `c.inspect(id)["points"][:, :2]` 读取坐标。移动时会带走对象的选区，传 `move_selection=False` 可固定选区。记下 `before = c.snapshot(only=ids)`，移动后用 `before.changes(c.snapshot(only=ids), translate=(-48, 0), tolerance=15)` 检查左移 48 像素后有多少细节变化。[改稿验收示例](docs/SDK.md#检查平移后的细节)

取到的颜色可以作为调色起点。直接把原色画回同一位置，成千上万笔也可能看不见。可以先看 `c.image(max_side=512)`，或用 `c.snapshot(without=ids)` 比较一组笔触对最终画面的影响。见[真实 Agent 试用](experiments/reports/AGENT_TRIALS.md)和[树冠示例](examples/canopy.py)。

## 实际改一处

从左到右依次为原图、暂时去掉高光、缩小并移动高光。工程中有标签时可直接用下面的代码。没有标签时，[只给像素坐标的示例](examples/trace_eye.py)从 `(756,701)` 找到 31 个候选，逐个试去后定位到一笔和一个色块。修改后眼睛以外的像素没有变化。[查看实测](docs/trace-eye.json)。

![原图、试去两处高光、移位并调色](gallery/trace-eye.png)

```python
from impasto import Canvas

c = Canvas.open("gallery/summer.impasto")
dot, flare = c.tags()["高光·近眼"]
before = c.snapshot()
print(before.changes(c.snapshot(without=[dot, flare])))
with c.edit("调整高光"):
    c.update(dot, size=18, color="#fff0ad")
    c.transform([dot, flare], translate=(-21, 9))
print(before.changes(c.snapshot()))
c.image((610, 600, 905, 829)).save("eye.png")
```

`without` 只影响这次观察。它会重放相关画面，包含遮挡、蒙版和后续涂抹。`changes` 输出 RGBA8 发生变化的像素数、画布边界和单通道最大差。多个笔触共同作用时，单笔试去的结果不能直接相加。

## 继续阅读

[画笔样张](gallery/brushes.png) · [SDK 细节](docs/SDK.md) · [工作流验收](docs/ACCEPTANCE.md) · [桌面与 Klad 同机测速](docs/PERFORMANCE.md) · [早期优化记录](docs/OPTIMIZATION.md) · [外部 Agent 试用](experiments/reports/AGENT_TRIALS.md) · [早期原型数据](docs/VALIDATION.md) · [架构](ARCHITECTURE.md) · [设计方向](DESIGN.md) · [依赖和素材](docs/DEPENDENCIES.md)

```powershell
cargo test --locked
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe benchmarks/run.py --rounds 3
```

Windows 已按上面步骤准备开发环境时，也可运行 `& .\scripts\check.ps1` 重新构建并检查示例和样图。本地依赖齐全可加 `-Offline`。加 `-Benchmarks` 会额外运行浮点转换穷举、绘制、实时观看和分层交付基准。
