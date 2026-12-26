# PhotoMind 插件

[English quick start](#quick-start) · [MIT 许可](LICENSE) · [人机协作](https://github.com/WanX609/PhotoMind-Collaboration/releases/latest) · [自定义快捷键](https://github.com/WanX609/PhotoMind-Shortcuts/releases/latest) · [日语与韩语](https://github.com/WanX609/PhotoMind-Languages)

点顶部拼图图标「插件」，或按 `Ctrl Shift X`，查看可用和已安装的插件。也可以从设置里的「扩展与更新」进入。每个官方插件独立维护、按需安装，主程序不打包插件。此处保留用于离线回归测试的已签名版本和社区开发示例。没装插件也能实时观看、编辑本地工程、回放和导出。 列表较长时每组每页 24 项。搜索会查找所有页中的插件名称、编号、说明、来源及其画法与模板名称。

## 安装和更新

搜索框在本机筛选插件名、简介、编号和来源。点「获取更多插件」才会从 GitHub 读取[社区目录](directory.json)，不上传搜索词或已安装列表。下载前可以看到作者的仓库和插件编号。刷新失败会保留本次运行中上次读到的目录。没有网络时仍可以从文件安装。

语言包适用于 Windows 0.18 及以上版本。支持分包的版本可单独安装日语或韩语，原来的合包仍可使用。启用后点击「显示语言」选择日本語或 한국어，重新打开应用。中英文随主程序提供。切换语言不会翻译图层名称、旧版本或自定义指令。[多语言说明](../docs/LOCALIZATION.md)

1. 在想要的插件旁点「获取插件」或「下载」。也可以从对应仓库的 Releases 下载 `.pmpack`，再点「从文件安装」。社区插件可选本地文件，也可以输入 HTTPS 文件直链。
2. 检查名称、编号、版本、来源和权限。点「安装」，再点「启用」。社区视图会运行作者提供的脚本，请只启用可信来源。
3. 启用自定义快捷键后，在「设置 → 快捷键」搜索操作、录入组合、确认替换或恢复默认。
4. 启用人机协作后回到实时画布。Agent 在画、等待下一笔或尚未追平保存版时，原稿保持锁定。可以查看图层、平移、缩放或创建独立副本。对支持停止协议的本机会话，可以请求停止本轮绘画。等保存版和画面一致，点「接手编辑」。
5. 「检查更新」重新读取来源。安装两个以上插件后，还可选「检查全部更新」。可以中途取消，也可在某个来源失效时查看其他结果。按项核对权限变化。「回退」可恢复前一版，「更早版本」列出其余可用版本，最多保留三个历史版本。回退后恢复手动检查。作者更换下载文件名时，展开该插件的详情，选「从文件更新」。扩大权限或改用其他社区文件来源后需要重新启用。

旧版协作开关显示「升级」。原先已启用的用户核对新包后可选「升级并启用」。旧版社区预设和指令仍可用。停用立刻撤销权限，移除只清理受管理的安装文件。原始下载包、工程、笔迹历史和已另存的绘画工具都会保留。

**更新与共享**

- 默认手动检查。官方目录和 HTTPS 来源可以选「仅通知」。从官方目录获取的签名插件还可选「自动更新」。只有兼容且无需新权限的更新才会在下次启动时应用。已共享给 Agent 的版本需要你确认更新。选择「手动检查」可取消待应用的更新。
- 在已启用的插件下展开「与本机 Agent 共享」，确认后，其他工程里的 Agent 能用 `photomind reference capabilities` 找到画法、色板与画布预设。指令模板和界面脚本保持私有。停止共享、停用、更新或移除会撤下共享条目，已保存的独立副本不受影响。[试用和保存](../docs/KIT.md)
- 带画法的插件会在编辑器工具栏、菜单和画布右键菜单中提供入口。先看试画结果，确认后才落到工程。

**常见情况**

- 插件脚本报错或超时后，当前会话只暂停问题视图。按 Ctrl+Shift+X 查看原因，点「重试」再返回对应页面。基础观看仍然可用。
- 来源暂时不可用时，已安装的插件仍可离线工作。下载失败、取消或签名不符都不会替换现有版本。
- 出现「插件文件已损坏」时，点「检查更新」获取原始包修复，或回退到上一版。主程序版本过低时，插件会保留在列表中，可回退到兼容版本再启用。
- 换回旧版主程序后，如果连插件接口或界面位置都无法识别，列表只显示编号。安装记录和回退文件仍在，更新 PhotoMind 后再管理。此时操作其他插件不会覆盖它。
- 同一时间可启用一个实时画布扩展和一个快捷键设置扩展。实时画布和普通工程的状态栏各可启用三个扩展。切换画布扩展前先停用正在占位的插件。

## 做一个自己的插件

| 想做的事 | 起点 | 使用位置 |
| --- | --- | --- |
| 添加画布尺寸、常用提示词 | [风景写生，接口 1](example.sketchbook.pmpack) | 新建画布、画布指令栏的 `/` 菜单。指令只填入输入框 |
| 看印刷尺寸 | [源码](print-size/) · [可安装包](example.print-size.pmpack) | 普通工程的底栏。按像素和 PPI 显示厘米数，不读取图像 |
| 看宽高比、像素数和历史位置 | [源码](project-info/) · [可安装包](example.project-info.pmpack) | 开发版中打开工程，切到「属性」，展开 Project info。收起即停止运行 |
| 统计本轮观看新增的绘制动作 | [笔触计数源码](live-count/) · [可安装包](example.live-count.pmpack) | 实时画布的状态栏 |
| 共享一组颜色 | [雾港色板](example.harbor.pmpack) | 启用后在画布的「颜色」旁点「色板」，点色样设为前景色。无需脚本 |
| 显示只读图层列表 | [人机协作源码](https://github.com/WanX609/PhotoMind-Collaboration/tree/main/plugins/collaboration) | 实时画布。停止和接手原稿的权限仅向签名的官方扩展开放 |
| 自定义按键 | [快捷键源码](https://github.com/WanX609/PhotoMind-Shortcuts/tree/main/plugins/shortcuts) | 只在「设置 → 快捷键」中激活，用户确认后写入配置 |
| 分享 Agent 自己画出来的技法 | [工具包示例](../docs/KIT.md#跨工作区分享工具) | 工具库里试画、采用或另存。也可用 CLI、Python、MCP |
| 让画师和 Agent 试用同一支笔 | [水光画笔](https://github.com/WanX609/PhotoMind/releases/download/v0.20.0/artist.tide.pmpack) · [原始定义](../docs/examples/tidelight.json) | 0.20.0 起可用。启用后在「工具库 → 插件」选 `tide`。放入工作区也可直接用 `photomind reference tool:tide:artist.tide.pmpack`，无需脚本 |

打开「工具库 → 插件」，选中支持手绘的画法，点「用作画笔」即可在当前图层落笔。一次手势产生的多道笔迹可一次撤销。停用、卸载或切换插件版本时，旧画笔会退出当前画布和最近使用列表。已画出的内容和明确另存的工具继续保留。

## 运行与性能

Windows 0.21.0 候选桌面版默认在独立进程里运行插件视图。打开相应界面并有数据需要显示时才启动。没有脚本的预设、色板和画法无需启动进程，无头调用也不运行界面脚本。

建议正常启动 PhotoMind。若 Windows 把插件进程标为已提权，PhotoMind 会在执行脚本前停止它。遇到这种情况，请保存工作，关闭软件后以普通用户身份重新打开。

若可信的旧插件依赖浏览器功能，按 `Ctrl+Shift+X`，在已安装插件下展开「脚本运行方式」，选择「浏览器兼容模式」。这个选择仅对当前插件包有效。切换版本后默认恢复「独立进程」。兼容模式缺少独立的进程内存上限，程序不会因脚本出错自行切换。[查看资源限制与恢复机制](../docs/PLUGIN_ISOLATION.md)

在「插件」页的已启用视图下展开「本次运行」，可以查看本次会话的响应和异常。要在 Windows 检查插件规模的影响，构建开发版后运行 `python desktop/check_plugins.py --profile 3 --idle 30 --count 100`。脚本用临时配置依次比较空目录、全部停用、全部启用。省略 `--count` 时使用 32 个插件。每轮切换测试顺序，检查首页、编辑器、展开属性栏和离开工程后的脚本数量。输出按行记录 JSON。内存包含桌面程序、WebView2、活动的插件进程以及已经启动的绘画引擎，`privateWorkingSetMiB` 是私有驻留内存，`privateMiB` 是私有提交量。`pluginProcesses` 为当前 Job 内的进程数，`pluginPeakBytes` 为该 Job 的提交峰值，不等于当前占用。

## Quick start

On Windows, press **Ctrl+Shift+X** to search locally. Choose **Browse more plugins** to fetch the [community directory](directory.json) from GitHub. Check the repository, then download and review a package before installing it. Enable it separately. To list your own plugin, publish `plugins/<id>.pmpack` on your repository’s `main` branch and submit its metadata in a directory pull request.

In the Windows 0.21.0 candidate, script views run on demand in separate QuickJS-NG processes. For a trusted older plugin that needs browser APIs, use **Plugins → Script runtime → Browser compatibility**. This mode lacks a separate process memory limit. It requires an explicit choice for the installed package. Switching versions restores the default. Data-only packs and headless commands do not start view processes.

If Windows marks a plugin process as elevated, PhotoMind blocks it before any script runs. Save your work and reopen PhotoMind as a standard user.

From the root of this checkout, run the commands below with Python 3.10 or newer. The example builds a Windows editor status label showing print dimensions. It works with the development host. The generated directory can live in your own repository. Edit the synchronous `render` function in `worker.js` and use the included [types](api.d.ts) for completion.

Choose `live.status` for a [stroke counter](live-count/), `editor.panel` for a [collapsible Properties panel](project-info/) or omit `--template` for a data pack with a palette and canvas preset. Agents can query data packs with `photomind reference packs` without launching the desktop app. The headless SDK rejects packs containing scripts. Use `--tools-only` to share just the techniques of a mixed package.

在主仓库根目录用 Python 3.10 或更新版本运行。下面创建的文件夹可以放进自己的仓库，包含便于补全的清单格式、类型和示例。只打包视图不需要安装桌面端、Node 或绘画 SDK。

```powershell
python scripts/pack_plugin.py .artifacts/print --init atelier.print --template editor.status
python scripts/pack_plugin.py .artifacts/print --inspect
python scripts/pack_plugin.py .artifacts/print .artifacts/atelier.print.pmpack
python scripts/pack_plugin.py .artifacts/print .artifacts/atelier.print.pmpack --check
```

To share a plugin’s techniques, palettes and canvas presets with local agents, enable it and choose **Share with local agents → Allow sharing**. Run `photomind reference capabilities` from another workspace. Sharing never includes scripts or prompts. Updates are manual by default. Signed catalog plugins can opt in to compatible updates at next launch. Rollback stops automatic updates.

To deliver portable data without a desktop, look for `agentData` in the inspection report. Use `python scripts/pack_plugin.py my-extension atelier.data.pmpack --agent-data` to export those parts even when the original view requires a desktop. Use `--tools-only` to export just the techniques. From the receiving workspace run `photomind reference pack:atelier.data.pmpack`.

`--inspect` reports capabilities without executing the worker. `--check` compares the build with the source. On Windows, use Ctrl+Shift+X to install the package from a file, review permissions, enable it and open a project. The optional desktop test below **executes the selected plugin** in a disposable profile. Use trusted packages only. Increment the three-part version whenever you change a published package. Expanded permissions require fresh approval.

`--init` 拒绝覆盖已有目录。省略 `--template` 生成色板与画布预设，也可选 `live.status` 或 `editor.panel`。编辑视图的 `worker.js`，修改 `render`。`--inspect` 输出能力、权限、大小和无头可用性，检查时不执行脚本。`--check` 核对源码和包内容，不认证签名，也不运行视图。

需要跑真实界面时，先在 Windows 上[构建本仓库桌面版](../desktop/README.md)。下面的检查会**运行你指定的插件**。仅使用可信包。它在一次性配置中安装、启用、打开对应页面，再退出、停用和移除，输出 JSON。它检测首次加载和卸载，具体功能仍要用真实操作确认。

```powershell
python desktop/check_plugins.py --candidate .artifacts/atelier.print.pmpack
```

发布时保持编号和下载地址稳定，内容有变化就递增版本号。接口、兼容性、权限和发行方法见[开发说明](API.md)。

更新前可以运行 `python scripts/pack_plugin.py <源码目录> --inspect --against <旧版.pmpack>`。它比较两个接口 2 版本，列出权限、语言和画法变动，提示同来源升级是否需重新启用。编号不同、版本未递增会返回失败。只检查声明与画法数据，不执行代码、不验证签名。最终兼容性、安装来源和授权仍由桌面端核对。

Before publishing an update, run `python scripts/pack_plugin.py <source> --inspect --against <previous.pmpack>`. This offline comparison reports changes to permissions, languages and techniques. It rejects a different ID or a non-increasing version. The re-enable prediction assumes the same source and a compatible host. The desktop verifies signatures and permissions at install time.

画法变动按 Agent 实际使用的版本规则判断。旧格式 `impasto.technique.1` 保留字段顺序，新格式 `impasto.technique.2` 允许调整字段顺序。`firstTechniqueChanged` 表示 Agent 预览工具包时得到的第一项建议变了。

Both checks use the same revision rules as the Agent. Reordering object keys changes a v1 technique revision and preserves a v2 revision. The report sets `firstTechniqueChanged` when the first suggested tool changes.
