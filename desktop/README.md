# PhotoMind · Windows 桌面版

[山湖小屋同底稿对照](../experiments/reports/BRUSHWORK.md) · [画廊](../experiments/gallery.html#brushwork) · [Agent 接入](../docs/INTEGRATION.md) · [自建技法](../docs/KIT.md) · [导出限制](../docs/EXPORT.md)

双击桌面上的 **PhotoMind**，也可以从开始菜单打开安装版。可将一份工程或图像拖到程序图标上。运行时请保留整个目录。本机版仅构建了 Windows x64，依赖 .NET 9 Windows Desktop Runtime 和 Edge WebView2 Runtime。绘画、回放和文件保存都在本机完成。无需另开浏览器、启动服务或配置模型。

## 安装和更新

- **安装版**　在 Windows x64 运行 `PhotoMind.Studio-win-Setup.exe`，使用当前账户安装，从开始菜单打开。安装程序会检查 [.NET 桌面运行时和 WebView2](https://docs.velopack.io/packaging/bootstrapping)，缺少组件时可能需要联网。安装版向 Windows 注册 `.photomind` 工程的打开方式。保留已有的文件关联。
- **便携版**　完整解压 `PhotoMind.Studio-win-Portable.zip`，启动最外层的 `PhotoMind.exe`。不要拆出内部的 `current` 文件夹，也不要用新版覆盖正在运行的便携目录。
- **设置 → 软件更新**　选择可信的发布文件夹，其中应有 `releases.win.json` 和对应的更新包。可使用团队共享或同步的文件夹。若发布时已预设更新地址，可直接检查。可以关闭启动时自动检查。发现新版本时齿轮上会出现小圆点，点击「下载更新」，有空再选「重启更新」。先保存修改和工程约定、处理未发送的指令、退出观看，等创作和导出结束。配置和工程存放在应用目录之外。
- 仓库里的开发版用于调试。已发布的更新只替换安装版或便携版，外部 Agent 独立安装的 SDK 和自建环境保持原样。

## 保存与恢复

桌面编辑在停笔约 1.2 秒后后台备份。持续修改时约每 8 秒提交一次最新快照，写盘时间另计。恢复副本在本机账户的 `%LOCALAPPDATA%\PhotoMind\Recovery`，和原稿分开。状态栏「已备份」仅表示最新编辑已写入副本，仍需 Ctrl S 保存原工程。试画在采用后才进入工程。存储失败会提示并重试。刚刚落下、尚未写入副本的笔触在异常断电时可能丢失。

重启会提示打开上次的编辑副本和未写回的 Agent 工作稿，也可以在左上菜单选择「恢复工程」。打开后检查画面，另存到新位置。放弃修改会丢弃对应桌面恢复副本。正常退出时可保存、全部保存、放弃或取消；若在导出或创作，先结束任务。无头 Python 画稿可用 `doc.autosave(path)` 在每次提交时直接保存，`doc.autosave(None)` 关闭。

## 在画布里用 Codex 创作

1. 在「设置 → Agent 连接」选 **Codex** 和 **CLI**。本机需有已登录、支持 [App Server](https://developers.openai.com/codex/app-server/) 的 Codex。主会话可以直接写「画一片黄昏的海，1600 × 1000，命名为晚潮」。已有工程在画布下方输入修改要求。没有指定首选客户端时，检测到本机 Codex 也会提供这个入口。
2. 确认要求后点「开始创作」。这一步使用本机 Codex 的账号和模型额度。空白画布默认不传预览，已有绘画可附长边最多 640 像素的合成图。框选时预览只包含选区，模型仍能读取和修改完整的工作副本。工程约定需手动勾选。
3. 原画布显示最近收到的预览。点击右下角「对比原稿」或在画布上按 `\` 切换原稿和实时预览。可以平移、缩放、切换标签，或在下方输入补充要求并按回车。点进度文字查看反馈，点方形停止按钮中断任务。停止后接收最后一次写入副本的版本，尚未保存的预览不会写回。一次运行一个任务。
4. 下次在同一个工程继续输入要求，默认续接上次会话，也可以勾选「开启新会话」。修改过原文件名、路径或换了文件身份后会重新开始。需要换客户端时选「手动交接」。其他客户端、MCP 和独立 API 配置的行为见下文。

首次运行会保存工程，重名自动编号。每轮在 `文档\PhotoMind\Agent` 下的专用目录工作，脚本可以复用。写回前核对原稿、历史和画布尺寸。原稿同期有改动、旧版本被重写或工作副本损坏时，不覆盖原稿。点击任务状态里的「查看工作副本」可找到独立文件。意外退出后，在原工程的创作确认页也能看到未写回副本的入口。

绘画引擎在本机运行。交给 Codex 的指令、勾选的预览和它读取的内容按其账号和模型配置处理。PhotoMind 不接管模型循环。仅在确认任务后启动客户端，要求限定工作目录，不自动批准额外权限。接收不到实时预览时，仍可在本轮结束后检查已保存的工程。

## 第一次试用

1. 主会话的「最近打开」按最近打开或保存时间显示四幅作品，包括 Agent 保存的工程。点击顶部「工程目录」可查看历史工程并重新定位移走的文件，也可以按名称或路径搜索。已经打开的工程会切回原标签，关闭过的会重新打开。进入有绘画历史的工程，点右上角「回放」。空格暂停，左右方向键逐步查看，拖进度条定位，Esc 退出。切换「逐笔回放」和「工程历史」可以分别看落笔和整次修改。
2. 退出回放，按 B，点顶部画笔名称或在画布上单击右键，用中文或英文名搜索预设，按 ↑ ↓ 选择，Enter 确认。涂抹、混色和橡皮的样张带有底纹，方便看出它们如何改变已有笔迹。`[` 和 `]` 调整笔径，E 橡皮，I 取色。按住 Alt 单击可临时取色，D 恢复黑白。拖动右侧面板的左边缘调整宽度，松手记住，双击恢复默认。聚焦分隔线后也可用左右方向键微调，Enter 复位。按 Tab 收起面板。空格拖动画布，Ctrl 0 适应窗口，Ctrl 1 查看原大，Esc 取消当前笔画。
3. 选择「自动铺笔」，试一下厚涂油彩、湿油彩或干刮刀。可先框选一块区域，限制所有笔触或只限制最细一档。试画时按 `\` 切换预览与原图，点「采用」后会得到可继续编辑的笔迹。「取消」丢弃试稿。Ctrl Z 一次撤回整次铺笔，Ctrl Shift Z 重做。
4. Ctrl S 保存为 `.photomind` 原生工程，保留画笔、图层和历史。Ctrl Shift S 另存副本，Ctrl O 重开。成图从右上角导出，支持 PNG、JPEG、WebP、TIFF、分层 PSD 和 OpenRaster。用「交付 Photoshop」可一次导出同一版的 PSD、PNG 和原生工程。需要合并时先列出影响范围，确认后只在导出文件中合并。系统登记了 Photoshop 时，导出后可以直接打开 PSD。

试画中可以切换工程。回来时可接着看预览。在另一张画上开始试画时，前一张的参数会保留，预览图会释放。点「重新试画」即可再看。

「新建画布」支持预设、上次尺寸、自定义像素、交换宽高和透明背景。主会话的比例菜单可先选尺寸，也可输入「新建 4K 画布」。桌面编辑上限为单边 8192 px 且不超过 1600 万像素。A4 预设为 2480 × 3508 像素、300 ppi。菜单列出的单层大小仅计 RGBA8 像素，实际内存还包括渲染、历史和预览。参考 [Procreate 新建画布](https://help.procreate.com/procreate/handbook/gallery/gallery-create/)。

点击底部尺寸或左上角菜单，选择「图像大小」(Ctrl Alt I) 或「画布大小」(Ctrl Alt C)。前者默认锁定比例并重绘可编辑笔迹。单独改打印分辨率不改变像素，PNG、JPEG、TIFF 和 PSD 会携带该信息。后者通过[九点定位](https://helpx.adobe.com/photoshop/desktop/crop-resize-transform/resize-adjust-resolution/change-the-canvas-size.html)调整边界，保留作画时的纸面、取色和笔触。旧笔迹在扩边时有可能重新露出，图层蒙版会裁到当前尺寸。均可撤销，保存后可从历史返回。

Agent 可以通过已有的 `apply` / `preview_edit` 调用 `{"op":"resize","mode":"canvas","width":2400,"anchor":"left"}`。Python 中用 `doc.resize(2400)` 等比缩放，`doc.resize(ppi=300)` 只改打印分辨率，`doc.resize(2400,1600,mode="canvas",anchor="bottom-right")` 固定右下角。局部保护范围和整张改尺寸互斥。跨尺寸比较会返回前后尺寸和预览，不能直接统计同一坐标的像素差。

在「导出 → 绘画过程视频…」里选 15、30、60 秒或完整回放，预览会显示最终构图、实际输出尺寸和透明区域底色。导出时可以继续编辑或切换标签。若在实时观看，先点「打开保存版」。需要本机支持 libx264 的 FFmpeg。[范围与限制](../docs/EXPORT.md#绘画过程视频)

「交付 Photoshop」和「PSD」默认使用 16 位线性 sRGB，不加静态对色层。Photoshop 询问色彩配置时选保留嵌入的配置。继续编辑时保留该配置，发布单张图时再转换到目标色彩空间。旧应用不支持时可选「PSD 兼容版」，该版本使用 8 位 sRGB，部分半透明图层叠加可能偏暗。见[导出实测](../docs/EXPORT.md)。

在「设置 → 外观 → 实时绘画」中开关「跟笔放大镜」。实时观看、创作和逐笔回放时，右上角的小窗显示当前笔迹附近的细节。拖动或用方向键移动，拖动底部两个角或按加减键调整大小，滚轮单独缩放小窗内容。双击复位到右上角。圆环指向当前笔触范围的中心。内置示例按最后一笔改变的像素范围定位，旧版实时预览没有坐标时用画面差异估计并标「≈」。铺满画布时显示全景。连续跨区会拉远，预览每秒最多更新约 12 次，关掉后停止取样并释放小窗。位置标记不会写入画面。

逐笔回放默认「自动」。从此版本起记录每次真实落笔提交的 UTC 微秒时间，`doc.stroke_times(revision)` 按绘制顺序返回每笔的时间。一次 `strokes` 调用中的多笔同时提交，共用时间戳，不会虚构笔间停顿。自动模式压缩超过 1.5 秒的空档，并分帧展开大批笔触。「实录」保留原始间隔和同时提交的批次。左右键仍可逐步检查。旧稿没有时间数据的段落按各轮耗时估算，超过两分钟的间隔和预生成示例按总步数估算。屏幕刷新和实际渲染吞吐量会影响可见帧数。

回放按实际记录排序。内置《海岬灯塔》有 58,159 步，包括画笔、形状和渐变。预生成的逐笔回放以半分辨率按需解码，速度以步数计。新工程会保存一次编辑跨多个图层落笔的先后次序。旧工程只在能够确定先后的地方逐笔展开，无法排序的混合修改、删除和整体调整保留为一次编辑。普通图片从导入后的操作开始记录。回放不改变撤销位置。

## 工程目录和导出

悬停点「⋯」或右键工程。固定影响目录顺序，主会话仍按使用时间排四幅。移除仅隐藏记录，手动打开后重新收录。关闭工程后可重命名原生文件，已交付的图片不改名。创建副本会带上已提交的编辑和历史。离线磁盘可以重新接入，也可以点击「重新定位」选择对应工程。

- 「导出」可快速沿用上次成功的格式与尺寸设置。同名自动编号。普通导出仍可手动指定位置。视频记住上次成功使用的时长、分辨率和透明底色。导出历史可打开文件、打开文件夹和复制路径。
- 「尺寸与预设」按比例调整成图，不改变工程。预览尺寸基于所选格式，PNG 和 JPEG 的大小按缩略图估计，实际大小取决于画面内容。无头绘画可用 `doc.export("分享.png", output_size=(1200,800))` 直接指定最终像素尺寸。
- 「工程目录 → 批量导出」选中多份工程，逐个读磁盘版。出错会保留已完成的文件，可只重试失败项。批量导出 PSD 和 ORA 使用严格策略，需合并图层时改走单项确认。取消会在编码完成前后的检查点生效。

## 工作区与诊断

「设置 → 工作区」可开启恢复上次工程标签。未访问的标签只记住位置，切换时才载入画布，不会让上次的 Agent 重新执行任务。拖动标签调整次序，中键关闭，右键可复制路径。Ctrl Tab 切换，Ctrl Shift T 重新打开刚关闭的工程。窗口恢复到当前屏幕可见范围内。

设置页按 Ctrl F 搜索。可按区块重置外观、观看模式、编辑器或首选 Agent，不动 API 密钥。工作区只清理可重建的预览缓存，不清理工程、导出、恢复副本或个人工具。「问题反馈」会生成可编辑、可复制的本机草稿，不发送给任何服务。日志位于 `%LOCALAPPDATA%\PhotoMind\Logs`，保留两份各约 128 KB 的操作时间和成败记录，不写入指令、路径或返回内容。

## 会话与模型

拖动标签旁的空白处移动窗口，双击切换最大化和还原。右上角关闭窗口时会检查未保存的修改和进行中的任务。再次启动桌面应用会在原窗口开一个会话。带工程路径时打开或定位该文件，`--watch` 进入实时观看。Windows 使用 [WinForms 单实例激活](https://learn.microsoft.com/en-us/dotnet/api/microsoft.visualbasic.applicationservices.windowsformsapplicationbase.issingleinstance?view=windowsdesktop-9.0)，独立自测窗口不参与转发。

在画布指令栏直接查看 Agent 和模型。模型随客户端分别记住，选「默认模型」可交还给客户端。[Codex](https://developers.openai.com/codex/app-server/) 与 [Antigravity](https://antigravity.google/docs/cli/reference/?app=antigravity) 可点「获取模型」更新列表，查询不发送工程。Claude Code 可选 [模型别名](https://code.claude.com/docs/en/model-config) 或手填 ID。Codex 在画布内启动或恢复会话时会传入模型，本机外部命令行启动通过 `--model` 指定。通过 Cursor、DeepSeek Harness 等手动交接时，请在对应客户端选择模型。画布只显示 Agent 名称，设置中也会说明在哪里选择。已开始的创作沿用当轮模型。

## 持续改稿

打开右侧「历史记录」，点一行可在当前分支内前后移动。点行末的「···」或底部「全部版本」可以浏览所有分支，拖动中间分隔线比较两个画面。每页按需取 60 个版本。可给一稿起名，下一次保存时写入原生工程。命名不添加笔画或撤销步骤。点「从此版本创建副本」会另开标签，点「恢复为新版本」会保留现有历史。

Agent 在本机完成一次可识别的改稿后，历史面板可以直接比较本轮前后的画面。已保存工程还会在本机记住缩放、画布位置和选中图层，移动文件或改变尺寸时可能重新适应窗口。

## 实时绘画

从顶部「实时绘画」进入。观看标签只读，收到新画面时不会抢走当前标签的焦点。交互参考了 [Miro 的跟随功能](https://help.miro.com/hc/en-us/articles/360013358479-Attention-management) 和 [Visual Studio Live Share 的主动跟随](https://learn.microsoft.com/en-us/visualstudio/liveshare/use/coedit-follow-focus-visual-studio)。在 PhotoMind 里放大、平移仍能继续观看。

|你现在想做什么|怎么操作|
|---|---|
|Agent 已经在画|点「实时绘画」，选正在画的工程。可随时从画面左上角切换来源。|
|还没发指令|点「如何让其他会话画画 → 复制并等待绘画」，把说明连同任务发给 Agent。已接入的会话可直接用「等待下一幅画」。|
|另一个会话在独立沙箱里|点「通过工作文件夹连接」，选择那个会话能读写的本地目录。点「复制说明」发给它，在这个目录里运行绘画脚本。一个连接供一个绘画进程使用。|
|停下来看细节|空格暂停观看，再按一次回到最新画面。滚轮缩放，拖动画面平移，`0` 适应窗口，`1` 原始尺寸。暂停、切换标签和退出观看都不影响对方创作。|
|画完了想继续改或看每一笔|点「打开保存版」，在编辑器内点「回放」。如果该工程已打开，切回原标签并保留本地修改。|

**什么能看到**　使用本次构建随附的 Python、CLI 或 MCP，落笔、图层调整、试画和撤回都会更新。桌面程序需要开着，刚打开时要等绘画进程下一次更新。已运行的旧版 MCP 需要换到新版并重新连接。只传最终 PNG、远端机器和未接入引擎的其他软件没有实时笔迹。

从命令行用 `PhotoMind.exe --watch` 可直接进入等待页。已有窗口会打开实时绘画标签。其他会话同时请求观看时，各自保留标签，在后台接收最近的保存版，切换时恢复画面。前台仅渲染选中的实时流。

### 人机协作（可选）

在设置的「插件」中获取人机协作包，检查来源与权限，安装后手动启用。插件关闭时只保留轻量观看。未配置在线发布源的本地构建可从随附目录获取同一份包。插件更新、回退、移除及社区包格式见[插件说明](../plugins/README.md)。

- 启用后，观看页使用编辑器的画布、工具和图层栏。正在写入、等待下一笔或在播放未追完的笔迹时保持锁定。可以查看图层、缩放、平移，也可以从已保存版本打开独立副本。
- 支持停止的本机绘画进程可收到「停止绘画」请求。确认后，当前画布交回最近的保存版，丢弃未保存的预览。只终止这份画布的写入权，其他画布继续。程序在后续写入时收到 `impasto.DrawingStopped`。不会强行关闭外部 Agent。
- 等保存版与画面一致后点「接手编辑」，用画笔或移动工具修改，再保存并交给 Agent。等待中的旧客户端或配对文件夹没有停止协议，可以独立改副本。意外断开时优先恢复上次保存的工程。
- 直接在其他工具改写文件仍可能产生冲突。保存前核对磁盘状态，有冲突时另存副本，避免覆盖双方的改动。

如果希望现场观看从第一笔开始，在绘画脚本开头用 `from impasto import live` 和 `live.watch(r"D:\PhotoMind\PhotoMind.exe")`，路径换成本机程序的实际位置。已经启动 `--watch` 则用 `live.watch()`。它只在开始前等一次，观看页就绪时返回 `True`，默认 8 秒超时返回 `False`，不限制后续绘画速度。连续提交仍可能合并显示。

连续改稿时，观看标签跟随同一原生工程的同一路径。多个绘画进程交接时，成功保存的先后决定版本顺序，撤销后保存同样有效。另存副本不会把原窗口切走。旧工程下次保存时自动开始记录保存序号。若发布进程意外退出且最后一帧没有传完，界面会提示打开保存版。

**速度和保存**　在「设置 → 外观 → 实时绘画」选择观看模式。默认「自然绘制」优先逐笔展开，密集落笔时利用接下来约 20 秒分批追上，画面可能稍晚于实际进度。只在显示时取中间状态，保留原始时间和历史。「跟随原速」沿用原先的短暂跟随，优先贴近最新进度。「快速预览」直接显示最新画面。已选模式继续保留。工作文件夹连接和画布内创作在下次复制说明或启动任务时采用新设置。撤回和脚本结束时会跳过积压进度，优先送达最终画面。要逐笔检查完整过程，请打开保存版使用回放。预览长边最多 1,440 像素，第一次合成复杂工程或修改底层可能要等几秒。暂停后恢复会直接追上最新画面。若短脚本退出时仍在合成有人观看的画面，引擎最多给预览线程 12 秒完成发送。预览没有写入工程，断开后不能恢复未保存的内容。

**现场演示**　用本机直接连接时，可在绘画进程启动前设置 `IMPASTO_LIVE_SYNC=1`。在一次 `with doc.edit(...)` 内逐次调用 `doc.stroke(...)`，每次发布等待本机接收端读取预览数据。首帧或正在合成时最多等 15 秒，其他情况 3 秒。超时后该连接恢复异步。未选中的画布不请求像素。它会降低绘制速度，无法保证屏幕逐帧显示，整批调用也不会自动拆成逐笔调用。默认异步观看，绘画不等待预览。

**本机范围**　默认开启，通过 [Windows 当前用户管道](https://learn.microsoft.com/en-us/dotnet/api/system.io.pipes.pipeoptions?view=net-9.0)发现画布，只向选中的来源请求像素。点「实时绘画」底部的「接收本机绘画」可关闭。也可在指定绘画进程启动前设置 `IMPASTO_LIVE=0`。没有新的网络监听端口或 MCP 工具。

**工作文件夹连接**　仅在主动选择时建立，使用当次的 `IMPASTO_LIVE_FILE` 路径。能读该文件夹的人可能看到临时预览，请选可信的本机目录。临时文件保存最近一帧，使用 [Windows 关闭时删除](https://learn.microsoft.com/en-us/windows/win32/api/fileapi/nf-fileapi-createfilew) 处理。关闭观看标签或退出程序即可断开，新连接需要重新复制说明。请让 Agent 把工程直接保存到所选目录，方便从观看页打开。

## API 配置

「设置 → API 配置」支持添加、改名、编辑、设为默认和删除。填写配置名称、兼容 OpenAI 的基础地址（如 `https://api.openai.com/v1`）、密钥和模型 ID。也可使用本机回环地址和无需密钥的本地服务。旧版草稿可在此继续填写。第一条为默认配置，删除默认后自动选择下一条。

保存本身不联网。仅「获取模型」会向指定地址追加 `/models` 并发送 GET 请求，使用填写的密钥或当前配置已保存的密钥。不会跟随重定向。请只使用可信的服务地址，改地址时需重新输入或移除原密钥。模型列表不代表推理可用。当前提供配置管理和模型发现，未接入自动绘画循环。

桌面版用 [Windows DPAPI](https://learn.microsoft.com/en-us/dotnet/api/system.security.cryptography.protecteddata?view=windowsdesktop-9.0) 按当前账户保护 `%LOCALAPPDATA%\PhotoMind\connections.dat`，不向前端回传已存密钥。网页预览只在浏览器保存非密钥资料。交互参考 [Open WebUI 的兼容服务配置](https://docs.openwebui.com/getting-started/quick-start/connect-a-provider/starting-with-openai-compatible/)。

## 工具库

在主会话或编辑器点「工具库」，也可以按 **Ctrl K**。按中文名称、用途或引擎命令搜索。星标会把工具放到列表顶部。

- **直接试画**　例如选「厚涂笔触」，调颜色和笔径后点「试画」。在右栏点「在画布上重画路径」，拖动一笔。切换「预览效果」对照原图。「采用」后可以一步撤销。「取消」保留原画。
- **修改原笔**　用矩形选区圈住要修改的地方，打开「查找笔迹」并点「查看结果」。对照预览上的编号勾选一笔或多笔，点「修改所选笔迹」。也可以先选「变换笔迹」再查找。翻页会保留勾选，底部显示已选总数。点「清空」或更改查找条件可重新选。编号对应当前页，修改整笔可能影响选区外。
- **自建工具**　调整绘画工具后点「存为工具」，也可从「新建工具」选择起点。「提取画笔」读取当前图层最后一笔的程序笔刷，保留颜色、笔径和种子，去掉原路径。外部纹理资源需独立保存。在「自动铺笔」也可以保存整套参数。
- **导入和分享**　试试导入[鎏金勾线](../examples/techniques/鎏金勾线.json)。可先试画再保存。打开一个工程，在工具库选择这支笔，点「用作画笔」后沿画布拖动。一次落笔会生成主线和高光两条笔迹。「导出」只写一个绘画工具文件。用「另存为」保留不同版本。
- **和 Agent 共用**　保存原生工程后，选中一支工具，点「另存为」，保存位置选「本工程的 Agent」。这次只复制所选工具。Codex 用 `TechniqueBook(".")` 保存的工具也会出现在这里，试画后可另存到个人工具。这个位置随工程身份和路径区分，另存工程时不会自动复制。
- **保存位置**　个人工具位于 Windows 文档目录的 `PhotoMind/techniques`。原生工程另存到其他目录后，可选「工程工具」，保存在工程旁的 `techniques` 目录，供同一目录的所有工程和 Agent 共用。工具库只在打开时读取这些位置。只分享 `.photomind` 也能编辑已有笔迹。想让对方继续使用工具，请另附 JSON。

工具库按引擎动作清单加载内置项，观察工具只能读画面。长参数和复杂组合仍可展开编辑。详见[发布与复用工具](../docs/KIT.md)。

## 把工程交给 Agent

- 点「交给 Agent」，如果显示 Codex 创作确认页，在这里选择「手动交接」。交接前需要保存工程。默认带上工程名、当前版本和选中层编号。框选后还会带上可直接给 `preview` 的 `box` 坐标，若要限制写入范围，`apply` 可以用同一组坐标作 `within`。需要带上设置里的完整说明时点「附加工程约定」。展开「交接原文」可检查将要复制的完整内容。MCP 的根目录是**工程所在文件夹**，同一目录里的其他文件也在工具的工作范围内。建议给每个独立项目使用自己的文件夹。外部客户端自身的权限由该客户端管理。
- 按 Ctrl + 逗号打开设置。进入「Agent 连接」选择首选客户端和接入方式，默认走 CLI。复制给 Agent 的指令包含随附引擎的 PowerShell 命令。已保存的工程附绝对路径，打开前核对版本。客户端需要有权运行该命令并访问工程。手绘、建画布和快捷操作随时可用。
- 检测到本机 Codex、Claude Code 或 Google Antigravity CLI 时可复制并打开，由用户粘贴、确认并发送。Antigravity 识别 Windows 用户或系统 Path 中以 `Antigravity\cli\bin` 结尾的安装目录。Cursor、Gemini CLI、GitHub Copilot、DeepSeek Harness 和 OpenCode 等能运行终端命令的会话也可使用 CLI。将交接内容粘贴到已有会话，由客户端执行其中的 PowerShell 命令。选择未检测到的客户端不会改开其他应用。
- 需要跨调用复用试画时可选 MCP。Codex 或 Claude Code 能在启动时附上本次配置，其他客户端需按各自要求导入。使用 CLI 不自动添加 MCP 服务，不改变已有的全局设置。手动交接自测核对启动参数，不调用在线模型。参见 [Codex CLI](https://developers.openai.com/codex/cli/reference/)、[Codex MCP](https://developers.openai.com/codex/mcp/) 和 [Claude Code CLI](https://code.claude.com/docs/en/cli-reference)。
- 编辑器中可见、空闲且没有本地修改的工程约每 1.8 秒检查一次磁盘版本。Agent 保存后会更新画布。试画、回放、后台标签和手头的未保存修改不会被自动替换。若双方都改过，另存本地副本再重新读取磁盘版本。保存前的笔迹可在「实时绘画」里看。

## 数据与界面

按 Ctrl + 逗号打开「保存与导出」。点击路径旁的文件夹图标，可以直接查看文件。左上角菜单也能打开「作品文件夹」和「当前工程目录」。

| 设置 | 保存规则 |
|---|---|
| 新工程位置 | 初始为系统「文档」下的 `PhotoMind`。Agent 首次建稿和「保存并继续」按客户端与作品名分目录，例如 `Codex / 水面 / 水面.photomind`。手动保存仍可单独选位置。 |
| 导出位置 · 跟随工程 | 默认使用工程旁的「导出」文件夹。未保存的画布使用作品文件夹下的「导出」。 |
| 导出位置 · 固定文件夹 | 图片、分层文档、视频和整套交付直接存入所选目录。切换回「跟随工程」即可恢复默认。 |

更改立即生效。重名自动编号，已有工程、工具库和恢复文件保持原位。续画沿用原文件。旧 `.impasto` 可原地保存或另存为 `.photomind`。如果所选磁盘暂时不可用，自动保存会提示更换位置，手动保存可另选一次性位置。

外部 Agent 直接指定的路径优先。没有指定位置时可用[自动归档](../docs/INTEGRATION.md#新作品放在哪里)。实时观看本身不会替外部会话另存工程。`PhotoMind / Agent` 中是桌面创作的隔离工作副本，保留给恢复流程使用。

最近工程列表和 WebView2 配置位于 `%LOCALAPPDATA%\PhotoMind`。桌面编辑目前限制单边 8,192 像素、总计 1,600 万像素。文字按像素落到画面，裁切和翻转创建合成副本，原工程保留。独立的[网页原型](../prototypes/studio/README.md)和[旧版画室](../docs/VIEWER.md)仍可使用。

布局参考 [Photoshop 工作区](https://helpx.adobe.com/photoshop/desktop/get-started/learn-the-basics/workspace-overview.html)，工具参数靠近顶部画笔，试画和技法共用侧栏。最近用笔参考 [Krita 的弹出调色板](https://docs.krita.org/en/reference_manual/popup-palette.html)。[Photoshop 油画滤镜](https://helpx.adobe.com/photoshop/desktop/effects-filters/artistic-stylize-filters/oil-paint-filter-settings.html)提供了边看效果边调参数的交互参考，PhotoMind 用原生笔触记录结果。

WinForms 宿主使用 [WebView2 本地目录映射](https://learn.microsoft.com/en-us/microsoft-edge/webview2/concepts/working-with-local-content)，只加载随程序打包的界面，限制外部导航和主机接口，参见 [WebView2 安全说明](https://learn.microsoft.com/en-us/microsoft-edge/webview2/concepts/security)。绘画进程按需启动，使用包内隔离的 CPython、Rust 扩展和依赖。画布更新通过共享缓冲区传输，关闭所有工程后空闲进程会退出。首页不预读整幅图或回放轨道。

## 在本机重新构建

先按[入门指南](../docs/START.md#安装和打开)装好开发环境。桌面版使用 x64 CPython 3.12 和 .NET 9 SDK 构建。首次构建通过锁文件还原 [WebView2 SDK](https://www.nuget.org/packages/Microsoft.Web.WebView2/1.0.4402.50)。从仓库根目录运行，更新前先退出正在使用同一份程序文件的 PhotoMind。

```powershell
.\.venv\Scripts\python.exe desktop\build.py
.\desktop\shortcut.ps1
.\dist\PhotoMind\PhotoMind.exe
```

首次可省略创建快捷方式的第二行。已完成打包和还原后，单改界面或宿主可用 `--fast --no-restore`。画廊原作或回放编码改变时使用完整构建加 `--refresh`。分发时要保留运行目录、依赖文件及许可声明。仓库只保存源码，构建结果位于本机。

如需保留旧窗口，可在当前 PowerShell 进程设置 `$env:PHOTOMIND_SIDE_BY_SIDE = '1'`，再运行构建和下面的窗口检查。输出目录变为 `dist\PhotoMind-0.11`，使用 `.\desktop\shortcut.ps1 -SideBySide` 将本仓库的桌面入口指向这个目录。

## 制作更新包

发布者将版本写入 `PhotoMind.csproj` 的 `Version`，保留单实例使用的程序集版本。首次安装打包工具，后续只需执行第二行。使用空白暂存目录完整构建，应用里的示例来自 `gallery`，不打包用户作品和个人配置。

```powershell
dotnet tool install vpk --version 1.2.161 --tool-path .tools\vpk --configfile desktop\NuGet.Config
.\.venv\Scripts\python.exe desktop\build.py --release
```

`dist\Releases` 保存安装程序、便携包、完整更新包和索引。保留上版更新包，后续可生成差分。有可用的旧包时会优先尝试差分更新，首次更新或无法复用旧包时可能需要下载完整版本。运行 `.\desktop\shortcut.ps1 -Portable` 可首次解压到相邻的 `dist\PhotoMind-Portable` 并建立桌面入口，由它跟踪本地发布文件夹。再次运行只更新快捷方式。已在使用的便携版从应用内升级。

分发给其他电脑时，发布者可以用 `--update-url` 预设专用的 HTTPS 目录，或让使用者在设置中选择可信文件夹。先同步 `.nupkg`，再同步 `releases.win.json`。参阅 [Velopack 更新源](https://docs.velopack.io/integrating/update-sources)。构建本身不上传任何文件，不在客户端保存私有仓库访问令牌。当前构建未做 Windows 发行签名，仅供本地或可信私有环境使用。

## 验证

```powershell
.\scripts\check.ps1 -Offline
.\.venv\Scripts\python.exe desktop\check_handoff.py
.\.venv\Scripts\python.exe desktop\check_creation.py
.\.venv\Scripts\python.exe desktop\check_live.py
.\.venv\Scripts\python.exe desktop\check_pair.py
.\.venv\Scripts\python.exe -m benchmarks.desktop_edits --output .artifacts\desktop-check\engine.json
```

离线引擎检查要求依赖已缓存。`check_handoff.py` 在隔离目录启动实际窗口，检查手绘、试稿、保存、回放、六种图像导出、MCP 交接和并发冲突。检测到 FFmpeg 时还会导出并解码 MP4，检查中途取消和临时文件清理。`check_live.py` 验证外部 Python、MCP、CLI 接力、同时写入、回退、另存副本和传输中断，也会模拟已有窗口在弹窗关闭前收到整幅画。加 `--project 工程路径` 可用长边不超过 1,440 像素的多版本工程复测，程序在独立目录保存测试副本，核对观看画面、打开后的原图与耗时。`check_pair.py` 验证临时文件传输、保存和清理。要用两个不同的会话复测，在桌面账户下用 `--host` 启动它，在已有工作区写权限的另一会话中用 `--join PID` 连接。自测不改用户剪贴板。

`check_creation.py` 需要本机 Codex。它在单独的用户配置和测试工程中连接本机模拟模型，执行随包绘画命令，验证选区、进度、补充要求、中断、续画、并发冲突与交付，不使用个人模型凭据。最后一项只测绘画进程。要测桌面端，在 PowerShell 运行以下命令。

```powershell
$env:PHOTOMIND_TEST_PERF = '1'
try {
    $app = Start-Process -FilePath .\dist\PhotoMind\PhotoMind.exe -ArgumentList '--self-test' -WindowStyle Hidden -Wait -PassThru
    if ($app.ExitCode -ne 0) { throw 'PhotoMind 自测失败' }
} finally {
    Remove-Item Env:PHOTOMIND_TEST_PERF
}
Get-Content .\.artifacts\desktop-check\report.json
```

测试产物位于 `.artifacts/desktop-check/`。窗口测试共用报告目录，请依次执行。模拟指针的耗时测到界面完成更新，和实物数位板到屏幕的延迟不同。用 `PHOTOMIND_TEST_COMPACT=1` 可另跑一轮最小窗口检查。见[同机测速](../docs/PERFORMANCE.md)与[早期记录](../experiments/reports/BRUSHWORK.md#桌面响应)。
