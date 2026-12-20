# PhotoMind 插件

[MIT 许可](LICENSE) · [人机协作](https://github.com/WanX609/PhotoMind-Collaboration/releases/latest) · [自定义快捷键](https://github.com/WanX609/PhotoMind-Shortcuts/releases/latest) · [日语与韩语](https://github.com/WanX609/PhotoMind-Languages/releases/latest)

点顶部拼图图标「插件」，或按 `Ctrl Shift X`，查看可用和已安装的插件。也可以从设置里的「扩展与更新」进入。每个官方插件独立维护、按需安装，主程序不打包插件。此处保留用于离线回归测试的已签名版本和社区开发示例。没装插件也能实时观看、编辑本地工程、回放和导出。

## 安装和更新

语言包适用于 Windows 0.18 及以上版本。启用后点击「显示语言」选择日本語或 한국어，重新打开应用。中英文随主程序提供。切换语言不会翻译图层名称、旧版本或自定义指令。[多语言说明](../docs/LOCALIZATION.md)

1. 在想要的插件旁点「获取插件」或「下载」。也可以从对应仓库的 Releases 下载 `.pmpack`，再点「从文件安装」。社区插件可选本地文件，也可以输入 HTTPS 文件直链。
2. 检查名称、编号、版本、来源和权限。点「安装」，再点「启用」。社区视图会运行作者提供的脚本，请只启用可信来源。
3. 启用自定义快捷键后，在「设置 → 快捷键」搜索操作、录入组合、确认替换或恢复默认。
4. 启用人机协作后回到实时画布。Agent 在画、等待下一笔或尚未追平保存版时，原稿保持锁定。可以查看图层、平移、缩放或创建独立副本。对支持停止协议的本机会话，可以请求停止本轮绘画。等保存版和画面一致，点「接手编辑」。
5. 「检查更新」会重新读取来源。只有确认后才切换版本。回退保留一版。作者更换下载文件名时，展开该插件的详情，选「从文件更新」。扩展权限、改用其他社区文件来源后需要重新启用。

旧版协作开关显示「升级」。原先已启用的用户核对新包后可选「升级并启用」。旧版社区预设和指令仍可用。停用立刻撤销权限，移除只清理受管理的安装文件。原始下载包、工程、笔迹历史和已另存的绘画工具都会保留。

**常见情况**

- 来源暂时不可用时，已安装的插件仍可离线工作。下载失败、取消或签名不符都不会替换现有版本。
- 出现「插件文件已损坏」时，点「检查更新」获取同版修复，或回退到上一版。只有视图出错时，仍可使用基础观看。
- 同一时间可启用一个实时画布扩展、一个快捷键设置扩展和三个状态栏扩展。切换画布扩展前先停用正在占位的插件。

## 做一个自己的插件

| 想做的事 | 起点 | 使用位置 |
| --- | --- | --- |
| 添加画布尺寸、常用提示词 | [风景写生，接口 1](example.sketchbook.pmpack) | 新建画布、画布指令栏的 `/` 菜单。指令只填入输入框 |
| 统计本轮观看新增的绘制动作 | [笔触计数源码](live-count/) · [可安装包](example.live-count.pmpack) | 实时画布的状态栏 |
| 共享一组颜色 | [雾港色板](example.harbor.pmpack) | 启用后在画布的「颜色」旁点「色板」，点色样设为前景色。无需脚本 |
| 显示只读图层列表 | [人机协作源码](https://github.com/WanX609/PhotoMind-Collaboration/tree/main/plugins/collaboration) | 实时画布。停止和接手原稿的权限仅向签名的官方扩展开放 |
| 自定义按键 | [快捷键源码](https://github.com/WanX609/PhotoMind-Shortcuts/tree/main/plugins/shortcuts) | 只在「设置 → 快捷键」中激活，用户确认后写入配置 |
| 分享 Agent 自己画出来的技法 | [工具包示例](../docs/KIT.md#跨工作区分享工具) | 工具库里试画、采用或另存。也可用 CLI、Python、MCP |

打开「工具库 → 插件」，选中支持手绘的画法，点「用作画笔」即可在当前图层落笔。一次手势产生的多道笔迹可一次撤销。停用、卸载或切换插件版本时，旧画笔会退出当前画布和最近使用列表。已画出的内容和明确另存的工具继续保留。

从仓库根目录打包社区样例。只打包视图不需要安装桌面端、Node 或绘画 SDK。

```powershell
python scripts/pack_plugin.py plugins/live-count .artifacts/example.live-count.pmpack
python scripts/pack_plugin.py plugins/live-count .artifacts/example.live-count.pmpack --check
```

复制 [live-count](live-count/) 后，给作品换一个唯一的 `id`，修改 `worker.js` 里的 `render`。更新沿用同一个编号、递增三段版本号。接口定义、权限、大小限制和发行方法见[开发说明](API.md)。
