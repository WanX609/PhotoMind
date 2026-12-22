# 扩展接口 2

## 包结构

`.pmpack` 是 UTF-8 JSON，最多 256 KiB。最外层是 `package` 对象，内含 `manifest`，以及按需提供的 `worker` 字符串和 `techniques` 字典。社区包不带签名。不要把密钥、工程路径、模型配置或外部程序打进包里。

- 用 [manifest.schema.json](manifest.schema.json) 给编辑器提供校验和补全。[样例](live-count/manifest.json) 里的 `$schema` 仅供开发时使用，打包时移除。
- `api` 取整数 2。`id` 用至少两段小写标识，例如 `atelier.fog`，每段以字母开头，可含数字和连字符。最长 72 字符。`photomind.*` 保留给官方签名包。
- `name`、`description` 分别限 44、256 字符，均为单行。`version` 用三段数字，如 `1.2.0`。不支持预发布后缀。
- 可选的 `minHost` 用同样的三段数字指定最低桌面版本。只在确有依赖时填写。新宿主会在写入之前核对版本。降级后无法满足要求的插件保留在列表中，可以移除或回退。更早的宿主拒绝未知字段。独立 SDK 只检查数据接口及字段格式，不套用桌面版本号。
- 至少提供一项画布预设、提示词、画法、色板或视图。每类预设、提示词或画法各限 12 个。安装索引最多 8 MiB，按每条记录至少预留 4 KiB 计算容量。视图单独限制同时启用的数量。重复字段、未知字段、未知接口或权限会被拒绝。
- `swatches` 是 1 至 24 个 `#RRGGBB` 色样，顺序按清单排列，组名取插件名称。可独立使用或和画法一起发布。只读数据不需要脚本或权限。[示例](example.harbor.pmpack)。旧版宿主会拒绝未知字段，面向旧版分发时可省略此字段。
- `canvases` 每项含 `name, width, height`，单边 1 至 8192 像素，总面积不超过 1600 万像素。`commands` 每项含 `name, text`，文本限 1000 字符。这两类贡献的名称限 32 字符。旧接口 1 使用平铺 JSON，最多 64 KiB，仅支持这两类贡献。旧的 `liveEditor` 标记只用于迁移已有安装。
- `techniques/*.json` 以文件名为工具名，每个工具最多 128 KiB、64 个绘画动作。未声明输入的工具保持 `impasto.technique.1`。加入 [controls 或 example](../docs/KIT.md#给工具声明参数) 后使用 `impasto.technique.2`。两种打包入口都会为新版画法指定至少 `minHost: 0.20.0`。可将[潮光笔](../docs/examples/tidelight.json)直接放进 `techniques` 目录。
- 安装不执行画法，试画时由绘画引擎检查输入。跨 Agent 分享时，可把画法、色板、画布和提示词组合成[纯数据包](../docs/KIT.md#跨工作区分享工具)。SDK 不接受包含脚本、视图、权限或签名的包。桌面视图需要的工具可以通过「交给 Agent」单独保存，接收方无需安装视图。

## 同一套画法，桌面与 Agent 共用

带视图的插件可以同时提供 `techniques/*.json`。在已保存的普通工程里打开「工具库 → 插件」，也可以点「工具库」旁的下拉箭头直接定位到某个插件画法。选择只打开详情，采用前可以试画。展开「共享插件画法」，点击「复制画法包」将本插件全部原始画法保存到当前工程专属的 Agent 工作区。只想调整一支笔再交给 Agent 时，继续使用「交给 Agent」保存单项。两种操作都不会授权 Agent 读取桌面插件目录。

### 画法入口

一份 `techniques` 声明会自动进入以下位置。位置由宿主管理，不添加新的清单字段、脚本回调或权限。切换版本会使旧菜单失效。

| 位置 | 如何找到 | 操作 |
| --- | --- | --- |
| `editor.toolbar` | 工具库旁的下拉箭头 | 前八项快捷选择，更多画法可搜索 |
| `editor.menu` | 主菜单 → 插件画法 | 打开已筛选的工具库 |
| `editor.canvas` | 画笔模式下在画布右键 → 插件画法 | 保留原来的画笔选择器，同样可预览、试画 |

跨工程复用时，在「设置 → 插件」展开一个已启用插件的「与本机 Agent 共享」。只有用户主动允许的画法、色板和画布预设会进入本机数据目录。停用、换版或移除会撤销共享。已复制到工程中的快照和已画的笔触继续保留。查询方式见[工具手册](../docs/KIT.md#跨工程查找画法)。

作者也可以用 `python scripts/pack_plugin.py my-extension atelier.tools.pmpack --tools-only` 发布同样的副本。只保留经过引擎验证的画法、默认值、参数规则与示例。副本有自己的内容标识，不继承签名、权限、脚本、界面或指令模板。相同内容重复交接复用已有副本，升级产生的新副本不会改变旧调用。命令行输出文件必须是新文件。

若作者还想交付色板或画布尺寸，使用 `python scripts/pack_plugin.py my-extension atelier.data.pmpack --agent-data`。纯色板和纯画布预设也支持。先用 `--inspect` 查看 `agentData` 中能导出的类别。`headless` 描述原包能否由 SDK 直接读取，含视图的包需要导出或由桌面用户明确共享。两种导出保留相同的画法版本。Agent 可以在没有安装桌面应用的系统上复用导出的文件。

Agent 在相应工作区用 `painting_reference` 查 `packs`、`pack:文件名.pmpack`、`tool:画法名:文件名.pmpack`。包摘要中的首项 `use` 会带上不超过 512 字节的示例参数，较长的示例通过 `exampleAt` 指向单项说明。检查所需参数后先试画。已经采用的笔触保存在工程内，卸载插件不影响继续修改旧笔。需要再次使用同一种画法时保留数据包。

## 界面语言

从 0.18 起，实时视图和快捷键视图都可以在 `render(state)` 中读取可选的 `state.locale`，例如 `zh-CN`、`en`、`ja`、`ko`。用它选择插件自身的标签，保持命令 ID、文件名和工程内容原样。旧宿主缺少这个字段时沿用插件默认语言。

发布者可以提供纯数据语言包。`manifest.languages` 列出 1 至 12 个不重复的语言标签，`package.translations` 按相同标签提供字典。一个包不能同时声明界面、脚本、权限、工具、色板、画布或命令。每个字典最多 4096 条，每项的键和值各不超过 2048 个 UTF-16 码元。保留 `{0}` 到 `{9}` 对应的占位符及出现次数。整个包仍限 256 KiB。

宿主只接受已签名的语言包。新增语言需要重新确认启用，同一语言只启用一个提供者。参考[语言仓库](https://github.com/WanX609/PhotoMind-Languages)和[构建与验证](../docs/LOCALIZATION.md)。

## 画布视图

`worker.js` 是一个最多 96 KiB 的普通脚本，提供同步函数 `render(state)`。输入输出的完整类型见 [api.d.ts](api.d.ts)。无需导入 PhotoMind。状态栏示例只需返回 `{text: String(state.frame.count)}`，最多 60 字符。

| 插入位置 | 权限 | 可用信息和输出 |
| --- | --- | --- |
| `editor.status` | `document.read` | 普通工程底栏。只读 `document` 中的 `width, height, ppi, layers, version, versions, dirty`，分别表示像素尺寸、打印精度、图层数、当前版本序号（从 1 开始）、版本总数和是否有未保存改动。返回纯文本。[印刷尺寸示例](print-size/worker.js) |
| `editor.panel` | `document.read` | 开发版的「属性」栏。使用同一份工程摘要，返回 `{rows: [{label, value}]}`，最多 8 行。两项均为单行纯文本，分别限 40 和 80 个 UTF-16 码元。[工程信息示例](project-info/worker.js) |
| `live.status` | `live.read` | 连接、保存、停止、当前帧和同步状态、绘制动作数。返回纯文本 |
| `live.workspace` | `live.read`，按需增加 `live.layers` | 可请求当前图层名和最多 256 项只读图层摘要，复用编辑器的面板组件。社区视图返回 `actions: []` |
| 官方画布操作 | `live.stop`、`project.copy`、`project.open` 分开声明 | 脚本只能描述按钮。用户点击后，主程序重新核对授权、当前会话和写入状态。停止还要确认 |

桌面和打包工具共用[位置与权限表](slots.json)。两个状态栏和属性栏每处各允许三个插件共存，实时工作区和快捷键编辑器各允许一个。互斥位置已占用时由用户选择保留哪个。只有进入对应页面后才会读取、验证并启动脚本。属性栏的面板还需由用户展开才会启动，收起或隐藏侧栏后释放。切换标签、停用、移除和版本替换会结束原来的 Worker。模块内变量只在本次激活期间有效。

新增位置时，先约定它能接收的字段和允许返回的内容，再用示例验证安装、激活、更新、出错、关闭与卸载。声明位置和按需激活的划分参考 VS Code 的[贡献点](https://code.visualstudio.com/api/references/contribution-points)和[激活事件](https://code.visualstudio.com/api/references/activation-events)。PhotoMind 的界面由宿主绘制，画法由引擎执行。

每个视图同时最多处理一个状态，繁忙时只保留最后一次待处理状态。被动状态栏和属性栏的发送最小间隔分别为 64 和 100 毫秒，按上次响应耗时调低频率，隐藏时停止发送。脚本序列化回复分别限制为 1,024 和 8,192 个 UTF-16 码元，交互视图为 196,608。编辑器按摘要变化发送，鼠标移动和缩放不会单独触发消息。不要靠事件数量计算笔触数。状态栏只返回 `{text: string}`，最多 60 个 UTF-16 码元，空字符串隐藏，不解析 HTML。

首次响应限 3.5 秒，之后限 1.5 秒。超时、脚本报错或无效返回会释放视图和对应授权。当前会话内切换标签不会重复启动失败的视图。「插件 → 重试」允许下次进入该页面时重新加载。数据贡献和其他插件仍可用。

在插件页展开已启用视图的「本次运行」，可以检查启动次数、响应、合并和异常次数。首次响应从请求激活算到首条有效回复，最慢消息从向脚本发出状态算到收到回复，包含调度时间。合并只统计被更新状态替换的待处理消息，不代表遗漏画笔。统计只保存在当前进程，停用、换版本或移除时清空，不记录消息内容、画面、工程路径或输入。

启动时，插件索引与语言配置在同一后台任务中依次读取，与 WebView2 初始化并行。首次界面消息只包含已启用的界面贡献，指令模板只传名称。用户点击模板时，宿主核对插件标识、版本、启用状态和序号，再返回选中的正文。不会自动提交，也不会覆盖等待期间输入的新草稿。

视图在独立的 Web Worker 中运行，使用不透明来源和页面的内容安全策略。传入的状态不含画布像素、文件路径、模型凭据、写入者标识或原生授权。脚本没有宿主 DOM 和桌面命令通道。隔离和超时有助于限制误操作，仍须信任脚本作者。此接口不提供对恶意代码的操作系统级资源隔离。参考 [WebView2 的消息边界建议](https://learn.microsoft.com/en-us/microsoft-edge/webview2/concepts/security) 和 [Web Worker 内容安全策略](https://developer.mozilla.org/en-US/docs/Web/API/Web_Workers_API/Using_web_workers#content_security_policy)。

## 快捷键设置

PhotoMind 桌面版 0.16 起支持 `view: "settings.shortcuts"`，权限只能是 `["shortcuts.configure"]`。同一时间只允许一个快捷键设置视图。参考 [独立插件](https://github.com/WanX609/PhotoMind-Shortcuts) 和 [类型声明](api.d.ts)。

- 打开「设置 → 快捷键」时才启动 Worker。筛选请求提供 `commands`、`values`、`query` 和 `modified`，返回按显示顺序排列的 `{ids: string[]}`。
- 用户录入快捷键时提供 `commands`、`values` 和 `edit: {id, key}`。返回占用该按键的其他操作 `{conflicts: string[]}`。`key: ""` 解除绑定，`key: null` 恢复默认键及别名。主程序核对冲突，在用户确认后才写入。
- 普通打字和绘画时的按键不会转发给插件。停用后立即恢复默认键，保留用户配置。命令表、菜单提示和按键分派共用 [同一份定义](../prototypes/studio/keymap.js)。

用户或本地 Agent 可编辑 `%LOCALAPPDATA%\PhotoMind\keybindings.json`（UTF-8），仅保存覆盖项，例如 `{"tool:pen":"P","undo":"Ctrl+U"}`。修改后重新进入快捷键页生效。修饰键按 Ctrl、Alt、Shift 的顺序组合，主键使用大写字母、数字、F1 至 F12 或受支持的标点。系统手势及剪贴板等保留组合不能绑定。遇到格式错误、未知操作或冲突时保留原配置并回退默认键。可在快捷键页确认「备份并恢复默认」，原文件会在同一目录保留为带时间的 `.bak`。配置只在启用插件的桌面端生效，绘画脚本无需读取此文件。

## 社区目录

把可安装的包放到公开 GitHub 仓库的 `main` 分支，路径为 `plugins/<id>.pmpack`。可参照 [directory.json](directory.json) 提交目录条目。宿主按用户请求读取此清单，新增社区条目无需重新编译主程序。直接分发文件或 HTTPS 地址仍然可用。

目录 v1 的每一项只包含 `id`、`name`、`description` 和 `repository`（`owner/repo`）。上限 128 项及 256 KiB，编号唯一，保留 `photomind.*` 给官方包。下载地址由宿主拼出，目录不能指定脚本、权限或任意跳转地址。下载时重新核对包的编号，展示实际文件的来源和权限。安装后继续从用户确认的地址检查更新。目录改动、失效或下架都不会改写已安装来源。

## 版本和发布

- 包安装到当前用户的 `%LOCALAPPDATA%\PhotoMind\plugins`。索引记录插件清单、启用状态、来源、文件摘要和可回退版本。主体按内容摘要存储。旧的 `plugins.json` 只读迁移。损坏记录会提示，重写前备份原索引。
- 降级时，宿主能读懂清单但达不到 `minHost` 的插件保持停用，允许回退。无法识别的新版接口、插槽或高版本清单按原数据保留，计入索引预算。只显示编号，拒绝同编号覆盖，不加载脚本，不授予权限。此保护适用于已包含该机制的宿主。
- 安装预览与确认共用同一份已检查的数据。默认仅在用户检查时重新读取来源。按包选择后台检查后，每个来源每天最多自动检查一次，分批处理，优先检查最久没有结果的来源。自定义 HTTPS 来源只支持无账号、无查询参数、无重定向的文件直链。更新先写入新包，最后替换索引。来源或权限扩大时需重新启用。
- 只有从官方目录安装、签名有效的包可选择自动更新。候选版本必须更高、兼容、权限不增加、视图与语言集合保持一致，且当前插件未共享给 Agent。下载后先保存候选摘要，下次启动时再次核验原版本、来源和新包，完成后才加载语言和视图。切回手动检查会撤销待更新项。HTTPS 社区来源只支持通知，本地文件保持手动。
- 最多保留三个较早的兼容版本。前一版随索引保存，更早的记录在管理或更新时读取。回退前重新验证所选安装文件。切回旧版本后暂停自动更新，若需新版可从原来源重新获取。
- 同一 `id` 和版本的 API 2 包必须保持字节一致，包括签名和排版。需要替换内容时请递增版本号。修复损坏的安装只能使用与已记录摘要一致的原件。检查全部更新只返回逐项结果，用户选择某个版本时再读取、校验并显示权限差异。
- 普通社区包可直接分发。官方包额外提供 `signature`，宿主以固定的公钥验证 `package` 对象的原始 UTF-8 字节。不要对签名后的内容重新排版。构建机只需公钥和 PowerShell 7.2+。发布密钥由发布者自己的 Windows 帐户加密保管，默认存放在 `%LOCALAPPDATA%\PhotoMindPublisher\extension-signing.dpapi`。不要提交、打包或分享私钥。更换发布密钥需要给宿主同步可信公钥。
- [官方目录](catalog.json) 随桌面程序编译，供插件页面、默认仓库寻址及离线发布共用。登记只决定展示和查找位置，签名验证与权限检查独立执行。社区包可直接从文件安装，无需登记。
- 官方插件分别维护源码、测试、版本和发布记录。发布者在插件仓库中先递增版本并审核源码，在主程序仓库中执行下列命令（假定两个仓库为同级目录）。最后一行只复制已验证的指定包，已有签名包可直接执行。

```powershell
$repo = "../PhotoMind-Collaboration"
$package = "$repo/plugins/photomind.collaboration.pmpack"
python "$repo/scripts/pack_plugin.py" "$repo/plugins/collaboration" $package
./scripts/sign_plugin.ps1 -Package $package
python desktop/build.py --plugins-only --plugin-package $package
```

`dist/Releases/plugins/photomind.collaboration.pmpack` 可单独复制到受信任的发布目录，保留 `plugins/` 这一级。检查包时可以用 `./scripts/sign_plugin.ps1 -Package plugins/photomind.collaboration.pmpack -Verify`。插件签名只覆盖插件内容，Windows 应用签名另行处理。
