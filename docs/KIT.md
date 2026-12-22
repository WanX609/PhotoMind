# 保存和复用画法

## 让人也能用到 Agent 写的工具

在 Windows 按 **Ctrl K** 打开[工具库](../desktop/README.md#工具库)。导入[水光画笔](examples/tidelight.json)后先试画，调节笔径和肌理，点「采用」留下笔迹。原生工程保留每一道笔迹，整次试画可以一步撤销。经典的[鎏金勾线](../examples/techniques/鎏金勾线.json)也可以继续使用。

在桌面里发起 Codex 创作时，工作目录按工程身份和路径隔离。Agent 在这个目录用 `TechniqueBook(".")` 保存的画法，会显示在当前工程工具库的「本工程的 Agent」下。可试画、导出，或另存到个人工具。反过来，用户也可以把某一项个人工具另存到「本工程的 Agent」，再让 Agent 用 `TechniqueBook(".").catalog()` 发现并复用。只收录经过校验的技法文件，脚本不会加入工具库。

### 同一支笔，两个使用者

Windows 0.20.0 与 Impasto 0.9.2 起，桌面、Python、CLI 和 MCP 共用同一份参数定义。打开工具库的「插件」还可按文件名选取工作区里的纯数据包。选中后才读取内容。个人、工程、Agent 工作区和不同包中可以有同名工具。

1. 让 Agent 在空目录执行下列命令。将下载的 `tidelight.json` 放在这里。CLI 返回 `use`，其中的 `revision` 固定这支笔的版本。改动工具后旧调用会报错，此时重新查阅参数。

    ```sh
    photomind technique tide --input tidelight.json
    photomind reference tool:tide
    photomind technique tide --pack artist.tide.pmpack
    photomind reference tool:tide:artist.tide.pmpack
    ```

2. 在同一目录保存的工程中打开工具库。点选 `tide`，换一个颜色，展开「查看调用参数」可复制当前调用。它省略保持默认的参数。接收方需要在自己的工作区有相应文件。使用安装的桌面插件时，先用「交给 Agent」或「存为工具」保存一份画法。
3. 要交给当前工程的 Agent，点「交给 Agent」，核对名称和位置，再点「保存工具」。这会保留调好的参数和作者提供的试笔范例。原画、当前描画路径和电脑上的插件代码不会一起发送。对方可以查 `tool:名字` 后先试画。外部会话使用其他目录时，可导出 JSON 或传递数据包。

### 组合后独立使用

在上述空目录运行以下示例。新笔的宽度固定为 16，亮色改名为 `light`，其余参数沿用原定义。每个 `use` 都要指定工具版本。可以同时组合多支笔和普通绘画动作。参数同名时会共用一个输入，默认值或约束冲突时须改名或显式指定。

```python
from impasto import Canvas, TechniqueBook

book = TechniqueBook(".")
call = book.interface("tide", pack="artist.tide.pmpack")["use"]
book.compose("foam", [dict(call, params={"width": 16, "glint": "@light"})],
             defaults={"light": "#D9EAF0"}, example=call["params"])
stroke = book.interface("foam")["use"]
paper = Canvas(340, 180)
draft = paper.draft()
marks = book.use(draft, "foam", stroke["params"], revision=stroke["revision"])
draft.image().save("preview.png")
paper.accept(draft)
paper.save("tide.photomind")
```

只需复制 `techniques/foam.json` 就可以接手。组合在保存时展开，后续落笔无需原包。已保存的工程也不依赖该工具。可运行 `python docs/examples/check_cli.py --tools` 验证跨进程交接、非法输入拒绝和撤销。

### 给工具声明参数

`book.save`、`book.compose` 和 `kit.publish` 都可接受 `controls` 与 `example`。键名是动作中 `@参数名` 去掉 `@` 的部分。`defaults` 给出省略时的值。`example` 是一组可试画的参数，需要覆盖全部必填项，最多 8 KiB。查 `tool:名字` 只看接口和调用，`technique:名字` 另含动作源码，包内工具在主题末尾加 `:包文件名.pmpack`。

| 声明 | 桌面呈现与引擎检查 |
|---|---|
| `title` | 最长 64 个字符的标签。可仅给路径等复杂输入命名 |
| `type: number` 或 `integer` | 数值框。可指定 `minimum`、`maximum`，同时指定两个不同边界时还有滑杆 |
| `type: string` | 文本框。可指定 `enum` 字符串列表或 `format: color`，对应下拉菜单或十六进制色板 |
| `type: boolean` | 是或否。传入 JSON 布尔值 |

最多 64 个控件。只有声明约束的参数才按这些规则检查，实际落笔仍检查画笔和路径。新声明用 `impasto.technique.2`。不传这两个字段时仍写 `impasto.technique.1`，旧工具无需迁移。两种格式都不含脚本。

## Agent 选笔与试画

新画先查 `impasto reference brush_groups`。铺色 `paint`、线条 `line`、肌理 `texture`、水彩与罩染 `wash`、厚涂 `impasto`、混色 `blend`、擦除 `erase` 各列一组。只查一组可用 `impasto reference brushes:line`。MCP 的 `painting_reference` 接受相同主题。原来的 `brushes` 仍返回完整名称列表，每支只出现一次。Python 可从 `impasto.brush` 导入 `preset_groups` 或 `preset_names`。

续画时用 `impasto info 画稿.photomind --brushes`、MCP 的 `info(project=..., brushes=True)` 或 Python 的 `doc.brush_usage()`，按当前版本留存的笔触数列出前六种设置，包含隐藏图层。统计忽略透明度、颜色和笔径，保留笔尖、纹理和其他笔刷参数。返回的 `count` 是笔触数，复合画法可能产生多笔。仅在设置能唯一匹配时给出 `preset`，其余返回 `null`。用样本 `id` 查看实际笔触或提取画笔。未要求统计时不扫描笔触，切换画稿不会改变全局顺序。

- 按需搜索工程画法用 `techniques:薄油`。先匹配完整名称，再优先覆盖全部关键词，覆盖相同时优先名称命中。关键词以空格分隔。超过 12 个参数时只报数量，按 `details` 取完整定义。Python 的 `book.catalog()` 默认仍返回最多 12 条完整摘要。
- 只找能直接试笔的画法用 `pens:金边`。只返回能绑定路径、颜色、笔径且其他参数都有默认值的单层画笔。相同版本的别名只留排名最前的一个。仍可用 `techniques` 找出所有别名或需要更多输入的画法。
- 两种查询在 CLI 和 MCP 每页最多 5 条。把 `next` 原样用作下一次查询主题。翻页期间修改了文件时从第一页重新查。查找按需读取当前文件，未命中可能扫描全目录。
- 把 `pens` 的 `found` 直接放入 `preview` 的 `actions=[{"op":"try_brushes","brushes":…,"path":[[16,24],[96,42]],"color":"white","size":12}]` 并传当前工程版本。可混入内置笔刷，总数最多 6 支。各笔使用独立草稿。内置笔使用试笔的 seed，自制笔保留自身的种子设置。CLI 用 `try-brushes` 的 `--recipe`，去掉 `op`。文件版本改变时重新查询。
- 采用自制笔时，按返回的 `controls` 映射参数，用 `op=use` 传入画法名、版本和参数。在相同画布、图层和选区下复现。所有笔刷仍需在实际试画时验证参数和路径。

以下示例使用已导入的「鎏金勾线」，把内置笔和自制笔画在相同位置。只生成对比图，不改原稿。

```python
from impasto import Canvas, TechniqueBook

book = TechniqueBook(".")
pens = book.catalog("金边", pens=True, limit=5)
doc = Canvas(160, 96)
doc.fill("navy")
sheet = doc.try_brushes([[16, 24], [76, 61], [140, 42]], "#428fa1", 18,
                        ["ink", *pens], book=book)
sheet.save("pens.png")
```

历史频率只用于离线分析。用 `python benchmarks/brush_usage.py --study 成稿.photomind 脚本目录` 指定样本，可重复传入 `--study`。每幅画等权，每幅只选一份成稿。脚本只读工程和脚本中的字面量，不执行画稿脚本。检索耗时另用 `python benchmarks/technique_discovery.py` 复测。

## 把 Python 画法发布为工具

发布者可以从一个可信的 Python 函数开始。下面的例子在主笔旁沿原路径再画一道高光。

```python
from impasto import Kit, TechniqueBook

kit = Kit()

@kit.tool
def gilded(c, path, color="#246777", size=24, *, highlight="#ffd27a"):
    """沿笔触加一道金边。"""
    mark = c.stroke(path, color, size, brush="ink")
    c.follow_stroke(mark, highlight, 3, offset=-5, brush="ink")

book = TechniqueBook(".")
kit.publish("gilded", book, as_name="鎏金勾线")
```

在仓库根目录也可以运行 `python examples/publish_tool.py 工程所在目录`。对方打开同目录的工程，按 Ctrl K 搜索「鎏金」。要在另一个工作区安装导出的完整文件，请在目标目录运行 `impasto technique 金边 --input 路径/鎏金勾线.json`，或调用 `book.install("金边", data)`。可用 `book.dump("鎏金勾线", revision=指纹)` 取得可分享的字节。

- `kit.publish` 会在**发布者的 Python 进程中实际调用一次函数**。只发布自己信任的代码。函数可以组合其他 Kit 画法。以命名参数传给画笔的值成为可调字段，说明取文档字符串第一行。需在 Python 中参与计算、循环或条件判断的参数应先绑定，例如 `fixed={"count": 4}`。发布后这些计算结果会固定下来。
- 文件里只有参数与绘画动作。加载者不会运行 Python。在工具库中，试画使用独立草稿，采用后成为一次可撤销的修改。画法涉及读取工程、修改已有笔迹、创建图层或其他任意逻辑时，继续使用本地可信的 Python Kit。不能把这些动作放入共享文件。
- 要出现「用作画笔」，首步需将路径、主色和笔径分别绑定到三个参数。选择时使用 `#RRGGBB` 或 `#RRGGBBAA` 主色，笔径为 1 到 500 像素。除路径、主色和笔径外，其他参数都要给出默认值。支持 `stroke`、`impasto`、`relief_stroke` 和 `broken_stroke` 共用一条路径，也可用 `follow_stroke` 跟随本次生成的笔触。不要指定图层，落笔跟随桌面的当前图层和选区。选为画笔时会记住当时的设置，更新文件后需重新选择。复合笔刷的不透明度按比例作用到各笔。
- 静态 JSON 格式适合分发绘画插件，使用现有的 `create`、`painting_reference`、`preview`、`apply` 即可。不会为每支笔新增一个 MCP 工具，也不需要额外的常驻服务。

## 共享技法库

把常用动作保存为工作区下的 `techniques/名字.json`。名字限 1 到 64 个字母、汉字、数字、下划线或短横线。只在显式调用时展开动作。工程只保存画出的内容，删除技法也能改稿。

```python
from impasto import Canvas, TechniqueBook

book = TechniqueBook(".")
book.save("薄油", [{"op":"overpaint", "brush":"filbert", "sizes":[28,12,5],
                   "budget":"@count", "threshold":9, "focus":"@focus"}],
          description="小笔补在主体，平涂区留大笔", defaults={"count":1600,"focus":None})
print(book.catalog("薄油"))
c = Canvas(640,400)
c.gradient((0,0), (0,400), "#ecba91", "#406690")
ids = book.use(c, "薄油", {"focus":[160,80,340,230]})
```

MCP 仍用现有工具。以下三步可跨会话。

1. 向 `create` 传 `{"project":"techniques/fog.json","actions":{"description":"雾线","defaults":{"ink":"#eeeedd"},"actions":[{"op":"stroke","size":24,"opacity":0.3,"color":"@ink","path":"@path"}]}}`。没有说明和默认值时，`actions` 直接传动作数组即可。不填宽高，同名创建失败。
2. `painting_reference` 按需查询 `techniques`（示例和前 5 条摘要）、`techniques:雾`（搜索）或 `technique:fog`（读取完整定义）。CLI 可用 `impasto technique fog --input 画法.json` 保存动作数组或带 actions 的对象，用 `impasto reference techniques:雾` 搜索。CLI 的工作区是当前目录，MCP 用启动时指定的根目录。
3. 把 `{"op":"use","name":"fog","params":{"path":[[40,30],[220,60]]},"as":"fog1"}` 放入 `preview` 试画或 `apply` 提交。可选 `revision` 是技法摘要中的指纹，避免文件变化后误用。同批可以用 `$fog1` 给整组笔迹打标签，支持一次撤销。

如果眼前已经有一笔想复用，SDK 可以直接用 `book.capture("foam", c, mark)`。MCP 调 `create` 即可，不用先读出笔刷参数。

```json
{"project":"techniques/foam.json","actions":{"from":{"project":"wave.photomind","revision":"源工程当前版本","id":"笔迹编号"},"description":"浪尖泡沫"}}
```

把示例里的版本和编号替换为源工程返回的值。仅提取该笔的画笔、颜色、大小、随机种子等参数，复用时提供新的 `path`。不保存原路径、像素和工程引用。桌面版也能在工具库中保存当前层最后一笔的设置，两个入口共用工作区内的文件。

`@参数` 必须占据整个值。每个文件最多 128 KiB，包含 1 到 64 个绘画动作（含 overpaint）。不执行代码，不支持嵌套、外部笔刷文件和依赖预览的 frame。实际笔刷参数和坐标在试画或执行时校验。只有 SDK 可显式传 `overwrite=True`。需要数学运算和循环时，使用下面的本地 Python Kit。

## 跨工作区分享工具

把上面的 `fog` 打成一个可以单独交付的工具包。第一行在存有 `techniques/fog.json` 的工作区运行。收到文件后可直接试用，最后一行仅在希望保留独立副本时执行。

```powershell
photomind technique fog --pack atelier.fog.pmpack --swatches "#39697c" "#eeffff"
photomind reference packs
photomind reference pack:atelier.fog.pmpack
photomind technique fog --from-pack atelier.fog.pmpack
```

| 操作 | Python，`book = TechniqueBook(".")` | 现有 MCP 工具的参数 |
| --- | --- | --- |
| 打包 | `book.pack("atelier.fog.pmpack", ["fog"])` | `create` 传 `{"project":"atelier.fog.pmpack","actions":{"techniques":["fog"]}}` |
| 看清单 | `book.inspect_pack("atelier.fog.pmpack")` | `painting_reference` 传 `{"topics":["pack:atelier.fog.pmpack"]}` |
| 选一项另存 | `book.install_from_pack("atelier.fog.pmpack", "fog", as_name="mist")` | `create` 传 `{"project":"techniques/mist.json","actions":{"from":{"pack":"atelier.fog.pmpack","name":"fog"}}}` |

用 `book.pack` 导出时，文件名去掉后缀就是插件编号，例如 `atelier.fog`。包和目标工具均不覆盖同名文件。通过桌面「设置 → 插件」安装并启用后，打开「工具库」可直接试画。已采用的笔迹独立存在于工程中。

要让 Agent 接手桌面插件中的一组画法，在已保存的工程里选「工具库 → 插件 → 共享插件画法 → 复制画法包」。把显示的 `pack:…` 交给 Agent。它只需访问工程的工作区，卸载原插件也能继续使用。副本不含插件脚本、权限、提示词或临时调整。只想保留当前调好的参数时，用「交给 Agent」另存这一项。详见[共享画法](../plugins/API.md#同一套画法桌面与-agent-共用)。

在 `painting_reference` 中请求 `packs`，仅按页列出工作区根目录的候选文件名。按返回的 `next` 继续翻页。请求 `pack:atelier.fog.pmpack` 才会校验文件，返回画法参数、指纹、可选色板和第一项画法的 `use` 示例。示例参数超过 512 字节时，按返回的 `exampleAt` 查询完整示例。给 `params` 补齐参数后直接传给 `preview` 或 `apply`。兼容的 `pens` 条目可直接放进 `try_brushes` 的 `brushes`。同一批连续调用同一个包只解析一次，下一批重新检查指纹。

```python
info = book.inspect_pack("atelier.fog.pmpack", details=True)
fog = next(item for item in info["tools"] if item["name"] == "fog")
book.use(c, "fog", {"path": [[20, 80], [240, 70]]},
         pack="atelier.fog.pmpack", revision=fog["revision"])
```

无头 SDK 仅读取明确指定的 API 2 纯数据包，不扫描桌面安装目录，不运行插件脚本。画法可以与色板、画布预设、文本模板组合，也可以只交付预设。`photomind reference packs` 第一页提供一个可直接传给 MCP `create` 的例子。命令行可将例子中的 `project` 用作文件名，其余内容保存为 JSON，执行 `photomind new artist.study.pmpack --input study.json`。同名文件不会被覆盖。

下面用 SDK 打包一份跨 Agent 可用的画室预设。

```python
from impasto import TechniqueBook, reference

book = TechniqueBook(".")
book.pack(
    "atelier.shore.pmpack",
    name="灰蓝海岸",
    canvases=[{"name": "横构图", "width": 1800, "height": 1200}],
    swatches=["#134756", "#AABFBC", "#E9D7B4"],
    commands=[{"name": "雾气", "text": "减弱远处礁石的对比度，保留近景亮点。"}],
)
topic = "pack:atelier.shore.pmpack"
info = reference(topic)[topic]
print(info["create"], info["templates"])
```

MCP 的 `create` 用文件名作 `project`，把同样的字段放入 `actions`。清单中的 `create` 是按首个预设生成的建稿参数，调用前可换成自己的工程名。列举时只返回模板名与查询入口。确实需要某一条时，再用 `photomind reference template:1:atelier.shore.pmpack`，或传对应的 `topic` 给 `painting_reference`。返回的 `untrusted_text` 是作者提供的参考文字，不带执行权限。插件内容不会进入默认工具描述。详见[插件接口](../plugins/API.md)。

## 把技法存成 Python 工具

已有很多技法时先用 `kit.names()` 看短名。可用 `kit.catalog("树 pine", limit=3)` 只读几条相关签名和说明，`kit.describe("spruce")` 查详情。搜索按空格拆词，不分大小写，匹配函数名或文档字符串中的任一子串，名字匹配优先。未使用语义模型或外部索引。显式导入可信的 Python 模块后才能查询。工程不会自动加载这些模块。

### 跨工程查找画法

在 Windows「设置 → 插件」里为单个插件选择「与本机 Agent 共享 → 允许共享」。同一用户的本地进程可以读取这份纯数据副本。视图脚本、权限、模板和安装路径不参与共享。每次更新后需重新授权。关闭共享不会删除 Agent 主动保存的副本。

1. 用 `photomind reference capabilities` 查找共享内容、当前工作区的画法和画法包。按名称筛选可用 `capabilities:ink`。每页最多五项，有下一页时继续查询返回的 `next`。
2. 把选中条目的 `inspect` 原样传给 `photomind reference` 或 MCP 的 `painting_reference`。例如 `pack:shared:atelier.ink`。默认不读画法正文。
3. 使用返回的 `use` 试画，保留其中的 `pack` 与 `revision`。更新、撤销或版本不符时先重新查询。若需长期保留，可把 `use` 传给 `book.compose("my_ink", [use])`，得到独立画法。

Python 可用 `TechniqueBook(".").capabilities("ink")`。默认共享目录是 Windows 的 `%LOCALAPPDATA%\PhotoMind\AgentLibrary`。可在进程启动前把 `PHOTOMIND_AGENT_LIBRARY` 指向独立的绝对路径，空字符串关闭共享读取。其他系统默认仅查工作区。查询和试画均不需要启动桌面端。

下面在空白画布上试用一个已共享的画法。把 `shared:atelier.ink` 换成检索结果中去掉 `pack:` 的名称。纯色板和画布包没有 `use`，可分别读 `swatches` 和 `canvases`。若返回 `exampleAt` 或工具需要额外参数，先用 `reference` 查看对应话题，填入所需的 `params`。

```python
from impasto import Canvas, TechniqueBook

book = TechniqueBook(".")
item = book.inspect_pack("shared:atelier.ink", details=True)
call = item["use"]
study = Canvas(1800, 1200)
ids = book.use(study, call["name"], call["params"],
               pack=call["pack"], revision=call["revision"])
study.export("study.png")
```

## 先试用画师交接的两个工具

可以直接写 `kit.spruce(c, 146, 146, 130, seed=73)`，和导入后调用 `spruce(c, ...)` 共用同一段绘制和撤销逻辑。若工具与 `names` 等已有方法重名，或名字以 `_` 开头，用 `kit.call("名字", c, ...)`。这个写法来自[五幅接力实验](../experiments/reports/STUDIO_KIT.md)中画师实际尝试的调用方式。

[云杉和水面倒影](../examples/landscape_kit.py)来自[七个独立会话的接力](../experiments/reports/FIELD_KIT.md)。在仓库根目录运行以下片段。不传入脚本的用户仍可打开保存的作品、查看每一笔、撤销或继续修改。

```python
from impasto import Canvas
from examples.landscape_kit import kit, spruce, reflection

print(kit.catalog())
c = Canvas(320, 240)
c.gradient((0, 0), (0, 240), "#b5cacc", "#f7d7ba")
c.layer("远岸")
spruce(c, 146, 146, 130, seed=73)
c.layer("水面")
reflection(c, 146, 151, 70, 76, "#2a446d", seed=73)
c.save("lake.photomind", feedback="preview").save("lake.png")
```

## 自己写一个工具

把第一段存为 `weather.py`。以后在新会话里显式导入这个模块即可复用。普通函数也能画雨雪，`@kit.tool` 额外提供按名称查用法、调用时自动分组撤销。每个 `Kit()` 独立，工具名取自函数名。

```python
from random import Random
from impasto import Kit

kit = Kit()

@kit.tool
def weather(c, kind="rain", *, count=450, seed=7):
    """在新层画斜雨 rain 或飘雪 snow，返回图层 ID。固定 seed 可复现落点。"""
    if kind not in ("rain", "snow"):
        raise ValueError(kind)
    rng = Random(seed)
    rain = kind == "rain"
    layer = c.layer("林间雨丝" if rain else "林间飞雪")
    for _ in range(count):
        x, y = rng.uniform(0, c.width), rng.uniform(0, c.height)
        depth = rng.uniform(0.35, 1)
        dx, dy = (-5, 16) if rain else (-1, 1)
        path = [(x, y), (x + dx * depth, y + dy * depth)]
        c.stroke(path, "#d4eaff" if rain else "#fffefa",
                 (1.3 if rain else 4) * depth,
                 opacity=(0.35 if rain else 0.9) * depth, layer=layer)
    return layer
```

在仓库根目录运行下段。先对同一张原稿分别试画，再选雪景落笔。

```python
from impasto import Canvas
from weather import kit, weather

c = Canvas.open("experiments/projects/forest/forest-e.impasto")
print(kit.names())
print(kit.describe("weather"))
c.try_edit(weather).save("rain-review.png")
c.try_edit(lambda d: weather(d, "snow")).save("snow-review.png")
kit.call("weather", c, "snow")  # 等同于 weather(c, "snow")
c.save("forest-snow.photomind")
c.undo()  # 在内存中撤销整层飞雪
```

工具用同步函数，首参为画布。单独调用时，画布编辑遇异常自动回滚。在已有 `edit` 或 `try_edit` 中，外层统一提交或回滚，异常需传出外层才会触发回滚。文件写入等外部操作无法撤销。

交接多个技法时，可以在自己的工作目录中用 `from weather import kit` 导入已信任的模块，再用 `Path("TOOLS.md").write_text(kit.catalog(), encoding="utf8")` 导出短目录（先从 pathlib 导入 Path）。每行给出模块、签名和首行说明。把目录与模块一起保留，后续画师可以先阅读目录再决定用哪些。更改模块后重新导出，目录不会自动同步。

只导入可信模块。工程保存画出的内容，打开时不会自动加载工具代码。MCP 不提供执行这些函数的入口。
