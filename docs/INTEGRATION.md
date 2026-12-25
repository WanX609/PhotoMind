# 在命令行和 MCP 中接入现有 Agent

[六个真实工程的无头实测](AGENT_OBSERVATION.md)包含查询版本、首次看图、局部改稿和交接给旧客户端的结果。

## 默认入口与兼容方式

### 先选工作方式

Codex、Claude Code 和 DeepSeek Harness 可选用 [PhotoMind Integrations](https://github.com/WanX609/PhotoMind-Integrations#readme)。安装、更新和卸载说明随插件仓库维护。[下载插件包](https://github.com/WanX609/PhotoMind-Integrations/releases/latest)前请先[安装绘画引擎](START.md#安装和打开)。

- **无窗口创作**可直接使用 Python、CLI 或 MCP 来新建、观察、试画、改稿、撤销、管理版本和导出，无需安装桌面插件。常用入口见[操作对照](#操作对照)。
- **实时观看**可直接使用。要在观看中查看图层、请求 Agent 停笔或创建可编辑副本，可在桌面安装并启用[人机协作](../plugins/README.md)。接手前检查保存版和修订号，遇到版本变化先重新读取工程。
- **自定义快捷键**启用后，本机 Agent 可按[快捷键接口](../plugins/API.md#快捷键设置)合并修改用户的键位配置。窗口布局、插件安装和授权由桌面管理，绘画任务无需模拟键鼠。

### 实时开画

普通创作沿用 SDK 默认设置。Python、CLI 和 MCP 不主动启动桌面。Windows 用户可以提前点「等待下一幅画」，也可以在绘画中途打开「实时绘画」并选中画布。让绘画进程继续落笔，桌面端会在后续更新时发现它。要从第一笔开始看，再用下方的 `--watch`。

Windows 上，用户要观看时，可用可信的桌面程序路径一次完成建稿和等待首笔。下面的示例在仓库根目录执行。

```powershell
.\.venv\Scripts\python.exe -m impasto new "雨后" 1800 2400 --watch .\dist\PhotoMind-Portable\PhotoMind.exe
```

先保存空白工程，再复用已就绪的观看页或唤起桌面端。空白保存不会抢占观看页。命令返回的 `project` 是后续画稿路径，`watch` 为 `ready` 时用同一账户下的 Python 调用 `Canvas.open(project)` 或用 CLI 的 `apply` 开画。无需再次调用 `live.watch`。第一批笔触留到下一步提交。

`watch=ready` 确认观看服务已就绪。`watchTarget=registered` 表示桌面端还登记了这个工程，等待它首次落笔，登记保留十分钟。`unconfirmed` 表示仅确认就绪，例如连接到旧版桌面时。两种情况都沿用本次返回的路径。只有新画落笔后，观看页才会显示画面。上一幅已结束时自动切换，原标签保留。固定、暂停观看、另一个会话活跃或用户正在操作其他页面时，点顶部「新画」提示切换。

受限环境应先取得启动桌面和写入目标位置的权限。若只允许在工作区保存，可明确把标题换为工作区内的 `.photomind` 路径。若返回 `failed` 或 `unavailable`，保留已建工程，解决权限问题后只需用 `live.watch(桌面程序路径)` 重连。使用配对文件时直接按原流程建稿。不要为重试更换用户配置或启动另一套桌面环境。

### 保存位置与工具

Windows 上，CLI 和 Python 省略保存路径时使用 PhotoMind「设置 → 保存与导出」里的位置。创建后沿用返回的 `project` 路径，改动设置不会搬迁已有工程。显式路径优先。MCP 和指定根目录的 `Workspace` 始终在各自工作区内建稿、导出。

想把一种画法交给画师或另一个 Agent，用 `photomind reference authoring` 查创作示例，`photomind reference tool:名字` 查参数和带修订号的调用。MCP 使用同名主题。默认只看当前工作区里的文件，Windows 的个人工具可在[工具库](MANUAL.md#分享画笔)中明确交给工程的 Agent。外部会话可以带走一份独立的 JSON 或[纯数据包](KIT.md#跨工作区分享工具)。

MCP 默认提供 8 项。用 painting_reference 根据 topics 查笔刷和操作，create 建稿，info 取版本，preview 看图，find 定位，apply 修改，navigate 撤销恢复，export 导出。无 topics 时只给名称索引，传 full=true 可取原有详细参考。原来直接调用专用工具的客户端可在启动参数加 `--full` 恢复全部 23 项。CLI、Python 方法不受此开关影响。[专用工具记录](TOOLS.md)

从桌面版 0.19.0 或 Impasto 0.9.1 起，接手工程时可以调用 `info(project="study.photomind", brief=True)`，只看修订号和[图层简报](CLI.md#接力时先看简报)。简报和完整查询使用同一个工具。已打开的 Python 画布用 `c.summary(brief=True)`。桌面版 0.18.0 省略 `brief`。

知道上次看到的修订号时，直接用 `preview(project="study.photomind", since=revision)`。当前源码会在一次读取中检查已保存版本。相同版本只返回 `unchanged` 和零变化统计，不加载画笔或合成图片。要强制看图，显式给 `mode="color"` 或 `box`。未提交的实时笔迹不会出现在这项查询里。

交接时可以用原有的 `export(project="study.photomind", output="copy.photomind")` 复制全部版本。需要缩小文件时先用 `policy="compact", check_only=True` 查看格式，接收方也支持 v2 时再实际导出。详见[兼容与紧凑副本](CLI.md#给其他人或-agent-一份可编辑副本)。

长动作可以试画一次，再用短编号采用。通过同一条 MCP 连接先 `preview`，用当前版本替换 `REV`。

```json
{"project":"dusk.photomind","revision":"REV","box":[100,60,420,230],"actions":{"try":[{"op":"overpaint","box":[100,60,420,230],"sizes":[24,10,4],"budget":800,"threshold":8}]}}
```

满意后调用 `apply`，将返回的 `trial` 填在 `accept` 处。这里的 `within` 会检查画面有没有改出指定范围。

```json
{"project":"dusk.photomind","base":"REV","actions":{"accept":"TRIAL"},"within":[100,60,420,230],"box":[100,60,420,230]}
```

每个 MCP 服务实例最多保留最近一次成功的 `try`，占用一份在内存中的工程，图像缓存会释放。普通预览和失败的试画不替换它。成功采用、下一次成功的 `try` 或关闭连接后，旧编号失效。采用时直接保存已试过的笔迹，外部技法文件改动不会改变这份画稿。工程移动、底稿变化或其他程序已经保存时，重新预览。CLI 每次调用都是新进程，跨会话请用命名候选。

默认的 preview 传当前 revision，actions 可以只放一个观察请求。用 `[{"op":"find","hue":"red","limit":12}]` 同时拿到编号局部图和候选 ID，按 preview 的 box 查，全页最多显示 16 个。空页只返回元数据，要留意 next。用 `[{"op":"try_brushes","path":"M20 30 Q60 10 110 60","color":"white","size":12,"brushes":["dry_knife","ridged_oil"]}]` 在当前底色上比较同一笔。内层 size 是笔径，外层 size 是面板最长边。两者不会写工程，也不放进 apply。

修改后按需带图。MCP apply 加 `feedback="preview"` 返回缩略图，`feedback="changes"` 返回修改前、修改后和差异。CLI apply 对应 `--preview 新文件.png` 或 `--changes 新文件.png`。不指定时不额外渲染。重复请求命中 batch 缓存时只返回原回执。

CLI 的 `apply` 和 `stage-edit` 会先检查 PNG 目录和文件冲突。`stage-edit --overwrite` 只允许覆盖 PNG。工程保存后，如果 PNG 编码、写入或 MCP 图片转换失败，回执保留 `revision` 并带上 `feedback_error`。CLI 退出码为 0 且没有 `output`，MCP 省略图片。修改原稿时直接预览该版本，避免再次落笔。保存前出错或只读预览失败仍按错误处理。

Python 用 `c.save("art.photomind", feedback="changes", since=v).save("pair.png")`，v 为本轮开始的版本，默认比较上一版本。试画与采用详见下节。在会话间保存画法和搜索参数见[共享技法库](KIT.md)。

## 新作品放在哪里

`.photomind` 保留图层、可编辑笔迹和版本历史。首次保存才产生文件。可用 `project = doc.save(name="湖边", agent="Claude Code")` 创建独立工程目录并取得文件路径，之后用 `doc.save()` 写回同一工程。空白画布直接 `doc.save()` 也会自动命名。显式传入路径仍按原有规则保存。

- CLI 可用 `impasto new 湖边 2400 1600 --agent Codex`，也可省略标题。Python 和 CLI 默认写入系统文档目录下的 `PhotoMind/Codex/湖边/湖边.photomind`。
- MCP 的 `create` 用 `project="湖边"` 和 `agent="Codex"` 时只在授权工作区内分目录。使用返回的 `project` 继续绘制，重复创建会得到另一个工程。明确填写 `.photomind` 或旧版 `.impasto` 路径时不会改写位置。
- 优先使用指定的客户端名，然后是环境变量 `PHOTOMIND_AGENT`，最后尝试辨认会话环境。DSH 归到 DeepSeek Harness。无法识别时统一归到「其他 Agent」。客户端名称不代表模型版本。工作文件夹配对时请明确传入可写的配对路径。

新工程默认用 `.photomind`。已有 `.impasto` 继续读写，应用不批量迁移文件。`doc.export()` 默认生成 PNG，可用 `doc.export(format="psd")`、`doc.export(format="mp4")` 或 `doc.deliver()`。CLI 示例为 `impasto export 湖边.photomind --format mp4`。MCP 的 `export` 省略 `output` 时同样按 `format` 选择。默认存入工程同级的「导出」，重名加编号，回执中的 `output` 是实际位置。显式提供文件路径时沿用原规则。

## 在 Photoshop、Krita 和 Agent 之间交接

主分支支持分层 PSD 与 OpenRaster。首次拿到外部作品，用 `impasto import-layers artist.psd work.photomind` 建立独立工程。继续画、改笔和保存都用这个原生工程，再用 `impasto export work.photomind return.psd` 输出分层副本。想让 Krita 或 GIMP 继续画，也可以把输出扩展名换成 `.ora`。

已有原生工程时，优先将外部改稿接回原工程。先运行 `impasto info work.photomind --brief` 取当前版本，再用 `impasto import-layers edited.psd work.photomind --base REV --preview` 检查保留、局部覆盖、替换、增删的图层。确认后去掉 `--preview`。接收会以文件中的完整图层树为准，接收前的版本可撤销。外部文件与当前画布尺寸不同时，改用新工程打开。跨软件交稿请保留原文件和嵌入的颜色配置。

MCP 的 `create`、`preview`、`apply` 都可以用 `actions={"from_layers":"edited.psd"}`。用 `preview` 检查当前版本，再把返回的 `trial` 交给 `apply`，即可接收刚看到的改稿。图层限制、色彩选择和示例见[分层交换说明](LAYERED_EDITING.md)。

## 参考配色

只允许目测、需要精确色号或追求主观色调时，照常画即可。允许取色时，查询 `photomind reference reference_palette`。把原本的动作列表放入 `paint`，例如 `actions={"reference_palette":"reference.jpg","amount":0.8,"paint":[{"op":"stroke","path":[[10,20],[390,50]],"color":"#589ae1"}]}`。同一批命令就能[微调新颜料](COLOR_MATCH.md#guide-new-paint)，可用不同构图的参考图。MCP 沿用 `create`、`preview`、`apply`。Python 用 `with doc.reference_palette("reference.jpg", amount=0.8):` 包住要参考配色的绘画操作。工作区内的图片只需在这一步可读。

完稿后仍想校色，并且有同构图的照片或核色图时，查询 `photomind reference match_colors`。在 `preview` 传 `actions={"match_colors":"reference.jpg","amount":0.8}`，可选 `layer` 限定调整哪一层。返回 `trial` 时才有可采用的结果。用原 `base` 和 `actions={"accept":"试画编号"}` 调用 `apply`。纯命令行或换会话时，用 [stage-edit 保留候选](COLOR_MATCH.md#save-a-candidate-for-another-session)，也适用于 `from_layers`。

## 边改边看

窗口关闭时，CLI、Python 与 MCP 仍能建稿、试画、比较版本和交付，无需桌面程序或协作插件。普通创作保留中途加入的能力。用户要求离线、批量测试或测性能时，才在对应进程启动前设置 `IMPASTO_LIVE=0`。

若「实时绘画」未检测到画布，检查桌面端的「接收本机绘画」、是否使用同一个 Windows 账户，以及启动 Agent 的环境中 `IMPASTO_LIVE` 是否为 `0`。PowerShell 可用 `$env:IMPASTO_LIVE` 查看。若之前为测试关闭过，可在普通创作的终端中用 `Remove-Item Env:IMPASTO_LIVE -ErrorAction SilentlyContinue` 恢复默认，重新启动绘画进程或 MCP 后接着已有工程画。不要覆盖用户选择的离线设置。进程已经结束时，从工程目录打开保存版或回放。

人机交接按**保存版本**进行。长脚本应在可交付的阶段保存，或打开 `doc.autosave(path)`。收到 `impasto.DrawingStopped` 时结束当前写入，保留最后的保存版。重新接手时打开人交回的文件，先读当前版本与图层，再用新版本作修改基准。旧写入方不能凭先前的授权覆盖人刚改过的画面。

使用 Windows 桌面版时，本机用户可以从[实时绘画](../desktop/README.md#实时绘画)观看外部 Python、CLI 和 MCP 的绘制过程。Agent 仍按通常方式调用引擎，无需发送截图、增加保存次数或刻意放慢落笔。独立沙箱可通过用户选定的工作文件夹，把当次连接说明中的 `IMPASTO_LIVE_FILE` 值传给绘画进程。不要把一次性的路径留在全局配置里。

需要让人从开头观看时，绘画脚本先执行 `from impasto import live`，再调用 `live.watch(桌面程序路径)`，传入本机可信的 `PhotoMind.exe` 路径。窗口已进入「等待下一幅画」时可省略路径。返回 `True` 后开始落笔，传入程序路径默认最多等 20 秒，省略路径默认最多等 8 秒。不要在每一笔或每轮接力时重复启动。普通后台绘画无需这一步。

MCP 的 `create`、`apply` 和 `navigate` 可以直接传 `box=[左,上,右,下]`。收到一张 PNG 和可继续使用的 revision、frame，已命名结果保留在 refs。最长边默认至多 768 像素。box 只裁观察窗口，限制实际修改范围要另传 within。与 feedback 二选一，暂存和采用仍按下节的调用方式。未传 box 时沿用原回执。重复批次无需再次绘图。

若目标已经明确，可以在一条动作里查找并原位修改。下例会改「帆」层中命中指定矩形的三笔红色。匹配使用原笔颜色和候选边界框，笔触可能伸到框外。需要检查肉眼可见影响时先用 preview。

```json
[{"op":"update","ids":{"find":{"layers":["帆"],"hue":"red","box":[20,15,140,90]},"expect":3},"color":"#e7c571"}]
```

查询看到本次编辑先前动作产生的内容。expect 默认 1，支持 1 到 512。缺少、超出、条件错误都会中止整次修改。过滤项与 find 一致，除去 visible、limit 和 offset。可用 `painting_reference(topics=["match"])` 查看。CLI 动作同样支持这种写法。

## 看局部，存试稿，再采用

默认 MCP 用 `info(recent=4)` 查当前分支最近几稿的版本与名称。命令行对应 `impasto info art.photomind --recent 4`。`find(since=版本)` 只找新增或改过参数的对象，CLI 用 `--since`。恢复时可按 ID 调 `restore_marks`，按一层的局部框调 `restore_region`，或按整层调 `restore_layer_content`。注意[旧笔和像素补片的差别](SDK.md)。

MCP 的 `preview(since=版本)` 返回带定位框和局部的前后图，无可见变化只回计数。显式给 box 或 mode 时仍回图。mode 可选 color、gray、values 或 mirror。观察拼图没有可回写的 frame，要画局部坐标用普通 preview。MCP 在 apply 中加 `feedback="look"` 一次获得修改结果和此图，无变化时省略图片。命令行用 `impasto look art.photomind detail.png --since REV --mode gray` 或给 apply 加 `--look detail.png`，即使画面未变也会输出图片。重复批次命中原回执时不重新生成图片。

只想临时比较两至四个方案，可给默认 `preview` 传当前 revision 和 `actions={"choices":{"a":[{"op":"update","ids":["笔触ID"],"color":"blue"}],"b":[{"op":"update","ids":["笔触ID"],"color":"gold"}]}}`。返回原稿与候选同框的 PNG，外层 box 只裁图，size 限制单格长边。不会写文件或返回临时笔触 ID。要用一份结果，可以向 apply 提交对应动作列表。若动作涉及随机性并要求精确保留，先暂存候选。

需要准确采用一个方案时，默认 MCP 连续两次调用 apply，传相同的 project 和 base。第一次把 actions 设为下方对象，输出一张比较图和独立候选工程，主稿不动。第二次把 actions 换成 `{"accept":"options.photomind","choice":"warm"}`。暂存时可传 label，保存候选的总标题。用 `info("options.photomind")` 查看 choices 中的名称与版本映射。暂存和采用都不带 batch、within 或 feedback。用 `painting_reference(topics=["trials","revisions"])` 可按需取示例。

```json
{"stage":"options.photomind","choices":{"warm":[{"op":"stroke","path":[[40,30]],"size":8,"color":"orange"}],"cool":[{"op":"stroke","path":[[40,30]],"size":8,"color":"skyblue"}]}}
```

CLI 的 `stage-edit` 使用 `--json '{"actions":{"warm":[...],"cool":[...]}}'`，接受时加 `--choice warm`。完整 MCP 的 stage_edit 同样可以传一组具名动作列表，accept 传 choice。

采用 warm 后若在独立的上层补画，改选 cool 时给默认 MCP 的 apply 传**当前**工程版本作 base 和 `{"accept":"options.photomind","choice":"cool","replace":"warm"}` 作 actions。CLI 用 `accept art.photomind options.photomind --base REV --choice cool --replace warm`。替换按层核对，保留无关层和独立顶层。遇到冲突先看当前稿，不会自动覆盖后来补画的同一层。

默认 MCP 的 preview 可直接试画。传当前 revision、actions 和可选的 box、size，例如 `{"project":"art.photomind","revision":"当前版本","box":[0,0,160,160],"actions":[{"op":"overpaint","box":[24,24,90,90],"budget":180}]}`。返回试画 PNG、preview_only 和改动范围。外层 box 只裁观察窗口，内层 box 限定铺笔。试画时不混用 layer、only、without。普通预览仍可看历史版本。确认后用同一版号和动作调用 apply，要保留候选，可按上文的默认 apply 写法或用完整模式的 stage_edit 和 accept。

`impasto look art.photomind areas.png --box 40 50 120 140 --box 180 20 300 210 --grid 20` 用同一份快照展示原图和最多四个局部，刻度对应原画布像素。MCP 的 `look` 接收 boxes、size、grid。

`impasto stage-edit art.photomind a.photomind pair.png --base REV --json '[{"op":"stroke","path":[[10,20],[65,85]],"color":"blue"}]'` 创建独立候选文件并输出原图、试画结果和差异。支持普通动作，暂不接受 batch。默认根据像素变化裁图，指定 --box 只限制观察。MCP 用 `stage_edit(project,candidate,base,actions)`。

暂存回执中的 `revision` 是原稿的基准版本。若收到 `feedback_error`，按 `candidate` 路径查看已保存的候选，例如 `impasto review a.photomind review.png`。具名方案仍按回执中 `choices` 的顺序展示，无需重新试画。

确认画面后可用 `impasto accept art.photomind a.photomind --base REV` 或 MCP 的 `accept` 直接采用该文件的当前内容。候选必须是当前版本的直接下一版，原稿变更后要重新试画。每次采用产生一个可撤销版本。试稿文件独立保留。只采用自己信任的工程。

## 在现有画面试笔

CLI 运行 `impasto try-brushes art.photomind tips.png --recipe '{"path":[[20,60],[160,42]],"size":24,"color":"#eac578","brushes":["fan","wet_push","palette_knife",{"brush":"relief_stroke","height":4}],"box":[0,0,200,110]}'`。MCP 工具 `try_brushes` 接收相同的 recipe 和可选 base。每个方案都从原版本独立开始，box 只裁切观察范围。试笔不会提交。

apply 支持 `{"op":"follow_stroke","source":"$edge","offset":2,"span":[0.2,0.8],"color":"white","size":3}`。edge 是前一步笔触或多边形的别名。也可使用现有 ID。结果为独立新笔触。使用 `{"op":"relief_stroke","path":[[20,60],[160,42]],"color":"#eac578","size":24,"height":3,"light":[-1,-1,1]}` 时，每笔的局部高度单独计算，光影随独立位图保存，可变换或删除。改光需重绘。

## 选中预览与厚涂

在 CLI 用 `impasto preview-selection art.photomind check.png --query '{"box":[10,10,180,180],"limit":6}' --indices 0 --variants '[{"translate":[4,0]}]'`。MCP 工具 `preview_selection` 接收同样的 query、indices 和 variants，直接返回元数据及图片。query 为 find 的查询参数，编号对应原页行号。沿用此前的编号时将 revision 传入 base，工程有更新时会拒绝。最多选 16 项、比较 4 个独立变换。编号展示源路径，遮挡和笔宽可使实际覆盖不同。

apply 支持动作 `{"op":"impasto","path":[[16,22],[80,30]],"color":"#b45624","secondary":"#ffd675","size":24,"ridges":3,"as":"paint"}`。后续动作可用 `"$paint"` 一起移动这些笔触。普通 stroke 也能用 loaded_oil、wet_oil、dry_knife。

## 查询旧笔

`impasto find art.photomind --box 20 20 120 100 --color "#886655" --tolerance 12 --limit 8` 和 MCP 的 `find` 返回 revision、columns、rows、对应的 ids、checked 和下一页偏移 next。跨层搜索同一色系可用 `--hue red` 替换 `--color`，默认容差为 15 度。用 `--visible` 逐个验证本页候选对框内合成的影响，空页也可能有下一页。详见 [SDK](SDK.md)。

## 框选与试移

可选的 CLI `--shading` 或 Python、MCP 的 `shading=True` 会把两个控制点都位于框内的渐变和局部光影一起选中。它们的覆盖可能远大于选框，可以做仿射变换，不支持 push 或 mesh。默认关闭。

`impasto focus art.photomind area.png --box 20 20 120 100 --layers ink --limit 8` 或 MCP 的 `focus` 会返回全图、原局部和临时隐藏所选路径后的局部。图中红框仅标示位置。元数据含 revision、中心、按图层分组的索引范围、分页 ID 和完整 selector。分页只影响 ID 列表。图层可用唯一名称或 ID，指定组不会展开子层。

把返回的 revision 作为 base，把 selector 原样放在 preview-edit 或 apply 的首个动作的 ids 中。例如：

```json
[{"op":"transform","ids":{"box":[20,20,120,100],"layers":["ink"]},"translate":[5,-2]}]
```

选择器按动作执行时的画布求值。连续动作要保持同一批对象时，使用具体 ID 或标签。旋转和缩放时可将返回的 center 用作 origin。Python 试稿参见[改稿速查](QUICK_EDIT.md)。

选取可见、未锁定绘画层内所有顶点或中心线采样点都在框内的多边形与笔触。排除右边和下边，忽略笔径。可能选中被覆盖、被蒙版隐藏的路径，也可能漏掉跨界路径。湿混、擦除、滤镜和笔径可能使框外画面变化，提交前可用 preview-edit 检查。

提供三种入口。已有 Python 环境时可直接 `from impasto import Canvas`，绘画循环、数值运算与大量取色都在一个进程中完成。有终端的 Agent 可以执行 `impasto`，支持 MCP 的客户端也能在会话里直接收到图片。三者共用原生工程、修订号、图层和操作 ID。无需安装 Skill 或启动模型服务。

如希望 Agent 在开始时看到少量绘画建议，可单独提供[可选 Skill](../extras/impasto-paint/SKILL.md)。它只列出常用入口，安装包不会向客户端写入提示或配置。

## 给长期改稿留名字

`doc.name_version(doc.version, "第一稿")` 给已提交的版本命名，随后正常保存。CLI 可用 `impasto name-version "画.photomind" 版本ID "第一稿" --base 当前ID`。清空名称即可移除。原操作名、笔触时间、撤销栈和版本 ID 都不改变，`history` 在有名字时额外返回 `name`。

`doc.fork(版本ID)` 从旧稿创建独立工程，保留到该稿为止的图层和历史，需另选文件保存。`doc.restore(版本ID)` 在当前分支末尾追加一次恢复，可撤销，保留之后的改稿。

## 命令行入门

连续改稿时，`impasto review art.photomind compare.png REV1 REV2 HEAD --size 320` 将 2 到 6 个版本按顺序排成一张图。REV1 和 REV2 替换为历史记录里的版本 ID，HEAD 指当前稿。可加 `--box 0 0 300 200`。MCP 调用 `review` 传同样的 `revisions` 列表。把整张图的横坐标减去对应的 `panels[i].left`，再使用该项的 `frame` 取色或落笔。历史稿的坐标框不能直接改写当前稿。

以下示例在 Windows 项目根目录执行。已激活环境时可以直接用 `impasto`，其他平台可用 `python -m impasto`。每段示例用新建的目录，反复试验不会改到之前的画。

```powershell
$tool = ".\.venv\Scripts\impasto.exe"
$folder = New-Item -Type Directory -Path ".artifacts\sketch-$([guid]::NewGuid().ToString('N'))"
$file = Join-Path $folder.FullName "sketch.photomind"
$doc = & $tool new $file 480 300 | ConvertFrom-Json
$request = Join-Path $folder.FullName "marks.json"
@'
[
  {"op":"gradient","start":[0,0],"end":[0,300],"color1":"#223552","color2":"#efa377"},
  {"op":"layer","name":"光","as":"light"},
  {"op":"stroke","path":[[70,175,0.18],[215,169,1],[405,130,0.06]],"color":"#ffeaba","size":24,"brush":"filbert","as":"beam"},
  {"op":"tag","name":"光迹","ids":["$beam"]}
]
'@ | Set-Content -LiteralPath $request -Encoding utf8
$paint = & $tool apply $file --base $doc.revision --input $request | ConvertFrom-Json
& $tool preview $file (Join-Path $folder.FullName "crop.png") --box 160 90 320 210 --size 480
& $tool sample $file 215 169
& $tool diff $file --without $paint.refs.beam
& $tool preflight $file psd
& $tool export $file (Join-Path $folder.FullName "light.psd") --revision $paint.revision
& $tool export $file (Join-Path $folder.FullName "light.png") --revision $paint.revision
```

人可以另开终端运行 `impasto view <工程路径>` 实时跟随保存。也可以在 Windows 将文件拖到[打开画室.cmd](../打开画室.cmd)。`Ctrl+C` 结束查看器。观看暂存过程见[实时观看](VIEWER.md)。

### 操作对照

| 目的 | CLI | MCP 工具 |
|---|---|---|
| 先看动作和笔刷名称，或直接查一项 | `reference index`、`reference stroke` | `painting_reference()`、`painting_reference(topics=["stroke"])` |
| 查看全部动作签名、笔刷和请求样例 | `reference` | `painting_reference(full=true)` |
| 新建、读取当前状态和标签 | `new FILE W H`，`info FILE --tags`，`tags FILE 高光` | `create`，`info` |
| 看局部、读原图色 | `preview FILE OUT.png --box L T R B --size 512`，`sample FILE X Y` | `preview`，`sample` |
| 查询操作、批次和路径 | `ops FILE --layer ID --offset 0 --limit 32`，`inspect FILE ID` | `operations`，`inspect_mark` |
| 找局部影响、量化试去或改图 | `probe FILE X Y`，`diff FILE --before REV` | `probe`，`changes` |
| 试画，返回局部图与全图影响 | `preview-edit FILE OUT.png --box L T R B --input request.json` | `preview_edit` |
| 写入一次修订 | `apply FILE --base REV --input request.json` | `apply` |
| 查看历史、撤销、重做、恢复 | `history FILE`，`undo FILE --base REV`，`redo FILE --base REV`，`restore FILE OLD --base REV` | `history`，`navigate` |
| 预检和交付 | `preflight FILE psd`，`export FILE OUT.psd` | 默认 `export(check_only=true)` 可只查不写。完整模式也提供 `preflight` |
| 指定平面图像尺寸 | `export FILE cover.png --output-size 1200 800` | `export` 和 `preflight` 可传 `output_size=[1200, 800]` |
| [绘画过程视频](EXPORT.md#绘画过程视频) | `export FILE OUT.mp4 --speed 2 --resolution 1080` | `preflight` 可先查询帧数，`export` 指定 `format="mp4"`，可传 `speed` 或 `duration` 以及 `resolution` |

`impasto 命令 --help` 列出各参数。正常结果以 UTF-8 JSON 输出，命令行解析错误退出码为 2，修订或覆盖冲突为 3，其他运行错误为 1，运行错误写入 stderr。`apply` 还支持 `--json` 和直接从标准输入读取 UTF-8 JSON。Windows PowerShell 5 管道可能转换非 ASCII 字符，中文优先使用 UTF-8 文件和 `--input`。

在 Windows 上，Agent 通过管道接收 Python 的 `print` 时，解释器可能仍按系统代码页输出。若接收方使用 UTF-8，启动脚本时可加 `python -X utf8`，或在当前 PowerShell 会话设置 `$env:PYTHONUTF8 = "1"`。SDK 导入时保留宿主进程自己的编码设置。

## 用同一个请求完成多步绘画

`actions` 为按顺序执行的列表，`op` 对应 `reference` 列出的 SDK 方法，其余字段为具名实参。用 `as` 保存本次调用中的新 ID，后续通过 `layer`、`parent` 或 `ids` 引用 `$名字`。别名仅在这一组有效，长期引用用返回的 ID 或 `tag`。一次失败整组回滚。超过 32 个返回值时压缩回执，可通过 `ops` 分页找回每笔。允许使用内置笔刷或 `"brush_file":"paint.brush"`，自制和转换见 [SDK](SDK.md)。

```json
{
  "base": "从 info 读取当前 revision",
  "label": "树冠",
  "batch": {"layer": "目标图层 ID", "request_id": "leaves-001"},
  "actions": [
    {"op": "strokes", "paths": [[[52,53],[59,51]],[[72,64],[77,59]]],
     "colors": ["#c34919","#edba53"], "sizes": [9,12], "brush": "filbert"}
  ]
}
```

- 有标签时，`info` 返回简明的 `tag_ids`，需要大量成员的完整 ID 用 `info --tags` 或 `tags FILE 标签名`。也可直接按名字操作整组，如 `{"op":"transform","ids":{"tag":"高光"},"translate":[16,-9]}`。这个名字由 Agent 自选，找不到时整组回滚。
- 只给 `actions` 时走普通事务。批次模式指定 `batch`，只接受绘画动作。重画时加 `batch.replace` 指向原批次 ID，选一个新的 `request_id`，再次读取当前修订。批内有手工修改时默认拒绝覆盖。同一次批量写入遇到通信中断，可原样重发带 `request_id` 的请求，`batch.replayed` 表示命中旧回执。原批次所在修订可能已经不是当前版本，查看 `batch.revision` 与顶层 `revision`。
- `preview` 返回的 `frame` 含 `revision`、`box`、`size`。把该对象原样放进 `stroke`、`strokes`、`erase`、`polygon`、`brush_fill`、`flow_fill` 或 `blend_edge` 内，就能使用预览中的局部坐标。笔宽、间距和湿混距离仍以画布像素计。`sample` 接受相同的 `frame`。默认取原图颜色，缩放插值色可能不同。版本过期后要重新观察。选定图层预览不改变当前绘画层，落笔请明确 `layer`。
- `flow_fill` 用两条同向开放轨道 `start` 和 `end` 以及色标列表 `colors` 排笔。可用 `as` 给这批 ID 起名，在普通编辑里用 `push` 局部推形。用 `tune` 修改既有滤镜的强度。见[曲面铺色和局部修形](SDK.md#沿曲面铺色和局部修形)。
- `probe` 按从上到下的顺序试去局部候选，每页最多 64 个，检查 `next` 继续查询。`changed` 指该笔单独缺失时当前像素 RGBA8 发生变化。边界框相交不等于实际着色，遮挡和同色重叠可能令单笔差值为零。涂抹和滤镜还可能从区域外带入颜色。用 `diff --without ID...` 比较整画，用 `--box` 约束统计区域。观察操作都不会提交。
- 导出按后缀选择格式，CLI 与 MCP 默认拒绝覆盖结果，可明确传 `--overwrite` 或 `overwrite=true`。建议固定同一 `revision` 交付多种格式。原生工程保留所有笔触和历史。[格式兼容性及 Photoshop 实测](EXPORT.md)。

## 试画与框外检查

`preview-edit` 接受与 `apply` 相同的请求。它在内存中试画，不写项目和撤销历史，不消耗新批次请求 ID。返回框内提案图、全部变化边界、`changes.inside` 和 `changes.outside`。`frame` 仍指向已保存的基准版本。提交时可选 `apply --within L T R B` 或 MCP `within=[L,T,R,B]`，只要合成图在框外有改变就拒绝保存。常规提交不做全图比较。范围检查针对当前可见的 RGBA8，不能防止隐藏层或标签变化。

运行 [examples/try_eye.ps1](../examples/try_eye.ps1) 在样例副本上验证。初始高光小框会漏掉 273 个变化像素，所以第一次提交被拒绝，工程文件摘要保持不变。扩大到眼睛范围后，1,179 个变化像素全部位于框内，试画 PNG 与实际提交后的局部图完全相同。

## MCP 客户端配置

自行编写客户端时，可在同一条 stdio 连接里连续调用 `info`、`preview` 和 `apply`。每次查笔都重启服务会重复支付启动成本。[同一幅画连续预览五次的测量](../experiments/reports/BARE_CANVAS.md#交付核验)包含客户端初始化和关闭。

在项目根目录安装 `python -m pip install ".[mcp]"`，开发环境 `.[dev]` 已包含此项。在支持本地 stdio 的客户端中添加下面的配置。请将两条绝对路径改为实际程序和已存在的独立画作目录。

```json
{
  "mcpServers": {
    "impasto": {
      "command": "D:/PhotoMind/.venv/Scripts/impasto-mcp.exe",
      "args": ["--root", "D:/PhotoMind/.artifacts/paintings"]
    }
  }
}
```

也可用 `impasto mcp --root 目录` 或 `python -m impasto mcp --root 目录`。连接基于 [MCP Python SDK](https://github.com/modelcontextprotocol/python-sdk) 的 [stdio](https://modelcontextprotocol.io/specification/latest/basic/transports)，没有额外网络监听。发生冲突后重新调用 `info` 确认版本，重新观察再改。

服务仅接受工作区内的相对路径，限定原生工程、笔刷与支持的图像输出类型，不提供任意脚本执行、目录枚举或任意文件读取。只挂载可信的本地绘画目录，目录内有同权限进程同时替换符号链接时路径检查不能提供进程级隔离。大批量绘画请使用 Python SDK，避免用模型上下文传送数万条坐标。
